"""Opt-in end-to-end Windows fixture. Run directly, never part of unattended tests.
Uses only an isolated local filesystem and the fixture's own desktop controls.
"""

import asyncio
import json
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from unittest.mock import patch

import test_station_server as web
import station_server as srv
from preview_receipts import TEST, TARGET
from sid4_loop import Folder, BASE, HERE, observed
from sid4_profile import decode


class FixtureFiles(Folder):
    async def read(self, name, limit=4096):
        data = await super().read(name, limit)
        if name == "session.ready" and data:
            # The C# test build only emits "test" on disk. The isolated HTTP
            # test uses the field workflow, without changing production code.
            if not data.endswith(b" test"):
                raise AssertionError("Expected isolated simulator")
            return data[:-4] + b"live"
        return data


def run():
    report = srv.WORK / "replays" / "gui-fixture"
    report.mkdir(exist_ok=True)
    case = web.Station()
    case.setUp()
    root = srv.ROOT / "SID4_Exchange"
    root.mkdir()
    exe = root / "GuiFixture.exe"
    shutil.copyfile(srv.WORK / "receiver" / exe.name, exe)
    (root / "offline.fixture").touch()
    (root / "00102.txt").write_bytes(BASE)
    (root / TEST).write_bytes(TARGET)
    transport = FixtureFiles(root)

    @asynccontextmanager
    async def local(*args):
        yield transport

    case.enterContext(patch.object(srv, "connect", local))
    case.enterContext(patch.multiple(srv, armed=None, station_stage=""))
    case.post("new", mode="field", seed=web.b64((HERE / "lhs_data.csv").read_bytes()))
    state = case.wait()
    logs = (report / "fixture.log").open("w", encoding="utf8")
    proc = subprocess.Popen([str(exe)], cwd=root, stdout=logs, stderr=subprocess.STDOUT)
    start = time.perf_counter()

    def wait_for(condition, seconds):
        limit = time.monotonic() + seconds
        while not condition():
            if proc.poll() is not None or time.monotonic() >= limit:
                raise RuntimeError(f"Fixture stopped: {proc.poll()}")
            time.sleep(0.1)

    try:
        wait_for(lambda: (root / "session.ready").exists(), 110)
        info, initial, records = asyncio.run(srv.station_control.preflight(transport))
        assert initial == decode(BASE)[1]
        checks = {
            "fixture": "Windows local. No Win7 or hardware",
            "preflight_s": round(time.perf_counter() - start, 2),
            "preflight_exports": len(records),
            "rounds": [],
        }
        print("Preflight, double Save and restoration OK", checks, flush=True)
        srv.camera = dict(
            state=srv.VIEW["WINDOW"],
            seq=1,
            picture=b"fixture",
            seen=time.time(),
            located=True,
            connected=True,
            proof=info,
        )
        srv.mailbox = "fixture"
        for i in range(2):
            srv.camera["seen"] = time.time()
            t = time.perf_counter()
            if i == 0:
                res = case.post(
                    "arm",
                    sid=info["sid"],
                    job=state["job"],
                    digest=state["digest"],
                    confirm="APPLY",
                    count=2,
                )
            else:
                res = case.post("record", job=state["job"], shots=[11500000, 12000000])
            case.assertEqual(res.status_code, 200)
            wait_for(lambda: not srv.busy, 130)
            state = case.wait()
            case.assertEqual(state["phase"], "verified")
            case.assertEqual(state["n"], i + 1)
            prefix = info["sid"] + "-" + state["job"]
            target = tuple(state["values"])
            for k in ["right", "left1", "left2"]:
                raw = (root / (prefix + "." + k + ".txt")).read_bytes()
                case.assertEqual(
                    observed(raw, "right" if k == "right" else "left"), target
                )
            checks["rounds"].append(
                dict(
                    n=i + 1,
                    elapsed_s=round(time.perf_counter() - t, 2),
                    target=state["digest"],
                    matched_channels_per_export=len(target),
                    ms=[
                        int(x)
                        for x in (root / (prefix + ".ms")).read_text().split()[-4:]
                    ],
                )
            )
            print(checks["rounds"][-1], flush=True)
        case.assertEqual(proc.wait(8), 0)
        actions = (root / "simulated-actions.log").read_text().splitlines()
        counts = {key: actions.count(key) for key in set(actions)}
        case.assertEqual(counts, dict(APPLY=2, LOAD=4, SAVE_L=13, SAVE_R=8))
        case.assertFalse(state["actions"]["apply"])
        case.assertEqual(state["history"][0]["mean"], 11750000)
        checks.update(
            actions=counts, first_round_mean=11750000, status="LOCAL_ONLY_PASS"
        )
        (report / "result.json").write_text(
            json.dumps(checks, indent=2), encoding="utf8"
        )
        print("PASS", counts)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(5)
        logs.close()
        for p in root.iterdir():
            if p.suffix in (".log", ".error", ".ms"):
                shutil.copyfile(p, report / p.name)
        case.doCleanups()


if __name__ == "__main__":
    run()
