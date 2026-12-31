"""Exercise the web workflow in a temp directory. No network, device, or CLI."""

import asyncio
import base64
import time
import tempfile
import unittest
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch
import station_server as srv

HOST = f"http://127.0.0.1:{srv.PORT}"


def b64(b):
    return base64.b64encode(b).decode("ascii")


class Station(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(
            patch.multiple(
                srv,
                ROOT=Path(tmp.name),
                logs=deque(maxlen=200),
                busy="",
                failure="",
                active="",
                chat={},
                last_ai="",
                mailbox=None,
                camera=dict(
                    state="offline", seq=0, connected=False, seen=0, picture=None
                ),
            )
        )
        self.enterContext(
            patch.object(srv, "connect", side_effect=AssertionError("no real device"))
        )
        self.cli = srv.app.test_client()
        self.kw = dict(base_url=HOST, headers={"X-Station": srv.token, "Origin": HOST})
        srv.initialize()
        self.start = self.wait()

    def get(self, k):
        return self.cli.get("/api/" + k, **self.kw)

    def wait(self, error=False):
        deadline = time.monotonic() + 50
        while srv.busy and time.monotonic() < deadline:
            time.sleep(0.03)
        self.assertFalse(srv.busy)
        s = self.get("state").get_json()
        self.assertEqual(bool(s["error"]), error, s["error"])
        return s

    def post(self, k, **body):
        return self.cli.post("/api/" + k, json={"tag": srv.active, **body}, **self.kw)

    def test_resume_after_locked_csv(self):
        initial = self.start
        with patch.object(Path, "replace", side_effect=PermissionError("locked")):
            result = self.post("record", job=initial["job"], shots=[11500000, 12000000])
            self.assertEqual(result.status_code, 200)
            state = self.wait(True)
        self.assertEqual(state["phase"], "recorded")
        self.assertIn("measurements.csv", state["error"])
        self.assertEqual(len(state["history"]), 1)
        self.assertEqual(self.post("next").status_code, 200)
        state = self.wait()
        self.assertEqual((state["n"], state["phase"]), (2, "verified"))
        self.assertEqual(state["history"][0]["mean"], 11750000)
        self.assertEqual(len(state["history"]), 2)
        with self.get("csv?tag=" + initial["tag"]) as result:
            self.assertIn(b"11750000", result.data)
        self.assertFalse(srv.connect.called)

    def test_recommend_record_recover(self):
        s = self.start
        self.assertEqual((s["n"], s["phase"]), (1, "verified"))
        self.assertEqual(len(s["values"]), 52)
        u = "txt?tag=" + s["tag"] + "&job=" + s["job"]
        with self.get(u) as txt:
            self.assertEqual(srv.sha(txt.data), s["digest"])
        self.assertEqual(self.post("record", job=s["job"], shots=[-1]).status_code, 400)
        shots = [12500000, 13000000]
        self.assertEqual(
            self.post("record", job=s["job"], shots=shots).status_code, 200
        )
        t = self.wait()
        self.assertEqual((t["n"], t["phase"]), (2, "verified"))
        self.assertNotEqual(s["job"], t["job"])
        self.assertNotEqual(s["values"], t["values"])
        self.assertEqual(t["history"][0]["mean"], 12750000)
        durations = self.get("state?wait=1&timing=1").get_json()["timing"]
        for name in ("record", "recommend", "txt", "replay", "next"):
            self.assertGreater(durations[name]["median"], 0)
        self.assertNotIn("load", durations)
        self.assertNotIn("apply", durations)
        self.assertNotIn("transfer", durations)
        self.assertIsNone(durations["next"]["p95"])
        self.assertEqual(srv.timing.summary(list(range(1, 21)))["p95"], 19)
        self.assertEqual(self.get(u).status_code, 409)
        self.post("record", job=s["job"], shots=shots)
        self.assertEqual(len(self.wait(True)["history"]), 2)
        with self.get("csv?tag=" + s["tag"]) as csv:
            self.assertIn(b"12750000", csv.data)
        self.assertIn("events", self.get("audit").get_json())
        srv.active = ""
        srv.initialize()
        self.assertEqual(self.get("state").get_json()["job"], t["job"])
        with patch.object(srv, "ask_model", return_value="ok") as ai:
            self.assertEqual(
                self.post("ask", question="波动如何").get_json()["answer"], "ok"
            )
            ctx = ai.call_args.args[1]
            self.assertAlmostEqual(
                ctx["最近各轮统计"][0]["样本标准差"], 353553.39, places=2
            )
            self.assertNotIn("values", ctx)

    def test_boundary(self):
        self.assertEqual(self.cli.get("/api/state", base_url=HOST).status_code, 403)
        self.assertEqual(
            self.cli.post(
                "/api/new", json={}, base_url=HOST, headers={"X-Station": srv.token}
            ).status_code,
            403,
        )
        self.assertEqual(self.get("frame").status_code, 404)
        self.assertEqual(self.post("record", tag="old", shots=[0]).status_code, 400)
        self.assertFalse(self.start["actions"]["apply"])
        self.post("send", job=self.start["job"])
        self.wait(True)
        srv.connect.assert_not_called()

    def field(self):
        self.post(
            "new",
            mode="field",
            auto_send=True,
            seed=b64((srv.HERE / "lhs_data.csv").read_bytes()),
        )
        s = self.wait()
        self.assertEqual(s["phase"], "prepared")
        return s

    def test_field_exports(self):
        s = self.field()
        self.assertIsNone(s["receipt"])
        job = s["job"]
        self.post("record", job=job, shots=[4])
        self.assertEqual(self.wait(True)["phase"], "prepared")
        raw = (Path(s["directory"]) / s["filename"]).read_bytes()
        v = raw.splitlines()[0]

        def packet(numbers=v):
            return {
                k: b64(
                    numbers
                    + b"\r\n"
                    + label
                    + b"\t1/2/2026 1:00:0"
                    + str(i).encode()
                    + b" PM"
                )
                for i, (k, label) in enumerate(
                    [
                        ("right", b"Set-up"),
                        ("left1", b"Applied voltages"),
                        ("left2", b"Applied voltages"),
                    ]
                )
            }

        good = packet()
        for bad in [
            dict(good, right=b64(raw)),
            dict(good, left2=b64(base64.b64decode(good["left1"]) + b"\n")),
            dict(good, left1=good["left2"], left2=good["left1"]),
            packet(b"0\t" + v.split(b"\t", 1)[1]),
        ]:
            self.post("compare", job=job, packet=bad)
            self.assertEqual(self.wait(True)["evidence"], [])
        self.post("compare", job=job, packet=good)
        self.assertEqual(self.wait()["phase"], "verified")
        self.post("record", job=job, shots=[12000000])
        t = self.wait()
        self.post(
            "compare",
            job=t["job"],
            packet=packet(
                (Path(t["directory"]) / t["filename"]).read_bytes().splitlines()[0]
            ),
        )
        self.assertIn("上轮", self.wait(True)["error"])
        srv.connect.assert_not_called()

    def test_auto_send_is_file_only(self):
        storage = {}

        class Local:
            async def read(self, name):
                return storage.get(name)

            async def publish(self, name, raw):
                assert name not in storage
                storage[name] = raw

        @asynccontextmanager
        async def local(*args):
            yield Local()

        srv.camera["connected"] = True
        srv.mailbox = "test"
        with patch.object(srv, "connect", local):
            s = self.field()
            name = "PLAN_" + s["job"] + ".txt"
            self.assertEqual(list(storage), [name])
            self.assertEqual(srv.sha(storage[name]), s["receipt"]["sha256"])
            durations = self.get("state?timing=1").get_json()["timing"]
            self.assertEqual(durations["transfer"]["count"], 1)
            self.assertNotIn("replay", durations)
            self.assertFalse(s["evidence"])
            self.post("send", job=s["job"])
            self.assertEqual(self.wait()["phase"], "prepared")
            storage[name] = b"invalid"
            self.post("send", job=s["job"])
            self.assertEqual(self.wait(True)["phase"], "prepared")
            self.assertEqual(storage[name], b"invalid")
            self.assertEqual(
                self.get("state?timing=1").get_json()["timing"]["transfer"]["count"], 2
            )

    def test_collect_stable_exports(self):
        store = {}

        class Local:
            async def read(self, name):
                return store.get(name)

            async def publish(self, name, data):
                store[name] = data

        @asynccontextmanager
        async def local(*args):
            yield Local()

        srv.camera["connected"] = True
        srv.mailbox = "test"
        cache = {}

        def poll():
            asyncio.run(
                srv.collect_exports(Local(), list(store), cache, srv.link_epoch)
            )
            return self.get("state").get_json()["phase"]

        with patch.object(srv, "connect", local):
            s = self.field()
        name = "PLAN_" + s["job"] + ".txt"
        nums = store[name].splitlines()[0]
        for i, k in enumerate(["right", "left1", "left2"]):
            self.assertEqual(poll(), "prepared")
            label = b"Set-up" if not i else b"Applied voltages"
            store[s["job"] + "." + k + ".txt"] = (
                nums + b"\r\n" + label + b"\t1/2/2026 1:00:0" + str(i).encode() + b" PM"
            )
        store["pending.lock"] = b"busy"
        self.assertEqual(poll(), "prepared")
        self.assertEqual(poll(), "prepared")
        del store["pending.lock"]
        valid = store[name]
        store[name] = b"changed"
        self.assertEqual(poll(), "prepared")
        self.assertEqual(poll(), "prepared")
        self.assertIn("目标文件已变化", srv.failure)
        store[name] = valid
        self.assertEqual(poll(), "prepared")
        self.assertEqual(poll(), "verified")
        self.assertEqual(poll(), "verified")
        self.assertFalse(srv.failure)
        self.assertEqual(len(store), 4)

    def connect_fixture(self, fault="ok"):
        """Local-only test transport with C# replay; never opens a socket."""
        import subprocess
        import sid4_loop
        import preview_receipts as proof

        root = srv.ROOT / "isolated"
        root.mkdir()
        process = subprocess.Popen(
            [
                str(srv.WORK / "receiver" / "StationReplay.exe"),
                str(root),
                str(srv.HERE / "00102.txt"),
                "apply",
                fault,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        def shutdown():
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=5)

        self.addCleanup(shutdown)
        self.enterContext(patch.multiple(srv, armed=None, station_stage=""))
        until = time.monotonic() + 6
        while not (root / "session.ready").exists() and time.monotonic() < until:
            time.sleep(0.04)
        ready = (root / "session.ready").read_bytes()
        self.assertTrue(ready.endswith(b" test"))
        sid = ready.split()[0].decode("ascii")

        class FakeFiles(sid4_loop.Folder):
            async def read(self, name, limit=4096):
                data = await super().read(name, limit)
                if name == "session.ready":
                    return data.replace(b" test", b" live")
                if name.endswith(".ms") and fault == "timing":
                    return b"wrong"
                if name.endswith(".right.txt") and fault == "pause":
                    srv.pause("测试暂停")
                return data

        files = FakeFiles(root)
        prefix = "station-" + sid
        (root / (prefix + ".limits")).write_bytes(b"17000 250 2")
        for suffix in [
            "before-left",
            "repeat-left",
            "candidate-left",
            "after-left",
            "armed-left",
        ]:
            (root / (prefix + "-" + suffix + ".txt")).write_bytes(srv.BASE)
        original = srv.BASE.splitlines()[0] + b"\r\nSet-up\t1/2/2026 3:58:10 PM"
        for suffix in [
            "before-right",
            "repeat-right",
            "after-right",
            "candidate-right",
        ]:
            (root / (prefix + "-" + suffix + ".txt")).write_bytes(
                proof.TARGET if suffix == "candidate-right" else original
            )
        info, _, _ = asyncio.run(srv.station_control.preflight(files))

        @asynccontextmanager
        async def local(*args):
            yield files

        self.enterContext(patch.object(srv, "connect", local))
        self.post(
            "new", mode="field", seed=b64((srv.HERE / "lhs_data.csv").read_bytes())
        )
        s = self.wait()
        srv.mailbox = "fixture"
        srv.camera = dict(
            state=srv.VIEW["WINDOW"],
            seq=1,
            picture=b"fixture",
            seen=time.time(),
            located=True,
            connected=True,
            proof=info,
        )
        return (
            root,
            s,
            dict(job=s["job"], sid=sid, digest=s["digest"], confirm="APPLY", count=2),
        )

    def test_bounded_station_two_rounds(self):
        root, s, body = self.connect_fixture()
        self.assertEqual(
            self.post("arm", **dict(body, digest="stale")).status_code, 400
        )
        self.assertEqual(self.post("arm", **dict(body, count=3)).status_code, 400)
        self.assertEqual(self.post("arm", **body).status_code, 200)
        self.assertEqual(self.post("arm", **body).status_code, 400)
        first = self.wait()
        self.assertEqual(first["phase"], "verified")
        self.assertEqual(first["actions"]["remaining"], 1)
        self.assertIn("timing", first["evidence"])
        srv.camera["seen"] = time.time()
        self.post("record", job=s["job"], shots=[11500000, 12000000])
        second = self.wait()
        self.assertEqual(second["n"], 2)
        self.assertEqual(second["phase"], "verified")
        self.assertFalse(second["actions"]["apply"])
        self.assertEqual((root / "calls.log").read_text().count("APPLY"), 2)
        self.assertEqual(
            self.get("state?timing=1").get_json()["timing"]["apply"]["count"], 2
        )

    def test_reject_incomplete_preflight(self):
        root, s, body = self.connect_fixture()
        from sid4_loop import Folder

        name = "station-" + body["sid"] + ".log"

        async def inspect(footer):
            return await srv.station_control.inspect_stage(
                Folder(root), name, b"10:23:40 SAVE_VERIFIED\n" + footer, srv.ROOT
            )

        self.assertEqual(asyncio.run(inspect(b""))["status"], "SAVE_VERIFIED")
        end = b"10:23:50 CANDIDATE_AND_RESTORE_OK"
        self.assertEqual(asyncio.run(inspect(end))["status"], "NEW_PLAN_AND_RESTORE")
        (root / ("station-" + body["sid"] + "-after-right.txt")).write_bytes(srv.BASE)
        with self.assertRaises(ValueError):
            asyncio.run(inspect(end))
        self.post("arm", **body)
        self.assertEqual(self.wait(True)["phase"], "prepared")
        self.assertFalse(list(root.glob("*.job")))

    def test_pause_before_commit(self):
        root, s, body = self.connect_fixture("pause")
        self.post("arm", **body)
        self.assertEqual(self.wait(True)["phase"], "review_required")
        self.assertFalse(list(root.glob("*.go")))
        self.assertFalse((root / "calls.log").exists())

    def test_failed_receipt_after_click_is_not_retried(self):
        root, s, body = self.connect_fixture("timing")
        self.post("arm", **body)
        self.assertEqual(self.wait(True)["phase"], "review_required")
        self.assertEqual(self.post("arm", **body).status_code, 400)
        self.assertEqual((root / "calls.log").read_text().count("APPLY"), 1)
        self.assertFalse(srv.armed)
