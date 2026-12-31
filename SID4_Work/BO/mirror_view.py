"""Read the dedicated SID4 instrument view. Never submits a mirror task."""

import argparse
import asyncio
import hashlib
import io
import json
import re
import time
from getpass import getpass
from PIL import Image
from mirror_layout import identify
from sid4_link import WORK, connect

OUT = WORK / "inspections"
MAX_PACKET = (1 << 22) + 256
STATES = {
    "NO_SID4": "未找到 SID4 窗口",
    "NO_MIRROR": "SID4 已打开，镜控窗口未显示",
    "AMBIGUOUS": "发现多个镜控窗口，停止采集",
    "UNCONFIRMED": "无法核对 SID4 窗口归属",
    "MINIMIZED": "镜控窗口已最小化",
    "BUSY": "窗口无响应",
    "WINDOW": "镜控窗口",
    "DIALOG": "镜控窗口暂不可操作，可能有弹窗",
    "NO_PIXELS": "未取得有效像素",
    "ERROR": "采集出错",
    "END": "回传已结束",
}


def unpack(raw):
    head, sep, data = raw.partition(b"\n")
    match = re.fullmatch(
        rb"SID4VIEW1 ([a-f0-9]{32}) ([1-9][0-9]{0,8}) ([A-Z0-9_]+) (-|[0-9]{1,3},[0-9]{1,3},[0-9]{1,3})",
        head,
    )
    if not sep or not match or len(raw) > MAX_PACKET:
        raise ValueError("无效回传包")
    sid, seq, state, counts = [v.decode("ascii") for v in match.groups()]
    if state not in STATES or bool(data) != (state in ("WINDOW", "DIALOG")):
        raise ValueError("回传状态与图像不一致")
    if data:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            if not (240 <= im.width <= 2560 and 160 <= im.height <= 1600):
                raise ValueError("画面尺寸异常")
            im.load()
            low, high = im.convert("L").getextrema()
            if high - low < 20:
                raise ValueError("空白画面")
    return sid, int(seq), state, counts, data


class Fresh:
    def __init__(self):
        self.sid, self.seq, self.changed, self.live = None, 0, 0, False

    def update(self, sid, seq, now):
        if sid != self.sid or seq < self.seq or now - self.changed > 4:
            self.sid, self.seq, self.changed, self.live = sid, seq, now, False
        elif seq > self.seq:
            self.seq, self.changed, self.live = seq, now, True
        return self.live


async def stage(files):
    name = "SID4_View.exe"
    binary = (WORK / "receiver" / name).read_bytes()
    old = await files.read(name, 1048576)
    if old is None:
        await files.publish(name, binary)
    elif old != binary:
        raise ValueError("远端同名文件与本地不同，保留原件")
    if await files.read(name, 1048576) != binary:
        raise IOError("回读不一致")
    report = {
        "directory": await files.sftp.realpath("SID4_Exchange"),
        "file": name,
        "sha256": hashlib.sha256(binary).hexdigest(),
        "status": "TRANSFER_VERIFIED",
        "session_ready_present": (await files.read("session.ready")) is not None,
    }
    print(report, flush=True)
    (OUT / "delivery.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


class Viewer:
    def __init__(self):
        import tkinter as tk

        self.ui = tk.Tk()
        self.ui.title("SID4   ·   只读镜控画面")
        self.ui.geometry("900x690")
        self.status = tk.Label(
            self.ui, bg="#112139", fg="white", font=("Microsoft YaHei UI", 12), pady=12
        )
        self.status.pack(fill="x")
        self.image = tk.Label(self.ui, bg="#09131f")
        self.image.pack(expand=True, fill="both")
        self.done = False
        self.ui.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        self.done = True

    def show(self, text, data):
        from PIL import ImageTk

        self.status.configure(text=text)
        photo = None
        if data:
            with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
                im.thumbnail((880, 616))
                photo = ImageTk.PhotoImage(im)
        self.image.configure(image=photo or "")
        self.image.photo = photo
        self.ui.update()


async def watch(files, seconds, viewer=None):
    fresh = Fresh()
    deadline = time.monotonic() + seconds
    previous = None
    dest = OUT / "last-observation.json"
    try:
        while time.monotonic() < deadline and not (viewer and viewer.done):
            async with asyncio.timeout(4):
                raw = await files.read("mirror.view", MAX_PACKET)
            data = None
            meta = {"observed_at": time.time(), "live": False}
            if raw is None:
                text = "未收到 Win7 镜控回传"
                fresh = Fresh()
            else:
                sid, seq, state, counts, data = unpack(raw)
                live = fresh.update(sid, seq, time.monotonic()) and state != "END"
                meta.update(
                    session=sid, seq=seq, state=state, live=live, save_load_apply=counts
                )
                if live:
                    text = (
                        STATES[state]
                        + "   |   可调用的 Save / Load / Apply 数量   "
                        + counts
                    )
                    if data:
                        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                            meta["layout"] = identify(image)
                        text += "   |   " + (
                            "双面板已定位" if meta["layout"] else "布局待核对"
                        )
                        tmp = OUT / "last.part"
                        tmp.write_bytes(data)
                        tmp.replace(OUT / "last.png")
                        meta["png_sha256"] = hashlib.sha256(data).hexdigest()
                else:
                    data = None
                    text = (
                        STATES[state] if state == "END" else "等待连续新帧，旧图不展示"
                    )
            if text != previous:
                print(text, flush=True)
                previous = text
            dest.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            if viewer:
                viewer.show(text + ("   #%d" % seq if data else ""), data)
            for _ in range(10):
                if viewer:
                    viewer.ui.update()
                    if viewer.done:
                        break
                await asyncio.sleep(0.08)
    finally:
        if viewer:
            viewer.ui.destroy()
        if dest.exists():
            report = json.loads(dest.read_text(encoding="utf-8"))
            report.update(watch_ended_at=time.time(), live=False)
            dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("本次观察已结束。历史文件仅供核查。")


async def main(stage_first=False, seconds=7200, headless=False):
    OUT.mkdir(exist_ok=True)
    async with connect("dmtransfer", getpass("Bitvise dmtransfer: ")) as files:
        if stage_first:
            await stage(files)
        await watch(files, seconds, None if headless else Viewer())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--seconds", type=int, default=7200)
    opt = parser.parse_args()
    asyncio.run(main(opt.stage, opt.seconds, opt.headless))
