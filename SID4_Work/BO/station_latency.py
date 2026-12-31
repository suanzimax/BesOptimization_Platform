"""Successful, monotonic timings only. Never include input values or credentials."""

import json
import math
import statistics
import threading
from collections import defaultdict
from datetime import datetime
from time import perf_counter

lock = threading.Lock()


def note(root, stage, started, job=None):
    ms = round((perf_counter() - started) * 1000, 2)
    return record_ms(root, stage, ms, job)


def record_ms(root, stage, ms, job):
    event = dict(
        time=datetime.now().isoformat(timespec="seconds"), job=job, stage=stage, ms=ms
    )
    try:
        with lock, (root / "timings.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(event) + "\n")
    except OSError:
        # A diagnostics failure may never cause a retry of a completed task.
        return False
    return True


def summary(values):
    return dict(
        count=len(values),
        last=values[-1],
        median=round(statistics.median(values), 2),
        p95=sorted(values)[math.ceil(0.95 * len(values)) - 1]
        if len(values) >= 20
        else None,
    )


def samples(root):
    try:
        with lock, (root / "timings.jsonl").open("rb") as f:
            f.seek(max(0, f.seek(0, 2) - 256 * 1024))
            lines = f.read().splitlines()[-1000:]
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            event = json.loads(line)
            if (
                isinstance(event["stage"], str)
                and isinstance(event["ms"], (int, float))
                and math.isfinite(event["ms"])
                and event["ms"] >= 0
            ):
                events.append(event)
        except (ValueError, TypeError, KeyError):
            continue
    return events


def stats(root):
    grouped = defaultdict(list)
    for item in samples(root):
        grouped[item["stage"]].append(item["ms"])
    return {key: summary(values) for key, values in grouped.items()}
