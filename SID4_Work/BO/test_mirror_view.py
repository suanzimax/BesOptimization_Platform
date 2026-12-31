import os
import asyncio
import json
from unittest.mock import patch
import mirror_view
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import unittest

from mirror_view import Fresh, WORK, unpack
from mirror_layout import identify
from PIL import Image


class ViewerTests(unittest.TestCase):
    def test_handover_photos(self):
        folder = WORK.parent / "SID4_Work/fixtures/photos"
        for path in folder.glob("*.jpg"):
            with Image.open(path) as image:
                result = identify(image)
            if path.name != "02_Mirror_Load.jpg":
                self.assertIsNone(result, path.name)
        with Image.open(folder / "02_Mirror_Load.jpg") as image:
            result = identify(image)
        self.assertLess(abs(result["left_scale"][0] - 154), 4)
        self.assertLess(abs(result["right_scale"][0] - 608), 4)

    def test_freshness(self):
        f = Fresh()
        self.assertFalse(f.update("a", 50, 0))
        self.assertFalse(f.update("a", 50, 1))
        self.assertTrue(f.update("a", 51, 2))
        self.assertFalse(f.update("a", 51, 7))
        self.assertFalse(f.update("a", 50, 8))
        self.assertTrue(f.update("a", 51, 9))
        self.assertFalse(f.update("b", 52, 10))

    def test_invalid(self):
        prefix = b"SID4VIEW1 " + b"d" * 32 + b" 23 "
        for tail in (
            b"WINDOW -\n",
            b"UNKNOWN -\n",
            b"END -\nabc",
            b"WINDOW -\nbad",
            b"NO_SID4",
        ):
            with self.assertRaises((ValueError, OSError)):
                unpack(prefix + tail)

    def test_isolated_windows(self):
        framework = Path(os.environ["windir"]) / "Microsoft.NET/Framework/v4.0.30319"
        with TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Fixture.exe"
            refs = ["UIAutomationClient", "UIAutomationTypes", "WindowsBase"]
            run(
                [
                    framework / "csc.exe",
                    "/nologo",
                    "/target:winexe",
                    "/define:VIEW_TEST",
                    "/main:Fixture",
                    "/out:" + str(exe),
                    "/platform:x86",
                    *[
                        "/reference:" + str(framework / "WPF" / (lib + ".dll"))
                        for lib in refs
                    ],
                    "MirrorView.cs",
                    "ViewFixture.cs",
                ],
                cwd=WORK / "receiver",
                check=True,
            )
            run([exe, tmp], timeout=12, check=True)

            def get(name):
                return unpack((Path(tmp) / (name + ".view")).read_bytes())

            for name, state in (
                ("empty", "NO_SID4"),
                ("main", "NO_MIRROR"),
                ("double", "AMBIGUOUS"),
            ):
                self.assertEqual(get(name)[2:], (state, "-", b""))
            first, second = get("first"), get("second")
            self.assertEqual(first[0], second[0])
            self.assertGreater(second[1], first[1])
            # Off-screen controls must not be reported as actionable, even
            # when PrintWindow returns a valid frame with four drawn buttons.
            self.assertEqual(second[2:4], ("WINDOW", "0,0,0"))
            self.assertTrue(second[4].startswith(b"\x89PNG"))

            # Exercise the same viewer pipeline with the test frames only.
            class Source:
                count = 0

                async def read(self, name, limit):
                    self.count += 1
                    file = "first.view" if self.count == 1 else "second.view"
                    return (Path(tmp) / file).read_bytes()

            class Sink:
                done = False
                frames = []

                def __init__(self):
                    self.ui = self

                def update(self):
                    pass

                def destroy(self):
                    pass

                def show(self, status, data):
                    self.frames.append(data)
                    self.done = len(self.frames) == 2

            with patch.object(mirror_view, "OUT", Path(tmp)):
                sink = Sink()
                asyncio.run(mirror_view.watch(Source(), 5, sink))
                self.assertEqual(sink.frames, [None, second[4]])
                self.assertEqual((Path(tmp) / "last.png").read_bytes(), second[4])
                meta = json.loads((Path(tmp) / "last-observation.json").read_text())
                self.assertFalse(meta["live"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
