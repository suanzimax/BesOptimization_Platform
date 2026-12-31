"""Isolated, synthetic local HTTP measurements. No Win7 or external calls."""

import http.client
import json
import logging
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
import station_server as srv
from station_latency import stats, summary


def benchmark():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(srv, "ROOT", Path(tmp)),
        patch.object(srv, "connect", side_effect=AssertionError("offline only")),
        srv.StationHTTPServer("127.0.0.1", 0, srv.app) as httpd,
    ):
        srv.PORT = httpd.server_address[1]
        srv.initialize()
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()

        def request(path, body=None):
            con = http.client.HTTPConnection("127.0.0.1", srv.PORT, timeout=8)
            try:
                con.request(
                    "POST" if body else "GET",
                    "/api/" + path,
                    json.dumps(body) if body else None,
                    {
                        "Content-Type": "application/json",
                        "X-Station": srv.token,
                        "Origin": f"http://127.0.0.1:{srv.PORT}",
                    },
                )
                response = con.getresponse()
                data = json.loads(response.read())
                assert response.status == 200 and not data.get("error"), data.get(
                    "error"
                )
                return data
            finally:
                con.close()

        try:
            until = time.monotonic() + 45
            while srv.busy and time.monotonic() < until:
                time.sleep(0.05)
            state = request("state")
            assert state["opts"]["mode"] == "demo" and state["phase"] == "verified"
            tag = state["tag"]
            api = []
            for i in range(30):
                a = time.perf_counter()
                request("state")
                api.append(round(1000 * (time.perf_counter() - a), 2))
            cycles = []
            for i, interval in enumerate([1.6, 0, 0, 1.6] * 4):
                start = time.perf_counter()
                old = state
                request(
                    "record",
                    dict(
                        tag=tag, job=old["job"], shots=[12000000 + 1000 * i, 13000000]
                    ),
                )
                state = request("state")
                while state["busy"] and time.perf_counter() - start < 60:
                    if interval:
                        time.sleep(interval)
                    state = request("state" if interval else "state?wait=1")
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                assert state["phase"] == "verified" and state["n"] == old["n"] + 1
                assert state["job"] != old["job"] and len(state["values"]) == 52
                cycles.append(
                    dict(interval_ms=int(interval * 1000), elapsed_ms=elapsed)
                )
                print(i + 1, interval, elapsed, flush=True)
            out = dict(
                mode="demo",
                http_ms=summary(api),
                backend_ms=stats(Path(state["directory"])),
                submit_to_state_ms={
                    (str(period) if period else "on_finish"): summary(
                        [c["elapsed_ms"] for c in cycles if c["interval_ms"] == period]
                    )
                    for period in (1600, 0)
                },
                cycles=cycles,
            )
            assert not srv.connect.called
            print(json.dumps(out, indent=2))
            (srv.WORK / "latency-demo.json").write_text(
                json.dumps(out, indent=2), encoding="utf8"
            )
        finally:
            httpd.shutdown()
            worker.join()


if __name__ == "__main__":
    benchmark()
