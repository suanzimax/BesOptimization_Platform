"""Deliver a fixed, locally initiated test and verify its exports. No job files."""

import argparse
import asyncio
from getpass import getpass
import json
import re
import time

from sid4_link import WORK, connect
from sid4_loop import BASE, sha, observed, require
from sid4_profile import validate

ROOT = WORK / "replays" / "station-fixture"
TEST = "TEST_ONLY_DO_NOT_APPLY_fixture.txt"
TARGET = (ROOT / "TEST_ONLY_01.txt").read_bytes()
PROGRAM = "SID4_PreviewCheck4.exe"


def verify(records, change):
    left = observed(records["before-left"], "left")
    plan = observed(records["before-right"], "right")
    require(observed(records["after-left"], "left") == left, "Current changed")
    require(observed(records["after-right"], "right") == plan, "Plan changed")
    if change:
        target = validate(TARGET, BASE)
        require(target != plan, "No observable plan change")
        require(observed(records["candidate-left"], "left") == left, "Left changed")
        require(
            observed(records["candidate-right"], "right") == target, "Plan mismatch"
        )
    return "NEW_PLAN_AND_RESTORE" if change else "SAME_PLAN_ONLY"


async def watch(files, seconds, stage):
    require(await files.read(TEST) == TARGET, "Test case differs")
    require(await files.read("00102.txt") == BASE, "Reference differs")
    require(await files.read("pending.lock") is None, "Pending task")
    program = (WORK / "receiver" / PROGRAM).read_bytes()
    deployed = await files.read(PROGRAM, 1048576)
    if stage and deployed is None:
        await files.publish(PROGRAM, program)
    require(await files.read(PROGRAM, 1048576) == program, "Program differs")
    print("Offline check delivered and verified", sha(program), flush=True)
    report = {"program": sha(program), "status": "WAITING_FOR_LOCAL_START"}
    deadline = time.monotonic() + seconds
    history = {}
    try:
        while True:
            found = []
            async for entry in files.sftp.scandir("SID4_Exchange"):
                if re.fullmatch(r"preview4-[a-f0-9]{32}\.log", entry.filename):
                    found.append((entry.attrs.mtime or 0, entry.filename))
            if found:
                stamp, name = max(found)
                require(
                    sum(t == stamp for t, _ in found) == 1, "Multiple concurrent logs"
                )
                content = await files.read(name, 16384)
                if not content or content == history.get(name):
                    if time.monotonic() >= deadline:
                        break
                    await asyncio.sleep(1)
                    continue
                history[name] = content
                (ROOT / name).write_bytes(content)
                last = (
                    content.decode("utf-8-sig", errors="replace")
                    .strip()
                    .splitlines()[-1]
                )
                print(name, last[:240], flush=True)
                report.update(status="RUNNING", log=name, remote_log_mtime=stamp)
                if "STOP " in last or "CANCELLED" in last:
                    report.update(status="STOPPED", note=last[:240])
                    report["partial_exports"] = {}
                    for step in ("before", "candidate", "after"):
                        for side in ("left", "right"):
                            for suffix in ("txt", "rejected"):
                                filename = f"{name[:-4]}-{step}-{side}.{suffix}"
                                data = await files.read(filename)
                                if data:
                                    (ROOT / filename).write_bytes(data)
                                    report["partial_exports"][filename] = sha(data)
                    return
                changed = last.endswith("CANDIDATE_AND_RESTORE_OK")
                if changed or last.endswith("SAME_PLAN_ROUNDTRIP_OK"):
                    records = {}
                    for phase in (
                        ["before", "candidate", "after"]
                        if changed
                        else ["before", "after"]
                    ):
                        for side in ["left", "right"]:
                            key = phase + "-" + side
                            filename = name[:-4] + "-" + key + ".txt"
                            raw = await files.read(filename)
                            require(raw, "Missing evidence: " + key)
                            (ROOT / filename).write_bytes(raw)
                            records[key] = raw
                    report["status"] = verify(records, changed)
                    report["exports"] = {k: sha(v) for k, v in records.items()}
                    print(report["status"], flush=True)
                    return
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(2)
    finally:
        (ROOT / "preview4.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stage", action="store_true")
    p.add_argument("--seconds", type=int, default=10)
    opts = p.parse_args()
    async with connect("dmtransfer", getpass("Bitvise dmtransfer: ")) as files:
        await watch(files, opts.seconds, opts.stage)


if __name__ == "__main__":
    asyncio.run(main())
