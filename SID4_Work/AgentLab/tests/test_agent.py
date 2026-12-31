import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent
import server
from integrated import DEFAULT
from lab import new_run


class AgentTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server, "DB", Path(temp) / "agent.db"))
        self.enterContext(patch.object(server, "cli_status", return_value="offline"))
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", None))
        server.init()
        self.base = dict(
            name="模拟", ref="A", candidate="B", operator="模拟员", budget=30
        )
        self.v = server.api({"action": "new", **self.base})

    def send(self, action, **kw):
        v = server._api(
            dict({"action": action, "id": self.v["id"], "rev": self.v["rev"]}, **kw)
        )
        if "rev" in v:
            self.v = v
        return v

    def current(self):
        return self.v["run"]["agent"]["current"]

    def decide(self, mode="accept", **kw):
        self.send("decision", mode=mode, proposal=self.current()["id"], **kw)

    def record(self, *values):
        for x in values:
            g = self.v["run"]["groups"][-1]
            self.send("shot", label=g["label"], group=g["id"], value=x, confirmed=True)

    def test_closed_loop_and_stale_decision(self):
        self.assertEqual(self.current()["options"][0]["role"], "参考")
        original = self.current()["id"]
        self.decide()
        self.assertIsNone(self.current())
        self.record(100, 101)
        self.assertIsNone(self.current())
        self.record(99)
        self.assertEqual(self.current()["round"], 1)
        self.assertEqual(self.current()["options"][0]["label"], "B")
        with self.assertRaises(ValueError):
            self.send("decision", mode="accept", proposal=original)
        self.decide("edit", label="C", count=2, note="演练")
        self.record(130, 110)
        self.assertEqual(self.current()["options"][0]["label"], "A")
        self.decide()
        self.record(40, 45, 42)
        self.assertIn("复核参考", self.current()["title"])
        old = self.current()["id"]
        self.send("correct", shot=6, value=99, note="验证")
        self.assertNotEqual(self.current()["id"], old)
        self.assertIn("修改后批准", self.send("report")["text"])
        self.assertIn("Agent 决策记录", self.send("round", group=1)["text"])
        self.send("state")
        self.assertEqual(self.v["summary"]["used"], 8)

    def test_reject_budget_and_holdout(self):
        self.decide("reject", note="等待")
        self.assertEqual(self.current()["status"], "rejected")
        with self.assertRaises(ValueError):
            self.decide()
        self.send("configure", budget=12, batch=3, reserve=50, goal="测试")
        self.decide()
        self.record(100, 100, 100)
        self.decide()
        self.record(110, 110, 110)
        self.assertEqual(self.current()["options"][0]["kind"], "lock")
        self.decide()
        self.assertEqual(self.v["run"]["locked"], "B")
        with self.assertRaises(ValueError):
            self.decide("edit", label="C", count=2, note="不允许")
        self.decide()
        self.record(100, 100, 100)
        self.decide()
        self.record(120, 120, 120)
        self.assertEqual(self.current()["status"], "finished")
        self.assertAlmostEqual(self.v["summary"]["gain"], 0.2)
        with self.assertRaises(ValueError):
            self.decide()
        with self.assertRaises(ValueError):
            self.send("configure", budget=11)

    def test_correction_void_and_early_close(self):
        self.decide()
        self.record(10)
        self.send("close", note="中断")
        self.assertEqual(self.current()["trigger"], "提前结束")
        self.send("void", shot=1, note="无效")
        self.assertEqual(self.current()["trigger"], "作废读数")
        self.assertEqual(self.current()["options"][0]["label"], "A")
        self.assertEqual(self.v["summary"]["left"], 29)
        with self.assertRaises(ValueError):
            self.decide("edit", label="A", count=30, note="超支")

    def test_model_consent_and_allowlist(self):
        with self.assertRaises(ValueError):
            self.send("configure", auto=True, budget=10)
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "test-only"))
        self.send("configure", auto=True, budget=10, goal="预算演练")
        for response in (
            '{"tool":"run_shell"}',
            '{"choice":0,"reason":"跳过工具"}',
            "bad",
        ):
            token = self.current()["id"]
            server.finish_consult(server.DB, self.v["id"], token, lambda _: response)
            self.send("state")
            self.assertEqual(self.current()["model"], "failed")
            self.assertFalse(self.v["run"]["groups"])
            self.send("replan")
        token = self.current()["id"]
        calls = []

        def invoke(prompt):
            calls.append(prompt)
            return (
                '{"tool":"recent"}'
                if len(calls) == 1
                else '{"choice":0,"reason":"请核实参考"}'
            )

        server.finish_consult(server.DB, self.v["id"], token, invoke)
        self.send("state")
        self.assertEqual(self.current()["model"], "ok")
        self.assertEqual(len(calls), 2)
        self.assertIn("没有匹配", calls[1])
        self.assertNotIn("test-only", str(calls))
        with self.assertRaises(ValueError):
            self.send("decision", mode="accept", proposal=token)

    def test_rejected_while_worker_waits(self):
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "test-only"))
        self.send("configure", auto=True, budget=12)
        calls = []

        def race(prompt):
            calls.append(prompt)
            self.decide("reject", note="改计划")
            return '{"tool":"memory"}'

        server.finish_consult(server.DB, self.v["id"], self.current()["id"], race)
        self.send("state")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.current()["status"], "rejected")

    def test_generated_candidate_needs_human_and_no_raw_prompt(self):
        self.decide(vector=DEFAULT)
        self.record(99, 100, 101)
        other = DEFAULT.copy()
        other[0] += 10
        self.decide(vector=other)
        self.record(121, 122, 120)
        self.decide()
        self.record(103, 105, 104)
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "test-only"))
        self.send("configure", auto=True, budget=30)
        n = len(self.current()["options"])
        calls = []

        def invoke(prompt):
            calls.append(prompt)
            return (
                '{"tool":"gp"}'
                if len(calls) == 1
                else json.dumps({"choice": n, "reason": "候选仅供复测"})
            )

        server.finish_consult(server.DB, self.v["id"], self.current()["id"], invoke)
        self.send("state")
        c = self.current()
        self.assertEqual(c["model"], "ok")
        self.assertNotIn(str(DEFAULT), str(calls))
        self.assertEqual(len(self.v["run"]["groups"]), 3)
        with self.assertRaises(ValueError):
            self.decide()
        self.decide(checked=True)
        self.assertEqual(
            self.v["run"]["groups"][-1]["vector"], c["options"][n]["vector"]
        )

    def test_probe_is_synthetic_and_readonly(self):
        before = server.DB.read_bytes()
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "dummy"))
        self.enterContext(patch.object(server.diagnostics, "record"))
        with patch.object(
            server,
            "deepseek_call",
            side_effect=[
                {"text": '{"tool":"recent"}'},
                {"text": '{"choice":0,"reason":"模拟"}'},
            ],
        ) as model:
            result = server.api({"action": "agent_probe", "q": "PRIVATE", "id": 404})
            self.assertIn("自检通过", result["text"])
            self.assertNotIn("PRIVATE", str(model.call_args_list))
            self.assertEqual(server.DB.read_bytes(), before)
        with patch.object(server, "LOCAL_ONLY", True), patch.object(
            server, "deepseek_call"
        ) as model:
            with self.assertRaises(ValueError):
                server.api({"action": "agent_probe"})
            model.assert_not_called()

    def test_restart_requires_new_authorization(self):
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "dummy"))
        self.send("configure", auto=True, budget=20)
        with patch.object(agent, "SESSION", "other-process"), patch.object(
            server, "background"
        ) as worker:
            result = server.api({"action": "state", "id": self.v["id"]})
            self.assertFalse(result["info"]["auto"])
            self.assertEqual(result["run"]["agent"]["current"]["model"], "interrupted")
            worker.assert_not_called()
