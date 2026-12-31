"""Explicit manual link benchmark. Sends only inert .check files to the exchange."""

import asyncio
import json
from getpass import getpass
from time import perf_counter
from uuid import uuid4
from sid4_link import WORK, connect
from station_latency import summary


async def measure(password):
    samples = []
    start = perf_counter()
    async with connect("dmtransfer", password) as files:
        setup = round((perf_counter() - start) * 1000, 2)
        for _ in range(20):
            name = "latency-" + uuid4().hex + ".check"
            data = (
                ("Timing only. Not a voltage file. " + name)
                .encode("ascii")
                .ljust(300, b".")
            )
            t = perf_counter()
            if await files.read(name) is not None:
                raise ValueError("Unexpected existing probe")
            await files.publish(name, data)
            if await files.read(name) != data:
                raise ValueError("Probe mismatch")
            samples.append(round((perf_counter() - t) * 1000, 2))
            await files.sftp.remove(files.path(name))
            await asyncio.sleep(0.1)
    result = dict(
        setup_once_ms=setup,
        publish_and_read_ms=summary(samples),
        bytes_per_probe=300,
        samples_ms=samples,
    )
    (WORK / "latency-link.json").write_text(
        json.dumps(result, indent=2), encoding="utf8"
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(measure(getpass("Bitvise dmtransfer: ")))
