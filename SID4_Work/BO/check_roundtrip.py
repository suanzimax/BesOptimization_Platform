"""Real BO and SFTP, isolated local Replay.exe. No SID4 action on Win7."""

import asyncio
import csv
from datetime import datetime
from getpass import getpass
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import experiment
from mirror_view import MAX_PACKET, unpack
from mirror_layout import identify
from sid4_link import WORK, connect
from sid4_loop import BASE, Run, require, sha, observed, training
from sid4_profile import validate
from PIL import Image
from io import BytesIO


async def inspect_view(remote, root, name):
    raw = await remote.read("mirror.view", MAX_PACKET)
    if not raw:
        return None
    session, seq, state, counts, png = unpack(raw)
    result = dict(session=session, seq=seq, state=state, save_load_apply=counts)
    if png:
        (root / (name + ".png")).write_bytes(png)
        with Image.open(BytesIO(png)) as im:
            result.update(layout=identify(im), size=im.size, sha256=sha(png))
    return result


class LocalReplay:
    """Only a validated 52-channel TXT may leave this process over SFTP."""

    def __init__(self, bus, remote, row):
        self.bus, self.remote, self.row = bus, remote, row
        self.read = bus.read
        self.sent = None

    async def publish(self, name, raw):
        if name.endswith(".txt"):
            require(raw == self.row["target"] and not self.sent, "unexpected payload")
            validate(raw, BASE)
            self.sent = "TEST_ONLY_DO_NOT_APPLY_" + self.row["job"] + ".txt"
            await self.remote.publish(self.sent, raw)
            actual = await self.remote.read(self.sent)
            require(actual == raw, "real SFTP readback failed")
            raw = actual
        await self.bus.publish(name, raw)


async def check(remote, root, result):
    result["first"] = await inspect_view(remote, root, "first")
    result["session_ready"] = (await remote.read("session.ready")) is not None
    result["pending_lock"] = (await remote.read("pending.lock")) is not None
    print(result, flush=True)
    require(not result["pending_lock"], "pending job, abort test")
    require(await remote.read("00102.txt") == BASE, "Win7 reference mismatch")
    run = Run(root, simulation=True)
    opts = SimpleNamespace(mode="demo", manual=True, watch=False)
    try:
        run.seed(experiment.seed_data(opts))
        start = len(training(run.meta("seed")))
        result["initial_rows"] = start
        result["rounds"] = []
        async with experiment.transport(opts) as local:
            for n, sample in enumerate(("12500000", "1.31e7 1.29e7"), 1):
                row = run.prepare()
                dest = root / ("TEST_ONLY_%02d.txt" % n)
                dest.write_bytes(row["target"])
                target = validate(dest.read_bytes(), BASE)
                bridge = LocalReplay(local, remote, row)
                outcome = await run.execute(
                    bridge, row["job"], "apply", lambda state: print("REPLAY", state)
                )
                require(outcome in ("verified", "already_current"), "simulation failed")
                evidence = dict(
                    run.db.execute(
                        "SELECT name,raw FROM evidence WHERE job=?", (row["job"],)
                    )
                )
                for k in ("right", "left1", "left2"):
                    require(
                        observed(evidence[k], "right" if k == "right" else "left")
                        == target,
                        k,
                    )
                with patch("builtins.input", return_value=sample):
                    readings = await experiment.measurements(opts, run, run.current())
                run.record(row["job"], readings)
                require(len(run.rows()) == start + n, "incorrect new training size")
                result["rounds"].append(
                    dict(
                        file=dest.name,
                        sha256=sha(dest.read_bytes()),
                        remote=bridge.sent,
                        sftp="byte-identical",
                        simulated=outcome,
                        matched_channels_per_export=52,
                        mock_measurements=readings,
                        rows=start + n,
                    )
                )
                print(result["rounds"][-1], flush=True)
            result["simulated_calls"] = (
                (local.path / "calls.log").read_text().count("APPLY")
            )
            require(result["simulated_calls"] <= 2, "duplicate simulated apply")
        with (root / "measurements.csv").open(
            encoding="utf-8-sig", newline=""
        ) as csv_file:
            require(len(list(csv.DictReader(csv_file))) == start + 2, "CSV mismatch")
        row = run.prepare()
        (root / "TEST_ONLY_03_local.txt").write_bytes(row["target"])
        result["third_local_sha256"] = sha(row["target"])
        result["last"] = await inspect_view(remote, root, "last")
        a, b = result["first"], result["last"]
        result["fresh_view"] = bool(
            a
            and b
            and a["session"] == b["session"]
            and a["seq"] < b["seq"]
            and a["state"] == b["state"] == "WINDOW"
        )
        result["remote_jobs_sent"] = 0
        result["result"] = "SFTP_OK_LOCAL_REPLAY_OK"
    finally:
        run.db.close()


async def main():
    root = WORK / "replays" / ("linktest-" + uuid4().hex[:10])
    root.mkdir(parents=True)
    result = {
        "started": datetime.now().astimezone().isoformat(),
        "result": "incomplete",
    }
    try:
        async with connect("dmtransfer", getpass("Bitvise dmtransfer: ")) as remote:
            await check(remote, root, result)
    finally:
        result["ended"] = datetime.now().astimezone().isoformat()
        (root / "report.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(root, result["result"])


if __name__ == "__main__":
    asyncio.run(main())
