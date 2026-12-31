"""Compare a transferred field plan with a specific local cache of SID4 exports.
Read-only apart from the markdown report alongside the plan. Never starts a job.
"""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import time

from preview_receipts import ROOT, TARGET
from sid4_loop import BASE, REFERENCE, observed, require, sha
from sid4_profile import validate

WORK = Path(__file__).resolve().parents[1]
STEPS = (
    "before-left",
    "before-right",
    "repeat-left",
    "repeat-right",
    "candidate-left",
    "candidate-right",
    "after-left",
    "after-right",
)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def field_input(folder, job):
    require(load(folder / "settings.json")["mode"] == "field", "需要实验场次")
    require(sha(BASE) == REFERENCE, "基准校验失败")
    db = sqlite3.connect((folder / "rounds.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        state = db.execute("SELECT v FROM meta WHERE k='simulation'").fetchone()
        row = db.execute(
            "SELECT target,digest FROM jobs WHERE job=?", (job,)
        ).fetchone()
    finally:
        db.close()
    require(state == (0,) and row, "任务不存在或来源为演练")
    raw = (folder / (job + ".txt")).read_bytes()
    receipt = load(folder / (job + ".transfer"))
    require(
        row[0] == raw
        and sha(raw) == row[1] == receipt["sha256"]
        and receipt["name"] == "PLAN_" + job + ".txt",
        "任务、目标和传输回执不符",
    )
    values = validate(raw, BASE)
    require(values == validate(TARGET, BASE), "固定预览计划与此任务的数值不同")
    return receipt, values


def current_difference(current, target):
    frozen = sum(a != b for a, b in zip(current[10:], target[10:]))
    delta = max(abs(a - b) for a, b in zip(current, target))
    lines = [
        f"左侧非零通道 {sum(v != 0 for v in current)}/52。固定通道不符 {frozen}/42。最大绝对差值 {delta} mV。"
    ]
    if frozen or delta > 250:
        lines.append("**当前值不满足受控执行约束，禁止 Apply。**")
    return lines


def inspect(folder, job, station):
    receipt, target = field_input(folder, job)
    report = load(ROOT / "station.json")
    name = "station-" + station
    require(
        report.get("log") == name + ".log", "工作站会话已改变，旧任务不自动关联新回执"
    )
    log = (ROOT / (name + ".log")).read_bytes()
    require(sha(log) == report["digest"], "日志与回执正在同步或摘要不同")
    lines = log.decode("utf-8-sig").splitlines()
    require(lines and lines[0].endswith(" START"), "缺少工作站启动记录")
    details = [
        "# 现场面形核验",
        "此报告只验证文件传输和右侧预览。不会触发 Apply，也不会解锁测量录入。",
        f"任务 `{job}`　工作站 `{station}`",
        f"Win7 文件 `{receipt['name']}`　回读时间 `{receipt['at']}`",
        f"目标 SHA-256 `{receipt['sha256']}`",
        "传输回执与本轮文件一致。固定预览文件与本轮 TXT 的 52 路目标相同，文件名与时间戳可以不同。",
        f"最新工作站日志　`{lines[-1][:200]}`",
    ]
    pin = " PLAN_ONLY " + receipt["name"] + " " + receipt["sha256"]
    if any(" PLAN_ONLY " in line for line in lines):
        require(
            sum(line.endswith(pin) for line in lines) == 1,
            "程序所绑定的计划与本轮传输不一致",
        )
        details[5] = (
            "本轮真实 TXT 的文件名和摘要已与工作站绑定。核验以原厂数值导出为准。"
        )
    if report.get("status") == "STOPPED" and not any(
        " Right Load " in line for line in lines
    ):
        details.append("工作站在首次 Load 之前停止。未取得试载证据。")
        partial = {}
        for key in STEPS[:4]:
            cached = ROOT / (name + "-" + key + ".txt")
            if cached.exists() and any(
                x.endswith(" " + key + " 52 values") for x in lines
            ):
                partial[key] = observed(cached.read_bytes(), key.split("-")[1])
        if "before-left" in partial and partial["before-left"] == partial.get(
            "repeat-left"
        ):
            details.append("已独立读取并比较两份左侧 Save。")
            details.extend(current_difference(partial["before-left"], target))
        if "before-right" in partial:
            changed = sum(a != b for a, b in zip(partial["before-right"], target))
            details.append(f"右侧原计划与本轮目标有 {changed} 路不同。")
        return details, True
    if report["status"] in {"STOPPED", "UNVERIFIED"} or any(
        " STOP " in x or x.endswith(" CANCELLED") for x in lines
    ):
        return details + ["**工作站已停止或回执无效，请核对现场。未确认恢复。**"], True
    if not any(x.endswith(" SAVE_VERIFIED") for x in lines):
        return details + ["等待左右两侧独立导出。尚未验证 Load。"], False
    complete = any(x.endswith(" CANDIDATE_AND_RESTORE_OK") for x in lines)
    expected = "NEW_PLAN_AND_RESTORE" if complete else "SAVE_VERIFIED"
    require(report["status"] == expected, "工作站日志与导出状态不符")
    values = {}
    for key in STEPS[: 8 if complete else 4]:
        raw = (ROOT / (name + "-" + key + ".txt")).read_bytes()
        require(sha(raw) == report["exports"][key], "导出文件摘要不符 " + key)
        values[key] = observed(raw, key.split("-")[1])
    for side in ("left", "right"):
        require(values["before-" + side] == values["repeat-" + side], "两次保存不一致")
    details.append("左右各两次 Save 已独立核对，同侧 52 路一致。")
    details.extend(current_difference(values["before-left"], target))
    if not complete:
        return details + ["未收到完整 Load 和恢复证据。"], False
    require(values["before-right"] != target, "原计划已相同，无法证明加载变化")
    require(values["candidate-right"] == target, "右侧导出与任务目标不同")
    require(values["after-right"] == values["before-right"], "原计划未恢复")
    require(
        values["before-left"] == values["candidate-left"] == values["after-left"],
        "左侧软件值发生变化",
    )
    return details + [
        "**右侧预览核验通过**。8 份独立导出的 52 路数据核对完成。右侧曾变为本轮目标并恢复原计划，左侧三阶段软件值相同。此结论不证明镜体实际响应。"
    ], True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("job")
    parser.add_argument("station")
    parser.add_argument("--watch-seconds", type=int, default=0)
    args = parser.parse_args()
    require(not (WORK / "DEMO_ONLY").exists(), "本功能只读取现场资料")
    require(
        re.fullmatch(r"field-[0-9a-f]{12}", args.tag)
        and re.fullmatch(r"[0-9a-f]{32}", args.job)
        and (args.station == "next" or re.fullmatch(r"[0-9a-f]{32}", args.station)),
        "场次、任务或会话编号不正确",
    )
    folder = WORK / "web_sessions" / args.tag
    deadline = time.monotonic() + min(7200, max(0, args.watch_seconds))
    if args.station == "next":
        receipt, _ = field_input(folder, args.job)
        pin = " PLAN_ONLY " + receipt["name"] + " " + receipt["sha256"]
        print("Waiting for matching field plan receipt", flush=True)
        while True:
            try:
                meta = load(ROOT / "station.json")
                match = re.fullmatch(r"station-([a-f0-9]{32})[.]log", meta["log"])
                if match:
                    raw = (ROOT / meta["log"]).read_bytes()
                    if sha(raw) == meta["digest"] and any(
                        x.endswith(pin) for x in raw.decode("utf-8-sig").splitlines()
                    ):
                        args.station = match[1]
                        break
            except (OSError, ValueError, KeyError):
                pass
            if time.monotonic() >= deadline:
                raise SystemExit("No matching plan receipt")
            time.sleep(2)
    out = folder / ("preview-" + args.job + "-" + args.station + ".md")
    last = None
    while True:
        try:
            details, done = inspect(folder, args.job, args.station)
        except (OSError, ValueError, KeyError, sqlite3.Error) as err:
            msg = str(err) if type(err) is ValueError else type(err).__name__
            details, done = (
                ["# 现场面形核验", "证据不足，未确认加载或恢复。", msg],
                False,
            )
        if details != last:
            text = "\n\n".join(
                details + ["核对时间　" + datetime.now().isoformat(timespec="seconds")]
            )
            tmp = out.with_suffix(".tmp")
            tmp.write_text(text + "\n", encoding="utf8")
            tmp.replace(out)
            print(details[-1], flush=True)
            last = details
        if done or time.monotonic() >= deadline:
            break
        time.sleep(3)


if __name__ == "__main__":
    main()
