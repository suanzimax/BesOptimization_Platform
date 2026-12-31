"""Stage only the reviewed, attended station in the existing exchange. No job."""

import asyncio
import json
from datetime import datetime
from getpass import getpass
from preview_receipts import TEST, TARGET
from sid4_link import connect, WORK
from sid4_loop import BASE, sha, require


async def stage(password):
    name = "SID4_Station.exe"
    exe = (WORK / "receiver" / name).read_bytes()
    require(
        sha(exe) == "REPLACE_WITH_APPROVED_BUILD_SHA256",
        "Local build has changed",
    )
    async with connect("dmtransfer", password) as files:
        require(await files.read("pending.lock") is None, "Pending task")
        require(await files.read("session.ready") is None, "Existing session")
        require(
            await files.read("00102.txt") == BASE and await files.read(TEST) == TARGET,
            "Preflight input mismatch",
        )
        old = await files.read(name, 1048576)
        if old is None:
            await files.publish(name, exe)
        require(
            await files.read(name, 1048576) == exe,
            "Existing program differs; nothing overwritten",
        )
        result = dict(
            time=datetime.now().astimezone().isoformat(),
            file="SID4_Exchange/" + name,
            sha256=sha(exe),
            bytes=len(exe),
            readback=True,
            started=False,
        )
        (WORK / "inspections" / "station-delivery.json").write_text(
            json.dumps(result, indent=2), encoding="utf8"
        )
        print(result)


if __name__ == "__main__":
    asyncio.run(stage(getpass("Bitvise dmtransfer: ")))
