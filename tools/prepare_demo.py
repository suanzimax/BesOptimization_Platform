"""Prepare an isolated, synthetic Windows demo. Never connects to an instrument."""

import csv
import hashlib
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "SID4_Work"
TARGET = ROOT / "generated" / "demo" / "SID4_Work"
BO = TARGET / "BO"
RX = TARGET / "receiver"
TEST = TARGET / "replays" / "station-fixture"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, old, new):
    text = path.read_text(encoding="utf8")
    if old not in text:
        raise RuntimeError(f"Missing template in {path.name}")
    path.write_text(text.replace(old, new), encoding="utf8")


def shape(vector, left=False):
    line = "\t".join(map(str, vector))
    kind = "\r\nApplied voltages\t" if left else "\nSet-up\t"
    return (line + kind + "01/02/2020 01:02:03 PM" + ("" if left else "\n")).encode(
        "ascii"
    )


def fixtures():
    rng = random.Random(5139)
    base = [500 + 8 * i for i in range(52)]
    seed = TARGET / "fixtures" / "seed"
    configs = seed / "config"
    configs.mkdir(parents=True, exist_ok=True)
    TEST.mkdir(parents=True, exist_ok=True)
    csv_path = seed / "lhs_data.csv"
    with csv_path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [f"a{i}" for i in range(52)]
            + [
                "energy",
                "shot_mean",
                "shot_std",
                "repeat_count",
                "shot_var",
                "repeat_values",
            ]
        )
        for i in range(34):
            offsets = [rng.randint(-190, 190) for _ in range(10)]
            vector = [v + (offsets[j] if j < 10 else 0) for j, v in enumerate(base)]
            mean = (
                20000000
                - 12 * sum((x - 35) ** 2 for x in offsets)
                + rng.randint(-15000, 15000)
            )
            sd = 100000 + i * 3000
            writer.writerow(
                [*vector, mean, mean, sd, 3, sd**2, f"{mean - sd},{mean},{mean + sd}"]
            )
            if i < 33:
                (configs / f"mock{i:02d}.txt").write_bytes(shape(vector))
    shutil.copyfile(csv_path, BO / "lhs_data.csv")
    ref = shape(base, True)
    candidate = shape([base[0] + 22] + base[1:])
    (TEST / "TEST_ONLY_01.txt").write_bytes(candidate)
    (BO / "00102.txt").write_bytes(ref)
    (RX / "00102.txt").write_bytes(ref)
    for path in [BO / "sid4_loop.py", RX / "Receiver.cs"]:
        replace(
            path,
            "8bad7d44f5447b98ab72d465e789ea9c077b75df70bc48a7276479550a9112c6",
            digest(ref),
        )
    replace(
        RX / "PreviewCheck.cs",
        "1e55f3f9bbc29fdd8a4e8ed2d4659e925211983a40f12a2881c6c6cb2c4f03de",
        digest(candidate),
    )
    # A drawing for testing geometry only. Never a capture from an operator.
    img = Image.new("RGB", (700, 571), "#0f2338")
    pen = ImageDraw.Draw(img)
    pen.text((180, 58), "SYNTHETIC TEST  /  NO HARDWARE", fill="white")
    for x in (180, 495):
        pen.ellipse((x - 86, 200, x + 86, 372), fill="#dbeff7", outline="#569cbd")
        for n, r in [(1, 0), (6, 18), (12, 36), (18, 54), (15, 72)]:
            for i in range(n):
                a = i * 2 * math.pi / n
                u, v = x + r * math.sin(a), 286 - r * math.cos(a)
                pen.ellipse((u - 3, v - 3, u + 3, v + 3), fill="#158379")
    for x, y, t in [
        (143, 170, "CURRENT"),
        (477, 170, "PLAN"),
        (318, 296, "APPLY"),
        (180, 418, "SAVE"),
        (449, 418, "SAVE"),
        (499, 418, "LOAD"),
        (467, 444, "SELECT"),
    ]:
        pen.rectangle((x, y, x + 41, y + 10), fill="#fed987")
        pen.text((x, y - 1), t, fill="#15344a")
    img.save(TEST / "first.png")
    for name in ["preview-now.png", "v2-now.png"]:
        shutil.copyfile(TEST / "first.png", TEST / name)
    photos = TARGET / "fixtures" / "photos"
    photos.mkdir(parents=True, exist_ok=True)
    white = Image.new("RGB", (700, 500), "white")
    white.save(photos / "negative.jpg")
    draw = ImageDraw.Draw(white)
    for x in [154, 608]:
        draw.rectangle((x, 125, x + 13, 195), fill="red")
        draw.rectangle((x, 210, x + 13, 280), fill="blue")
    white.save(photos / "02_Mirror_Load.jpg", quality=98)


def compile_demo():
    framework = (
        Path(os.environ["windir"]) / "Microsoft.NET" / "Framework" / "v4.0.30319"
    )
    csc = framework / "csc.exe"
    if not csc.is_file():
        raise SystemExit(f"Missing .NET Framework compiler: {csc}")

    def build(out, flags, sources, entry=None):
        args = [
            str(csc),
            "/nologo",
            "/noconfig",
            "/target:exe",
            "/platform:x86",
            "/define:" + flags,
            "/out:" + out + ".exe",
            "/reference:System.dll",
            "/reference:System.Core.dll",
        ]
        if entry:
            args += [
                "/main:" + entry,
                "/reference:System.Drawing.dll",
                "/reference:System.Windows.Forms.dll",
                "/resource:" + str(TEST / "first.png") + ",reference.png",
            ]
            args += [
                "/reference:" + str(framework / "WPF" / (lib + ".dll"))
                for lib in ("UIAutomationClient", "UIAutomationTypes", "WindowsBase")
            ]
        subprocess.run(args + sources, cwd=RX, check=True)

    build("Replay", "TEST", ["Receiver.cs", "Replay.cs"])
    build("StationReplay", "TEST,STATION", ["Receiver.cs", "Replay.cs"])
    common = ["Receiver.cs", "Desktop.cs", "PreviewDialog.cs", "PreviewCheck.cs"]
    build(
        "GuiFixture",
        "PREVIEWCHECK,STATION,TEST,DIALOG_FIXTURE,PREVIEW_FIXTURE,LOCAL_E2E",
        common + ["Station.cs", "GuiFixture.cs"],
        "GuiFixture",
    )
    # Receipt tests only round-trip the bytes of a local test build.
    replace(
        BO / "preview_receipts.py",
        'PROGRAM = "SID4_PreviewCheck4.exe"',
        'PROGRAM = "GuiFixture.exe"',
    )
    replace(BO / "station_server.py", "PORT = 8794", "PORT = 8795")
    html = BO / "station" / "index.html"
    replace(html, "面形实验台", "离线演练 · 合成数据")
    replace(html, 'id="connect"', 'id="connect" disabled')
    js = BO / "station" / "app.js"
    replace(js, '<option value="field">', '<option value="field" disabled>')
    replace(js, "使用交接训练数据", "使用合成训练数据")


def main():
    if os.name != "nt":
        raise SystemExit("Use Windows 11 with the .NET Framework compiler.")
    if TARGET.resolve() != TARGET or (
        TARGET.exists() and not (TARGET / "DEMO_ONLY").is_file()
    ):
        raise SystemExit("Refusing to modify an unmarked or redirected directory")
    TARGET.mkdir(parents=True, exist_ok=True)
    (TARGET / "DEMO_ONLY").write_text("Synthetic. Do not deploy.", encoding="utf8")
    for sub in ("BO", "receiver"):
        for path in (SOURCE / sub).rglob("*"):
            if not path.is_file() or path.suffix not in {
                ".py",
                ".html",
                ".js",
                ".css",
                ".svg",
                ".cs",
            }:
                continue
            dest = TARGET / path.relative_to(SOURCE)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    fixtures()
    compile_demo()
    env = dict(
        os.environ, OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", OMP_NUM_THREADS="1"
    )
    subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "bench_bo.py"], cwd=BO, env=env, check=True
    )
    print("Ready:", BO)


if __name__ == "__main__":
    main()
