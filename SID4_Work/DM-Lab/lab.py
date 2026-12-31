"""Pure data and decision functions. No equipment interfaces."""

import csv
import io
import math
import re
from datetime import datetime
from statistics import mean, stdev, median
from zoneinfo import ZoneInfo


def now():
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clean(s, limit=80, required=True):
    check(
        isinstance(s, str) and len(s.strip()) <= limit and (s.strip() or not required),
        f"请检查文本，长度上限 {limit} 字。",
    )
    return s.strip()


def number(v):
    check(
        not isinstance(v, bool) and isinstance(v, (int, float, str)), "请输入质子总数。"
    )
    try:
        x = float(v)
    except (ValueError, OverflowError):
        raise ValueError("请输入有效数字。")
    check(math.isfinite(x) and 0 <= x <= 1e30, "质子数须为有限非负数，单位为个。")
    return x


def integer(v, top=10000):
    x = number(v)
    check(x.is_integer() and 1 <= x <= top, f"请输入 1 至 {top} 的整数。")
    return int(x)


def profile(v):
    try:
        check(
            isinstance(v, list) and all(type(a) in (int, str) for a in v),
            "面形参数须为整数。",
        )
        z = [int(a) for a in v]
    except (ValueError, TypeError):
        raise ValueError("面形需要 52 个整数。")
    check(len(z) == 52 and all(abs(a) < 2**53 for a in z), "面形需要 52 个有效整数。")
    return z


def pct(x):
    return "—" if x is None else f"{x:.1%}"


def fmt(x):
    return "—" if x is None else f"{x/10000:,.1f} 万" if x >= 10000 else f"{x:,.2f}"


def stats(vals):
    return (
        len(vals),
        mean(vals) if vals else None,
        stdev(vals) if len(vals) > 1 else None,
    )


def new_run(name, operator, budget, ref, candidate):
    a, b = clean(ref), clean(candidate)
    check(a != b, "参考与候选须使用不同标识。")
    return dict(
        name=clean(name),
        operator=clean(operator),
        budget=integer(budget),
        ref=a,
        candidate=b,
        created=now(),
        archive=False,
        groups=[],
        excluded=[],
        events=[],
        conclusion="",
        locked=None,
    )


def load_csv(content, name, baseline=None):
    r = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    fields = [f"a{i}" for i in range(52)]
    check(
        set(fields + ["energy"]) <= set(r.fieldnames or []),
        "请选择旧程序的 lhs_data.csv，需包含 a0–a51 和 energy。",
    )
    run = dict(
        name=clean(name),
        operator="历史快照",
        created=now(),
        archive=True,
        groups=[],
        excluded=[],
        ref=None,
        candidate=None,
        events=[],
        conclusion="",
        locked=None,
    )
    seen = {}
    for i, row in enumerate(r, 1):
        check(i <= 5000, "单个快照最多 5000 组。")
        try:
            check(None not in row, "列数与表头不匹配。")
            z = profile([row[f] for f in fields])
            n = integer(row.get("repeat_count", "1") or "1")
            y = number(row["energy"])
            raw = [
                number(t)
                for t in (row.get("repeat_values") or "").split(",")
                if t.strip()
            ]
            sd = number(row["shot_std"]) if row.get("shot_std") and n > 1 else None
            if raw:
                check(
                    len(raw) == n
                    and math.isclose(mean(raw), y, rel_tol=1e-6, abs_tol=1e-6),
                    "逐发值与发数或均值不一致。",
                )
                if n > 1:
                    if sd is not None:
                        check(
                            math.isclose(sd, stdev(raw), rel_tol=1e-5, abs_tol=1e-6),
                            "标准差不一致。",
                        )
                    sd = stdev(raw)
            elif n == 1:
                raw = [y]
        except (TypeError, ValueError, OverflowError) as ex:
            raise ValueError(f"数据第 {i} 行有误。{ex}") from ex
        key = tuple(row.items())
        if key in seen and len(raw) > 1:
            run["excluded"].append(dict(id=i, same=seen[key]))
            continue
        seen[key] = i
        ref = z == baseline
        if ref:
            run["ref"] = f"#{i:02}"
        run["groups"].append(
            dict(
                id=i,
                label=f"#{i:02}",
                vector=z,
                role="参考" if ref else "历史",
                n=n,
                avg=y,
                sd=sd,
                raw=raw,
            )
        )
    check(run["groups"], "CSV 没有数据。")
    run["budget"] = sum(g["n"] for g in run["groups"])
    return run


def groups(run):
    out = []
    for g in run["groups"]:
        if run["archive"]:
            rec = g.copy()
        else:
            raw = [
                s.get("corrected", s["value"]) for s in g["shots"] if not s.get("void")
            ]
            n, y, sd = stats(raw)
            rec = dict(g, raw=raw, n=n, avg=y, sd=sd)
        rec["cv"] = (
            rec["sd"] / rec["avg"] if rec["avg"] and rec["sd"] is not None else None
        )
        out.append(rec)
    return out


def summarize(run):
    gs = groups(run)
    valid = [g for g in gs if g["n"]]
    n = sum(g["n"] for g in valid)
    used = n if run["archive"] else sum(len(g["shots"]) for g in gs)

    def pooled(items):
        count = sum(g["n"] for g in items)
        return sum(g["avg"] * g["n"] for g in items) / count if count else None

    cvs = [g["cv"] for g in valid if g["cv"] is not None]
    surfaces = {tuple(g["vector"]) if g.get("vector") else g["label"] for g in valid}
    top = max(valid, key=lambda g: g["avg"], default=None)
    lock = run["locked"]
    test = {}
    if lock:
        for label in [run["ref"], lock]:
            sub = [g for g in valid if g["role"] == "验证" and g["label"] == label]
            test[label] = {"n": sum(g["n"] for g in sub), "avg": pooled(sub)}
    gain = None
    if test and test[run["ref"]]["avg"] and test[lock]["n"]:
        gain = test[lock]["avg"] / test[run["ref"]]["avg"] - 1
    return dict(
        n=n,
        used=used,
        left=run["budget"] - used,
        raw=sum(len(g["raw"]) for g in valid),
        surfaces=len(surfaces),
        avg=pooled(valid),
        cv=median(cvs) if cvs else None,
        top=top["id"] if top else None,
        best=top["avg"] if top else None,
        test=test,
        gain=gain,
    )


def advise(run):
    s = summarize(run)
    gs = groups(run)

    def plan(title, why, label="", role="", count=0):
        return dict(
            title=title, why=why, label=label, role=role, count=min(count, s["left"])
        )

    if run["archive"]:
        candidates = sorted(
            [
                g
                for g in gs
                if g["n"] >= 3 and g["cv"] is not None and g["role"] != "参考"
            ],
            key=lambda g: g["avg"],
            reverse=True,
        )
        if candidates:
            high = candidates[0]
            stable = min(candidates[:5], key=lambda g: g["cv"])
            return plan(
                f"优先复测 {stable['label']}",
                f"均值排名前 {min(5,len(candidates))} 组中，它的变异系数最低（{pct(stable['cv'])}），均值为 {fmt(stable['avg'])}。建议在新场次与当天参考交替测量，核实能否复现。",
                stable["label"],
            )
        return plan(
            "建立当天参考",
            "当前快照缺少充分的重复测量。新场次先测固定参考，再比较候选。",
        )
    if gs and not gs[-1]["closed"]:
        g = gs[-1]
        return plan(
            "完成当前测量",
            f"已记录 {len(g['shots'])} / {g['target']} 发。请确认实际面形为 {g['label']}，原始计数单位为个。",
        )
    if s["left"] == 0:
        return plan(
            "预算已用完",
            "核对作废记录并查看报告。比较验证组原始均值，保留样本量和波动。",
        )
    a, b = run["ref"], run["locked"] or run["candidate"]
    if run["events"] and run["events"][-1]["action"] == "skip":
        return plan(
            "等待手动安排",
            "已记录跳过理由。请自行选择面形和发数，确认后才会新建测量组。",
            a,
            "验证" if run["locked"] else "参考",
            1,
        )
    if run["locked"]:
        totals = {k: v["n"] for k, v in s["test"].items()}
        label = min([a, b], key=totals.get)
        batch = min(3, max(1, (s["left"] + abs(totals[a] - totals[b])) // 2))
        return plan(
            "独立验证 · " + label,
            "已锁定候选，按有效发数优先补齐较少的一侧。比较时仅使用锁定后的新数据。",
            label,
            "验证",
            batch,
        )
    refs = [g for g in gs if g["role"] == "参考" and g["n"]]
    if not refs or (gs and gs[-1]["role"] != "参考"):
        return plan(
            "测量固定参考",
            (
                "先建立当日对照，避免直接沿用旧实验的均值。"
                if not refs
                else "回测同一参考，检查这一段时间的变化。单次下降不能证明系统漂移。"
            ),
            a,
            "参考",
            3,
        )
    if (
        len(refs) > 1
        and refs[-2]["avg"]
        and abs(refs[-1]["avg"] / refs[-2]["avg"] - 1) > 0.30
        and gs[-2]["role"] != "参考"
    ):
        return plan(
            "再次确认参考",
            "相邻参考组均值变化超过 30%（提示阈值）。先复测并检查工况，暂不判断变化原因。",
            a,
            "参考",
            3,
        )
    reserve = round(run["budget"] * 0.35)
    if s["left"] <= reserve and any(g["role"] == "候选" and g["n"] for g in gs):
        return plan(
            "建议锁定候选做验证",
            "剩余预算已低于约 35%。请先核对候选，再从「锁定验证」进入独立对照。若继续探索，可手动安排下一组。",
            b,
            "候选",
            3,
        )
    return plan(
        "与参考交替测量",
        f'最近参考均值 {fmt(refs[-1]["avg"])}。建议按相近发数测候选，再回到参考。',
        b,
        "候选",
        3,
    )


def change(run, d):
    action = d["action"]
    ts = now()
    gs = run["groups"]
    g = gs[-1] if gs and not run["archive"] and not gs[-1]["closed"] else None
    note = clean(d.get("note", ""), 500, False)
    event = dict(time=ts, action=action, note=note)
    if action == "review":
        target = next((v for v in gs if v["id"] == d["group"]), None)
        check(target and (run["archive"] or target["closed"]), "请先结束本轮测量。")
        target["review"] = clean(d["text"], 5000, False)
        target["stale"] = False
        event.update(group=target["id"], text=target["review"])
    elif action == "conclusion":
        run["conclusion"] = clean(d["text"], 4000, False)
        event["text"] = run["conclusion"]
        run["recheck"] = False
    else:
        check(not run["archive"], "历史场次只读，请先新建实验。")
        s = summarize(run)
        if action in ("plan", "skip", "lock"):
            check(not g, "请先结束当前组。")
            check(s["left"] > 0, "本场预算已用完。")
            event["proposal"] = advise(run)
        if action == "skip":
            check(note, "请记录跳过原因。")
        elif action == "lock":
            label = clean(d["label"])
            check(
                not run["locked"]
                and any(
                    v["label"] == label and v["role"] == "候选" and v["n"]
                    for v in groups(run)
                ),
                "请选择已实测的候选面形。",
            )
            check(s["left"] >= 2, "请至少为验证保留两发。")
            run["locked"] = label
            event["label"] = label
        elif action == "plan":
            label = clean(d["label"])
            role = d["role"]
            count = integer(d["count"], s["left"])
            if run["locked"]:
                check(
                    role == "验证" and label in [run["ref"], run["locked"]],
                    "验证阶段仅能选择参考与锁定候选。",
                )
            else:
                check(
                    (role == "参考" and label == run["ref"])
                    or (role == "候选" and label != run["ref"]),
                    "请保持参考标识固定，候选标识须与参考不同。",
                )
                if role == "候选":
                    run["candidate"] = label
            z = profile(d["vector"]) if d.get("vector") else None
            for prev in gs:
                if prev["label"] == label and prev["vector"]:
                    check(
                        not z or z == prev["vector"],
                        "同名面形已有不同参数，请更换标识。",
                    )
                    z = prev["vector"]
            if z:
                check(
                    all(p["label"] == label or p["vector"] != z for p in gs),
                    "该面形已经关联其他标识。",
                )
            gs.append(
                dict(
                    id=len(gs) + 1,
                    label=label,
                    role=role,
                    target=count,
                    vector=z,
                    shots=[],
                    closed=False,
                    created=ts,
                    note=note,
                )
            )
            event.update(label=label, role=role, count=count)
        elif action == "shot":
            check(
                g
                and g["id"] == d["group"]
                and d.get("confirmed") is True
                and d["label"] == g["label"],
                "请确认已加载当前面形。",
            )
            check(s["left"] > 0, "预算已用完。")
            g["shots"].append(
                dict(value=number(d["value"]), time=ts, note=note, id=s["used"] + 1)
            )
            if len(g["shots"]) >= g["target"]:
                g["closed"] = True
            event.update(group=g["id"], shot=s["used"] + 1)
        elif action == "close":
            check(g and note, "提前结束请填写原因。")
            g["closed"] = True
            event["group"] = g["id"]
        elif action in ("void", "correct"):
            shot = next(
                (x for v in gs for x in v["shots"] if x["id"] == d["shot"]), None
            )
            check(shot and not shot.get("void") and note, "请选有效记录并填写原因。")
            if action == "void":
                shot["void"] = note
                event["label"] = f"发次 {shot['id']}"
            else:
                old = shot.get("corrected", shot["value"])
                adjusted = number(d["value"])
                check(adjusted != old, "更正值与当前值相同。")
                shot["corrected"] = adjusted
                event.update(
                    old=old,
                    value=adjusted,
                    label=f"发次 {shot['id']} · {old} → {adjusted}",
                )
            if run["conclusion"]:
                run["recheck"] = True
            for v in gs:
                if v.get("review") and (
                    shot in v["shots"]
                    or any(
                        shot in prior["shots"]
                        and prior["label"] == run["ref"]
                        and prior["id"] < v["id"]
                        for prior in gs
                    )
                ):
                    v["stale"] = True
            event["shot"] = shot["id"]
        else:
            raise ValueError("未知操作。")
    run["events"].append(event)
