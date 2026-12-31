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
        and all(re.fullmatch(r"[0-9a-f]{32}", s) for s in [args.job, args.station]),
        "场次、任务或会话编号不正确",
    )
    folder = WORK / "web_sessions" / args.tag
    out = folder / ("preview-" + args.job + "-" + args.station + ".md")
    deadline = time.monotonic() + min(7200, max(0, args.watch_seconds))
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
