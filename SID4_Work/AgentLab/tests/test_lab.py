import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import server
from analysis_tools import model_answer


class LabTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        db = patch.object(server, "DB", Path(self.temp.name) / "test.db")
        db.start()
        self.addCleanup(db.stop)
        server.init()
        self.v = server.api({"action": "state"})

    def do(self, action, **d):
        v = server.api(
            {"id": self.v["id"], "rev": self.v["rev"], "action": action, **d}
        )
        if "rev" in v:
            self.v = v
        return v

    def new(self, budget=20):
        self.do(
            "new", name="演练", ref="A", candidate="B", operator="测试", budget=budget
        )

    def group(self, role, label, vals):
        self.do("plan", label=label, role=role, count=len(vals))
        for val in vals:
            self.do(
                "shot",
                value=val,
                group=len(self.v["run"]["groups"]),
                confirmed=True,
                label=label,
            )

    def test_import(self):
        v = self.v
        s = v["summary"]
        self.assertEqual(
            (s["n"], s["surfaces"], s["raw"], s["top"]), (164, 32, 161, 16)
        )
        self.assertAlmostEqual(s["avg"], 23751733.67319756)
        self.assertEqual(v["run"]["excluded"], [{"id": 33, "same": 16}])
        self.assertEqual(v["plan"]["label"], "#15")
        self.assertIn("13.8%", self.do("ask", q="对比 #15 和 #16")["text"])
        self.assertIn("汇总", self.do("round", group=1)["text"])
        with self.assertRaises(ValueError):
            self.do("plan", label="a", role="参考", count=1)
        with self.assertRaises(ValueError):
            self.do("import", name="测试", csv="a,b\n1,2")
        source = (server.ROOT / "samples" / "2026-06-18.csv").read_text()
        self.do("import", name="快照2", csv=source)
        self.assertEqual(len(self.v["runs"]), 2)
        self.assertEqual(self.v["summary"], s)

    def test_human(self):
        self.new(8)
        self.do("skip", note="换班")
        self.do("plan", label="A", role="参考", count=3)
        data = dict(confirmed=True, label="A", group=1, value=0)
        stale = self.v["rev"]
        for invalid in [
            dict(value="nan"),
            dict(value="inf"),
            dict(value=-2),
            dict(label="B"),
            dict(confirmed=False),
        ]:
            with self.assertRaises(ValueError):
                self.do("shot", **{**data, **invalid})
        self.do("shot", **data)
        with self.assertRaises(ValueError):
            self.do("shot", rev=stale, **data)
        self.do("state")
        self.assertEqual(self.v["summary"]["n"], 1)
        with self.assertRaises(ValueError):
            self.do("plan", label="B", role="候选", count=2)
        self.do("close", note="提前结束")
        self.do("review", group=1, text="复测")
        self.do("void", shot=1, note="演练剔除")
        self.assertIn("重新审阅", self.do("round", group=1)["text"])
        self.assertEqual(self.v["summary"]["left"], 7)
        self.assertEqual(self.v["summary"]["n"], 0)
        self.assertIn("演练剔除", self.do("export")["text"])
        with self.assertRaises(ValueError):
            self.do("plan", label="B", role="候选", count=8)

    def test_correction_keeps_original(self):
        self.new()
        self.group("参考", "A", [10, 200, 30])
        self.do("conclusion", text="初判")
        self.do("correct", shot=2, value=20, note="核对键入")
        self.assertEqual(self.v["summary"]["avg"], 20)
        self.assertEqual(self.v["summary"]["used"], 3)
        self.assertEqual(self.v["run"]["groups"][0]["shots"][1]["value"], 200)
        self.assertIn("待复核", self.do("report")["text"])
        self.assertIn("核对键入", self.do("round", group=1)["text"])

    def test_holdout(self):
        self.new(10)
        self.group("参考", "A", [100, 110, 120])
        self.group("候选", "B", [800, 10, 400])
        self.do("lock", label="B")
        self.assertEqual(self.v["plan"]["count"], 2)
        with self.assertRaises(ValueError):
            self.group("候选", "C", [200])
        self.group("验证", "A", [10, 10])
        self.group("验证", "B", [12, 12])
        self.assertAlmostEqual(self.v["summary"]["gain"], 0.2)
        self.assertEqual(self.v["summary"]["left"], 0)
        self.do("conclusion", text="仅描述")
        self.assertIn("20.0%", self.do("report")["text"])
        self.assertIn("仅描述", self.do("report")["text"])
        self.assertIn("逐轮改进意见", self.do("report")["text"])

    def test_profile(self):
        self.new()
        for vals in [[1] * 51, [2.2] * 52]:
            with self.assertRaises(ValueError):
                self.do("plan", label="A", role="参考", count=1, vector=vals)
        self.do("plan", label="A", role="参考", count=1, vector=[1] * 52)
        self.do("shot", value=100, confirmed=True, label="A", group=1)
        with self.assertRaises(ValueError):
            self.do("plan", label="A", role="参考", count=1, vector=[2] * 52)
        with self.assertRaises(ValueError):
            self.do("plan", label="B", role="候选", count=1, vector=[1] * 52)

    def test_summary_boundary(self):
        q = "复盘第 15 组"
        text = self.do("preview", q=q)["text"]
        self.assertNotIn("vector", text)
        self.assertNotIn("3213,-538", text)
        self.assertIn("第 15 组", text)
        with patch("server.model_answer") as call:
            with self.assertRaises(ValueError):
                self.do("model", q=q, approved="wrong")
            call.assert_not_called()
        with self.assertRaises(ValueError):
            model_answer(text, dict(endpoint="http://example.org/", model="t"))

    def test_local_only_blocks_external_calls_before_network(self):
        with patch.object(server, "LOCAL_ONLY", True), patch.object(
            server, "DEEPSEEK_KEY", "dummy"
        ), patch.object(server, "model_answer") as remote:
            v = self.do("state")
            self.assertTrue(v["info"]["localOnly"])
            self.assertIsNone(v["info"]["deepseek"])
            q = "能看出系统漂移吗？"
            self.assertIn("只有 1 组", v["quick"][q])
            self.assertEqual(v["quick"][q], self.do("ask", q=q)["text"])
            for action in ("deepseek", "codex", "model", "ping"):
                with self.assertRaisesRegex(ValueError, "本地统计模式"):
                    self.do(action, q=q)
            remote.assert_not_called()

    def test_deepseek_disconnect_then_save_shot(self):
        self.new()
        self.do("plan", label="A", role="参考", count=3)
        q = "能看出系统漂移吗？"
        approved = self.do("preview", q=q)["text"]
        with patch.object(server, "DEEPSEEK_KEY", "dummy"), patch(
            "urllib.request.build_opener"
        ) as opener:
            opener.return_value.open.side_effect = ConnectionResetError()
            with self.assertRaisesRegex(ValueError, "模型"):
                self.do("deepseek", q=q, approved=approved, include=True)
        v = self.do("shot", label="A", confirmed=True, group=1, value=123)
        self.assertEqual(v["summary"]["n"], 1)
        self.assertEqual(self.do("state")["run"]["groups"][0]["raw"], [123])

    def test_deepseek_session(self):
        q = "演示问题"
        with patch.object(server, "DEEPSEEK_KEY", "dummy-private"), patch.object(
            server, "model_answer", return_value="ok"
        ) as call:
            self.assertNotIn("dummy-private", json.dumps(self.do("state")))
            with self.assertRaises(ValueError):
                self.do("deepseek", q=q, include=True, approved="invalid")
            call.assert_not_called()
            self.do(
                "deepseek",
                q=q,
                include=False,
                connection={"endpoint": "https://example.org"},
            )
            self.assertEqual(call.call_args.args[0], q)
            self.assertEqual(
                call.call_args.args[1]["endpoint"],
                "https://api.deepseek.com/chat/completions",
            )
            payload = self.do("preview", q=q)["text"]
            self.do("deepseek", q=q, include=True, approved=payload)
            self.assertEqual(call.call_args.args[0], payload)
            self.assertNotIn(b"dummy-private", server.DB.read_bytes())

    def test_deepseek_history(self):
        cfg = dict(
            endpoint=server.DEEPSEEK_URL,
            model=server.DEEPSEEK_MODEL,
            key="dummy-private",
        )
        with patch("urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
            history = [
                dict(role=("user", "assistant")[i % 2], content=str(i))
                for i in range(12)
            ]
            self.assertEqual(model_answer("last", cfg, history=history), "ok")
            body = json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertEqual(body["messages"][1:-1], history[-8:])
            self.assertEqual(body["messages"][-1]["content"], "last")
            with self.assertRaises(ValueError):
                model_answer(
                    "bad", cfg, history=[dict(role="system", content="test")] * 2
                )

    def test_three_model_protocols(self):
        self.new()
        self.group("参考", "A", [100, 200, 300])
        captures = []

        class Stub(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                captures.append((self.path, self.headers, body))
                if self.path == "/messages":
                    data = {"content": [dict(type="text", text="模拟三")]}
                elif self.path == "/responses":
                    data = {
                        "output": [
                            {"content": [dict(type="output_text", text="模拟二")]}
                        ]
                    }
                elif self.path == "/chat":
                    data = {"choices": [{"message": {"content": "模拟一"}}]}
                else:
                    data = {}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Stub) as http:
            t = threading.Thread(target=http.serve_forever, daemon=True)
            t.start()
            try:
                q = "请复盘第 1 组"
                preview = self.do("preview", q=q)["text"]
                for protocol, result in [
                    ("chat", "模拟一"),
                    ("responses", "模拟二"),
                    ("messages", "模拟三"),
                ]:
                    cfg = dict(
                        endpoint=f"http://127.0.0.1:{http.server_port}/{protocol}",
                        protocol=protocol,
                        model="lab-test",
                        key="isolated-dummy-token",
                    )
                    self.assertEqual(
                        self.do("model", connection=cfg, approved=preview, q=q)["text"],
                        result,
                    )
                cfg["endpoint"] = cfg["endpoint"].replace("/messages", "/invalid")
                with self.assertRaises(ValueError):
                    self.do("model", connection=cfg, approved=preview, q=q)
                self.assertEqual(
                    captures[0][1]["Authorization"], "Bearer isolated-dummy-token"
                )
                self.assertEqual(captures[2][1]["x-api-key"], "isolated-dummy-token")
                self.assertNotIn("isolated-dummy-token", self.do("export")["text"])
                self.assertNotIn(b"isolated-dummy-token", server.DB.read_bytes())
            finally:
                http.shutdown()


if __name__ == "__main__":
    unittest.main()
