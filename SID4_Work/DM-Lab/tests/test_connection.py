import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import server


class DeepSeekConnect(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(server, "DEEPSEEK_VERIFIED", None))
        self.enterContext(patch.object(server, "DEEPSEEK_KEY", "test-value"))

    def test_only_a_matching_reply_counts(self):
        with patch.object(
            server.secrets, "token_hex", return_value="9fcab7"
        ), patch.object(
            server, "model_answer", side_effect=["Wrong", "DM-9FCAB7"]
        ) as call:
            with self.assertRaisesRegex(ValueError, "未通过"):
                server.api(dict(action="deepseek_probe"))
            self.assertIs(server.DEEPSEEK_VERIFIED, False)
            response = server.api(dict(action="deepseek_probe"))
            self.assertEqual(response["text"], "DeepSeek 已连接")
            self.assertIs(server.DEEPSEEK_VERIFIED, True)
            self.assertNotIn("场次", call.call_args.args[0])
            self.assertNotIn("test-value", str(response))

    def test_replace_bad_key(self):
        def respond(prompt, cfg, **kwargs):
            if cfg["key"] == "invalid":
                raise ValueError("HTTP 401")
            return prompt.splitlines()[-1]

        stream = io.StringIO()
        with patch.object(server, "model_answer", side_effect=respond), patch.object(
            server.getpass, "getpass", side_effect=["invalid", "valid-example"]
        ), patch("builtins.input", return_value="k"), patch.object(
            server.diagnostics, "record"
        ), redirect_stdout(
            stream
        ):
            self.assertTrue(server.configure_deepseek())
        self.assertIn("HTTP 401", stream.getvalue())
        self.assertNotIn("valid-example", stream.getvalue())
        self.assertEqual(server.DEEPSEEK_KEY, "valid-example")
        self.assertIs(server.DEEPSEEK_VERIFIED, True)

    def test_local_mode_never_starts_probe(self):
        with patch.object(server, "LOCAL_ONLY", True), patch.object(
            server, "model_answer"
        ) as call:
            with self.assertRaises(ValueError):
                server.api(dict(action="deepseek_probe"))
            with self.assertRaises(ValueError):
                server.configure_deepseek()
            call.assert_not_called()
