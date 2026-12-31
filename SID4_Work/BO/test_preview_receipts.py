"""Pure offline checks. All six exports below are test data."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json
from types import SimpleNamespace
from unittest.mock import patch
import preview_receipts as receipt

from check_roundtrip import LocalReplay
from preview_receipts import verify, TARGET
from sid4_loop import BASE, Folder


class Evidence(unittest.TestCase):
    def setUp(self):
        plan = BASE.replace(b"Applied voltages", b"Set-up")
        self.records = {
            "before-left": BASE,
            "before-right": plan,
            "candidate-left": BASE,
            "candidate-right": TARGET,
            "after-left": BASE,
            "after-right": plan,
        }

    def test_six_and_four(self):
        self.assertEqual(verify(self.records, True), "NEW_PLAN_AND_RESTORE")
        self.assertEqual(verify(self.records, False), "SAME_PLAN_ONLY")

    def test_reject_change_at_each_stage(self):
        for name in self.records:
            with self.subTest(name=name):
                raw = self.records[name]
                orig, rest = raw.split(b"\t", 1)
                changed = str(int(orig) + 1).encode() + b"\t" + rest
                altered = {**self.records, name: changed}
                with self.assertRaises(ValueError):
                    verify(altered, True)

    def test_reject_wrong_panel_and_unchanged(self):
        with self.assertRaises(ValueError):
            verify({**self.records, "candidate-left": TARGET}, True)
        with self.assertRaises(ValueError):
            verify(
                {**self.records, "before-right": TARGET, "after-right": TARGET}, True
            )


class FileBoundary(unittest.IsolatedAsyncioTestCase):
    async def check_receipt(self, body, exports, fail=None):
        prefix = "preview4-" + "d" * 32
        files = {
            receipt.PROGRAM: (receipt.WORK / "receiver" / receipt.PROGRAM).read_bytes(),
            "00102.txt": BASE,
            receipt.TEST: TARGET,
            "previewcheck-" + "c" * 32 + ".log": b"STOP Unexpected dialog",
            "preview4-" + "a" * 32 + ".log": b"CANDIDATE_AND_RESTORE_OK",
            prefix + ".log": body,
        }
        files.update(
            {prefix + "-" + name + ".txt": data for name, data in exports.items()}
        )

        class Local:
            def __init__(self):
                self.sftp = self

            async def scandir(self, _):
                for name in files:
                    yield SimpleNamespace(
                        filename=name,
                        attrs=SimpleNamespace(
                            mtime=12 if name.startswith(prefix) else 10
                        ),
                    )

            async def read(self, name, limit=4096):
                return files.get(name)

        with TemporaryDirectory() as temp, patch.object(receipt, "ROOT", Path(temp)):
            if fail:
                with self.assertRaisesRegex(ValueError, fail):
                    await receipt.watch(Local(), 0, False)
            else:
                await receipt.watch(Local(), 0, False)
            result = json.loads((Path(temp) / "preview4.json").read_text())
            self.assertEqual(result["log"], prefix + ".log")
            return result["status"]

    async def test_latest_error_not_old_success(self):
        self.assertEqual(
            await self.check_receipt(b"STOP Unexpected dialog", {}), "STOPPED"
        )

    async def test_missing_evidence_not_success(self):
        self.assertNotIn(
            await self.check_receipt(
                b"CANDIDATE_AND_RESTORE_OK", {}, "Missing evidence"
            ),
            ("NEW_PLAN_AND_RESTORE", "SAME_PLAN_ONLY"),
        )

    async def test_independent_check_six_exports(self):
        fixture = Evidence()
        fixture.setUp()
        self.assertEqual(
            await self.check_receipt(b"CANDIDATE_AND_RESTORE_OK", fixture.records),
            "NEW_PLAN_AND_RESTORE",
        )

    async def test_only_txt_leaves_local_replay(self):
        with TemporaryDirectory() as a, TemporaryDirectory() as b:
            bridge = LocalReplay(
                Folder(a), Folder(b), {"target": TARGET, "job": "fixture"}
            )
            for suffix in ["ping", "job", "go"]:
                await bridge.publish("fixture." + suffix, b"test")
            self.assertEqual(list(Path(b).iterdir()), [])
            with self.assertRaises(ValueError):
                await bridge.publish("fixture.txt", BASE)
            await bridge.publish("fixture.txt", TARGET)
            self.assertEqual(
                [x.name for x in Path(b).iterdir()],
                ["TEST_ONLY_DO_NOT_APPLY_fixture.txt"],
            )
            self.assertEqual((Path(a) / "fixture.txt").read_bytes(), TARGET)


if __name__ == "__main__":
    unittest.main(verbosity=2)
