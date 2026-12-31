"""Start a bounded, resumable SID4 experiment. By default run a local replay."""

import argparse
import asyncio
import csv
import io
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from contextlib import asynccontextmanager
from datetime import datetime
import time
import uuid

from sid4_loop import Run, Folder, FIELDS, HERE, REFERENCE, require
from sid4_profile import decode

ROOT = HERE.parent
STATES = {
    "bytes_verified": "接收端文件逐字节一致",
    "loading": "已发布 Load 任务，等待 SID4 导出",
    "plan_checked": "已核对右侧全部 52 个值",
    "commit_pending": "提交 Apply，状态尚未确认，禁止重发",
    "verified": "左侧两次导出均与目标一致，软件加载已确认",
    "already_current": "原来已是目标，未重复 Apply，左侧两次回读一致",
    "preview_done": "右侧预览通过，未执行 Apply",
}


def stamp(text):
    print(datetime.now().strftime("%H:%M:%S"), text, flush=True)


def choose_file(label, ext):
    import tkinter as tk
    from tkinter.filedialog import askopenfilename

    root = tk.Tk()
    root.withdraw()
    try:
        name = askopenfilename(title=label, filetypes=[(ext, "*." + ext)], parent=root)
        require(name, "已取消选择")
        return Path(name)
    finally:
        root.destroy()


def ask_mode():
    print("\nSID4  |  面形加载与逐发测量\n")
    print("  1  离线演练（默认，两轮模拟，不连接目标机）")
    print("  2  只测试 SFTP 登录、写入及回读")
    print("  3  实机 PREVIEW（只加载右侧，不点 Apply）")
    print("  4  实机 APPLY（自动推荐 → 加载确认 → 手动录入 → 下一轮）")
    print("  5  录入演练（模拟 SID4，手动输入每轮结果）")
    print("  6  只读查看 SID4 镜控窗口（不加载面形）")
    choice = input("选择 1–6：").strip() or "1"
    if choice == "6":
        return ["view"]
    if choice == "1":
        return ["demo"]
    if choice == "2":
        return ["probe"]
    if choice == "5":
        return ["demo", "--manual", "--rounds", "100"]
    require(choice in ("3", "4"), "无此选项")
    mode = "preview" if choice == "3" else "apply"
    args = [mode]
    folder = (
        input(
            "默认使用 SFTP。若已有双端共享目录，可输入 SID4_Exchange 路径，否则直接回车："
        )
        .strip()
        .strip('"')
    )
    if folder:
        args.extend(["--folder", folder])
    if mode == "preview":
        args.extend(
            ["--profile", str(choose_file("选择通过核对的历史 Set-up TXT", "txt"))]
        )
    else:
        run = input("场次名（英文字母、数字、下划线或短横线）：").strip()
        args.extend(["--run", run])
        if not (ROOT / "runs" / ("run-" + run) / "rounds.sqlite").exists():
            args.extend(
                [
                    "--seed",
                    str(choose_file("选择与本场目标和基准一致的 BO 训练表副本", "csv")),
                ]
            )
        args.extend(
            [
                "--rounds",
                input(
                    "本次最多几轮 [20]，每轮输入实测值后再继续，直接回车可暂停："
                ).strip()
                or "20",
            ]
        )
        if input("如需指定首轮面形输入 T，否则回车让 BO 推荐：").strip().upper() == "T":
            args.extend(["--profile", str(choose_file("请选择本场 Set-up TXT", "txt"))])
    return args


@asynccontextmanager
async def transport(opts):
    if opts.mode == "demo":
        with TemporaryDirectory(prefix="sid4-replay-") as tmp:
            with subprocess.Popen(
                [
                    ROOT / "receiver" / "Replay.exe",
                    tmp,
                    HERE / "00102.txt",
                    "apply",
                    "ok",
                ],
                stdout=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as proc:
                try:
                    async with asyncio.timeout(8):
                        while not (Path(tmp) / "session.ready").is_file():
                            require(proc.poll() is None, "回放程序未启动")
                            await asyncio.sleep(0.04)
                    yield Folder(tmp)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                    proc.wait(timeout=5)
    elif opts.folder:
        require(opts.folder.name == "SID4_Exchange", "请指定名为 SID4_Exchange 的目录")
        yield Folder(opts.folder)
    else:
        from sid4_link import connect, login

        ui = getattr(opts, "ui", None)
        async with connect(*(ui.login() if ui else login())) as files:
            yield files


def load_measurement(path, job, digest):
    with path.open("rb") as source:
        raw = source.read(65537)
    require(len(raw) <= 65536, "诊断文件过大")
    packet = json.loads(raw.decode("utf-8-sig"))
    require(
        isinstance(packet, dict)
        and packet.get("job") == job
        and packet.get("sha256") == digest
        and packet.get("unit") == "protons"
        and packet.get("valid") is True,
        "测量任务、摘要、单位或有效标志不符",
    )
    return packet["shots"]


async def measurements(opts, run, row):
    job, digest = row["job"], row["digest"]
    if opts.mode == "demo" and not opts.manual:
        return [11000000 + row["n"], 12500000, 14200000]
    if not opts.watch:
        if getattr(opts, "ui", None):
            return await opts.ui.measure(row["n"])
        while True:
            raw = await asyncio.to_thread(
                input,
                "本轮实测质子数（个），输入后回车自动继续。多发用空格分隔，直接回车暂停：",
            )
            if not raw.strip():
                return None
            try:
                values = [
                    float(x) for x in raw.replace(",", " ").replace("，", " ").split()
                ]
                if 1 <= len(values) <= 1000 and all(
                    0 <= x < float("inf") for x in values
                ):
                    return values
            except ValueError:
                pass
            print("输入无效，请输入非负数，例如 1.25e7。当前轮次未提交。")
    directory = run.root / "diagnostics"
    directory.mkdir(exist_ok=True)
    request = directory / (job + ".request.json")
    if not request.exists():
        body = dict(
            job=job, sha256=digest, unit="protons", round=row["n"], state=row["phase"]
        )
        tmp = directory / (uuid.uuid4().hex + ".part")
        tmp.write_text(json.dumps(body), encoding="utf-8")
        tmp.rename(request)
    path = directory / (job + ".shots.json")
    stamp("等待本场诊断结果 " + str(path))
    async with asyncio.timeout(opts.wait):
        while not path.exists():
            if (run.root / "STOP").exists():
                return None
            await asyncio.sleep(0.2)
    return load_measurement(path, job, digest)


def seed_data(opts):
    if opts.mode == "demo":
        return (
            HERE.parents[1]
            / "SID4_Work/fixtures/seed/lhs_data.csv"
        ).read_bytes()
    if opts.seed:
        raw = opts.seed.read_bytes()
        if (
            raw
            == (
                HERE.parents[1]
                / "SID4_Work/fixtures/seed/lhs_data.csv"
            ).read_bytes()
        ):
            ask = opts.ui.ask if getattr(opts, "ui", None) else input
            require(
                ask(
                    "这是原始 34 行历史表（含一条重复）。仅在确认同一实验口径并保留重复记录时输入 USE34："
                ).strip()
                == "USE34",
                "未确认沿用历史训练数据",
            )
        return raw
    require(
        opts.profile is not None, "新场次需要 --seed 本场训练表或 --profile 已核对文件"
    )
    output = io.StringIO()
    csv.writer(output).writerow(FIELDS)
    return output.getvalue().encode("ascii")


async def main(opts):
    ui = getattr(opts, "ui", None)
    demo = opts.mode == "demo"
    if opts.mode == "probe":
        from sid4_link import probe, login

        path = await probe(*login())
        stamp("SFTP 测试文件已写入并回读一致，目录 " + path)
        return
    mode = "preview" if opts.mode == "preview" else "apply"
    if demo:
        require(
            not (opts.folder or opts.seed or opts.profile or opts.watch or opts.run),
            "演练不接受现场配置",
        )
        opts.run = "demo-" + uuid.uuid4().hex[:10]
        stamp("离线演练，模拟 SID4。演练测量值不会进入真实场次。")
    elif mode == "preview":
        require(opts.profile and not opts.watch, "预览仅允许单个指定 TXT")
        opts.run = "preview-" + uuid.uuid4().hex[:10]
    require(
        opts.run and re.fullmatch("[a-zA-Z0-9_-]{1,48}", opts.run), "需要合法场次名"
    )
    rounds = opts.rounds if opts.rounds is not None else (2 if demo else 1)
    require(
        1 <= rounds <= 100 and opts.wait > 0, "每次限 1 至 100 轮，等待时间必须为正"
    )
    if mode == "preview":
        require(rounds == 1, "预览限单轮")
    root = ROOT / ("replays" if demo else "runs") / ("run-" + opts.run)
    if ui:
        ui.emit("directory", root)
    stamp("场次目录 " + str(root))
    run = Run(root, demo)
    try:
        if run.meta("seed") is None:
            run.seed(seed_data(opts))
        elif opts.seed:
            require(
                run.meta("seed") == opts.seed.read_bytes(), "已存在同名场次，训练表不符"
            )
        if run.current() and run.current()["phase"] == "recorded":
            run.export()
        if not demo and mode == "apply":
            print("基准 SHA256", REFERENCE)
            print(
                "本次至多 %d 轮。每轮核对右侧后将实际 Apply。关闭会话不能撤销已发命令。"
                % rounds
            )
            ask = ui.ask if ui else input
            require(
                ask(
                    (
                        f"本次最多 {rounds} 轮，每轮核验后会实际改变镜面。\n基准 SHA256\n{REFERENCE}\n\n"
                        if ui
                        else ""
                    )
                    + "已核准本场基准、通道、限值、设备状态和联锁后输入 APPLY："
                ).strip()
                == "APPLY",
                "没有启用 Apply",
            )
        async with transport(opts) as files:
            for i in range(rounds):
                if (root / "STOP").exists():
                    if ui:
                        ui.emit("paused", "检测到 STOP，已停止下一轮")
                    stamp("检测到 STOP，未启动下一轮")
                    break
                row = run.current()
                if ui:
                    ui.emit("progress", "preparing")
                if not row or row["phase"] == "recorded":
                    data = (
                        opts.profile.read_bytes() if opts.profile and i == 0 else None
                    )
                    row = run.prepare(data, opts.precise)
                elif opts.profile and i == 0:
                    require(
                        row["target"] == opts.profile.read_bytes(),
                        "上轮未完成，文件不符",
                    )
                stamp("第 %d 轮  %s  %s" % (row["n"], row["job"], row["phase"]))
                export = root / (row["job"] + ".txt")
                if not export.exists():
                    with export.open("xb") as out:
                        out.write(row["target"])
                require(
                    export.read_bytes() == row["target"], "本轮 TXT 已变化，停止操作"
                )
                if ui:
                    ui.emit(
                        "profile", (row["n"], export, row["target"], i + 1 == rounds)
                    )
                print(
                    "推荐 TXT", export.name, "前 10 维", decode(row["target"])[1][:10]
                )
                if row["phase"] == "prepared":
                    start = time.monotonic()
                    await run.execute(
                        files,
                        row["job"],
                        mode,
                        lambda s: ui.emit("progress", s)
                        if ui
                        else stamp(("【模拟】" if demo else "") + STATES[s]),
                    )
                    stamp("交接及执行耗时 %.3f 秒" % (time.monotonic() - start))
                    if mode == "preview":
                        break
                    row = run.current()
                require(
                    row["phase"] in ("verified", "already_current"),
                    "上一任务待复核，禁止自动重发",
                )
                shots = await measurements(opts, run, row)
                if shots is None:
                    stamp("已暂停。再次使用本场次可继续录入，不会重复 Apply")
                    break
                run.record(row["job"], shots)
                if ui:
                    ui.emit("recorded", (row["n"], shots))
                stamp(
                    "有效测量 %d 发已入库，训练表共 %d 行"
                    % (len(shots), len(run.rows()))
                )
    finally:
        run.db.close()


def entry():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=["menu", "demo", "probe", "preview", "apply", "view"],
        nargs="?",
        default="demo",
    )
    parser.add_argument("--run")
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--precise", action="store_true")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--manual",
        action="store_true",
        help="demo only: enter measurements instead of simulating them",
    )
    parser.add_argument("--wait", type=int, default=600)
    opts = parser.parse_args()
    if opts.mode == "menu":
        opts = parser.parse_args(ask_mode())
    if opts.mode == "view":
        from mirror_view import main as view

        asyncio.run(view())
    else:
        asyncio.run(main(opts))


if __name__ == "__main__":
    try:
        entry()
    except (Exception, KeyboardInterrupt) as ex:
        print("已停止。", type(ex).__name__, str(ex))
        print("中途退出或状态不明时先核对 SID4 与本轮记录，不要重复提交。")
        raise SystemExit(1)
