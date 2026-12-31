import json, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import subprocess
import server, diagnostics, codex_bridge as cli
from integrated import process, valid
from lab import load_csv


class PlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = load_csv((server.ROOT / "samples/2026-06-18.csv").read_text(), "test")

    def test_surfaces(self):
        for op in ("lhs", "gp", "rf"):
            data = process(self.r, dict(op=op, count=15, seed=42))
            for z in data["items"]:
                self.assertTrue(valid(z, data["base"]))
        self.assertIn("RMSE", process(self.r, dict(op="diagnose"))["text"])
        z[51] += 1
        with self.assertRaises(ValueError):
            process(self.r, dict(op="txt", vector=z))

    def test_xlsx_csv(self):
        rows = process(self.r, dict(op="lhs", count=12, seed=42))["items"]
        book = process(self.r, dict(op="xlsx", items=rows))["file"]
        self.assertEqual(
            process(self.r, dict(op="xls", file=book, row=4))["items"], [rows[2]]
        )
        r = load_csv(process(self.r, dict(op="csv"))["text"], "roundtrip")
        # CSV IDs are row numbers, so removing duplicate row 33 renumbers row 34.
        self.assertEqual(r["groups"][-1]["id"], 33)
        self.assertEqual(self.r["groups"][-1]["id"], 34)

        def records(data):
            return [
                {k: v for k, v in g.items() if k not in ("id", "label")}
                for g in data["groups"]
            ]

        self.assertEqual(records(r), records(self.r))

    def test_prompt(self):
        history = [dict(role="user", content="Q" + str(i)) for i in range(12)]
        prompt = cli.prompt_for(self.r, "问题", history, False)
        obj = json.loads(prompt.split("\n", 1)[1])
        self.assertEqual(len(obj["历史对话"]), 8)
        self.assertEqual(obj["本次"], {"问题": "问题"})
        self.assertNotIn(
            str(self.r["groups"][0]["vector"]), cli.prompt_for(self.r, "问题", [], True)
        )

    def test_cli_contract(self):
        def invoke(args, **fields):
            self.assertEqual(args[-1], "-")
            self.assertNotIn("DM-413", args)
            self.assertIn("read-only", args)
            self.assertIn("DM-413", fields["input"])
            reply = "421" if "加 8" in fields["input"] else "DM-413"
            event = dict(
                type="item.completed", item=dict(type="agent_message", text=reply)
            )
            return subprocess.CompletedProcess(
                args, 0, json.dumps(event) + '\n{"type":"turn.completed"}', ""
            )

        with patch.object(cli, "binary", return_value="codex"), patch.object(
            cli.secrets, "randbelow", return_value=313
        ), patch.object(cli.subprocess, "run", side_effect=invoke):
            self.assertIn("421", cli.probe())
        with patch.object(cli, "binary", return_value="codex"), patch.object(
            cli.subprocess, "run", side_effect=subprocess.TimeoutExpired("cmd", 1)
        ):
            with self.assertRaisesRegex(ValueError, "超时"):
                cli.probe()
            self.assertFalse(cli.status()["ok"])

    def test_log(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            diagnostics, "DIR", Path(tmp)
        ), patch.object(diagnostics.logger, "handlers", []):
            try:
                q = dict(action="codex", q="SECRET", connection={"key": "SECRET"})
                diagnostics.tracked(q, lambda _: dict(text="SECRET"))
                with self.assertRaises(ValueError):
                    diagnostics.tracked(q, lambda _: int("SECRET"))
                items = diagnostics.recent()["items"]
                self.assertNotIn("SECRET", json.dumps(items))
                self.assertEqual([x["level"] for x in items], ["ERROR", "INFO"])
            finally:
                for h in diagnostics.logger.handlers:
                    h.close()
