"""Exercise only the local Tk panel and an isolated replay, never the instrument."""

import contextlib
import io
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import experiment_gui as gui


class PanelTests(unittest.TestCase):
    def test_readings(self):
        self.assertEqual(gui.readings("1.25e7 0，2"), [12500000, 0, 2])
        for value in ["", "a", "-1", "nan", "1e309", ",", "1 " * 1001]:
            with self.assertRaises(ValueError):
                gui.readings(value)

    def test_session(self):
        root = gui.tk.Tk()
        root.withdraw()
        panel = gui.Panel(root)

        def wait(until):
            end = time.monotonic() + 50
            while not until() and time.monotonic() < end:
                root.update()
                if panel.failed:
                    self.fail(panel.log.get("1.0", "end"))
                time.sleep(0.025)
            self.assertTrue(until(), panel.log.get("1.0", "end"))

        try:
            with (
                tempfile.TemporaryDirectory() as tmp,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                dest = Path(tmp)
                (dest / "receiver").mkdir()
                shutil.copyfile(
                    gui.ROOT / "receiver/Replay.exe", dest / "receiver/Replay.exe"
                )
                with patch.object(gui.experiment, "ROOT", dest):
                    self.assertEqual(panel.mode, "demo")
                    self.assertFalse(panel.waiting)
                    panel.primary.invoke()
                    wait(lambda: panel.waiting)
                    first = panel.path
                    self.assertEqual(first.read_bytes(), panel.data)
                    panel.input.insert(0, "-2")
                    panel.submit_btn.invoke()
                    self.assertTrue(panel.waiting)
                    panel.input.delete(0, "end")
                    panel.input.insert(0, "1.25e7 12510000")
                    panel.submit_btn.invoke()
                    panel.submit()
                    self.assertFalse(panel.waiting)
                    wait(lambda: panel.waiting)
                    self.assertNotEqual(panel.path, first)
                    self.assertEqual(panel.path.read_bytes(), panel.data)
                    panel.pause.invoke()
                    wait(lambda: panel.task is None)
                    with contextlib.closing(
                        sqlite3.connect(panel.directory / "rounds.sqlite")
                    ) as db:
                        jobs = db.execute(
                            "SELECT phase FROM jobs ORDER BY n"
                        ).fetchall()
                        self.assertEqual(jobs, [("recorded",), ("verified",)])
                    self.assertTrue((panel.directory / "measurements.csv").exists())
                    self.assertFalse((dest / "runs").exists())
                    panel.select("apply")
                    self.assertFalse(panel.waiting)
                    self.assertIsNone(panel.path)
                    self.assertEqual(panel.txt.cget("state"), "disabled")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
