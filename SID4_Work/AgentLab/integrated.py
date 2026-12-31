"""DM workbench. All candidate calculations are local previews."""

import base64, csv, io, os, subprocess, sys, zipfile
from pathlib import Path
from datetime import datetime
from statistics import mean, stdev
import numpy as np
from scipy.stats import qmc
from dm_core import model, config
from lab import check, integer, number, profile, groups

ROOT = Path(__file__).resolve().parent
FIELDS = [f"a{i}" for i in range(52)]
HEAD = FIELDS + [
    "energy",
    "shot_mean",
    "shot_std",
    "repeat_count",
    "shot_var",
    "repeat_values",
]
DEFAULT = profile((ROOT / "samples/00102.txt").read_text().splitlines()[0].split())


def baseline(r):
    b = next(
        (g["vector"] for g in r["groups"] if g["role"] == "参考" and g.get("vector")),
        DEFAULT,
    )
    check(max(map(abs, b)) <= 17000, "参考参数超出范围，请核对。")
    return b


def valid(z, b):
    return (
        z[10:] == b[10:]
        and max(map(abs, z)) <= 17000
        and all(abs(x - y) <= 250 for x, y in zip(z[:10], b[:10]))
    )


def validated(v, b):
    z = profile(v)
    check(
        valid(z, b),
        "面形越界。检查前 10 维相对基准 ±250、绝对值 ≤17000，以及后 42 维冻结要求。",
    )
    return z


def read_sheet(encoded, row):
    import openpyxl

    try:
        data = io.BytesIO(base64.b64decode(encoded, validate=True))
        with zipfile.ZipFile(data) as book:
            check(sum(f.file_size for f in book.infolist()) < 24_000_000, "文件过大")
        wb = openpyxl.load_workbook(data, read_only=True, data_only=True)
        try:
            values = next(
                wb.active.iter_rows(
                    min_row=row, max_row=row, max_col=52, values_only=True
                )
            )
            return profile(
                [int(x) if type(x) == float and x.is_integer() else x for x in values]
            )
        finally:
            wb.close()
    except Exception:
        raise ValueError(
            "请检查 XLSX 文件及行号，当前工作表前 52 列须为整数。"
        ) from None


def xlsx(rows):
    from openpyxl import Workbook

    w = Workbook()
    sheet = w.active
    sheet.append(HEAD)
    for z in rows:
        sheet.append(z)
    output = io.BytesIO()
    w.save(output)
    return {"file": base64.b64encode(output.getvalue()).decode()}


def train(r, b, op, precise):
    eligible = [
        g
        for g in groups(r)
        if g["n"]
        and (r["archive"] or g["closed"])
        and g.get("vector")
        and g["role"] != "验证"
    ]
    check(eligible, "请先完成至少一组关联 52 维面形的测量。")
    check(
        all(valid(g["vector"], b) for g in eligible),
        "本场包含不符合当前基准约束的面形，已暂停推荐。",
    )
    x = np.array([g["vector"][:10] for g in eligible])
    y = np.array([g["avg"] for g in eligible])
    sd = np.array([g["sd"] or 0 for g in eligible], dtype=float)
    n = np.array([g["n"] for g in eligible])
    weights = n / np.square(np.maximum(sd, max(np.median(sd), 1) * 0.25))
    weights = np.clip(weights, *np.percentile(weights, [5, 95]))
    weights /= weights.mean()
    distinct = len(np.unique(x, axis=0))
    detail = f"本场 {len(x)} 组可训练记录，{distinct} 种面形。"
    check(
        distinct >= 2 and np.ptp(y) > 0,
        detail + "至少需要两种面形与不同的结果，建议先用 LHS 探索。",
    )
    a = np.array(b)
    params = config.PRECISE_MODE_PARAMS if precise else config.FAST_MODE_PARAMS
    if op == "gp":
        scale = y.std()
        target = (y - y.mean()) / scale
        models, _ = model.train_surrogate(x, target, sd / scale, params, weights)
        z, pred, std, count, radius, _ = model.propose_next(
            models, a, x, target, params
        )
        detail += f"双 GPR · 搜索 {count} 点，半径 {radius}。预测均值 {pred*scale+y.mean():,.0f} 个/发，模型标准差 {std*scale:,.0f}。"
    else:
        from sklearn.ensemble import RandomForestRegressor

        rf = RandomForestRegressor(n_estimators=180, random_state=0, min_samples_leaf=2)
        if op == "diagnose":
            from sklearn.model_selection import GroupShuffleSplit

            check(distinct >= 10, "留出评估至少需 10 种面形。")
            ids = np.unique(x, axis=0, return_inverse=True)[1].reshape(-1)
            tr, te = next(
                GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=0).split(
                    x, y, ids
                )
            )
            rf.fit(x[tr], y[tr])
            rmse = np.mean((rf.predict(x[te]) - y[te]) ** 2) ** 0.5
            naive = np.mean((y[tr].mean() - y[te]) ** 2) ** 0.5
            return dict(
                text=detail
                + f"按面形分组留出 {len(te)} 组。随机森林 RMSE {rmse:,.0f}，训练均值基线 RMSE {naive:,.0f} 个/发。单次划分不能证明收敛。"
            )
        rf.fit(x, y, sample_weight=weights)
        pool, _ = model.build_candidate_pool(x, y, a, params, np.full(10, 0.1), 250)
        preds = rf.predict(pool)
        z = a.copy()
        z[:10] = pool[np.argmax(preds)]
        detail += f"随机森林 · 受限候选池预测最高均值 {preds.max():,.0f} 个/发。"
    return dict(
        items=[validated(z.tolist(), b)], text=detail + " 仅供预选，需独立复测。"
    )


def process(r, d):
    op = d["op"]
    if op == "status":
        return {
            "text": " ｜ ".join(
                name + (" 已挂载" if os.path.ismount("/Volumes/" + name) else " 未挂载")
                for name in ("BO0612", "BO0612MATLAB")
            )
            + "。未写入共享盘。"
        }
    if op == "stats":
        vals = [number(v) for v in d["values"]]
        check(2 <= len(vals) <= 500, "请输入 2 至 500 个数。")

        def describe(v):
            return f"{len(v)} 发均值 {mean(v):,.2f}，样本标准差 {stdev(v):,.2f}，样本方差 {stdev(v)**2:,.2f}"

        return {
            "text": describe(vals)
            + (
                f"。仅供对照，最高 {describe(sorted(vals)[-5:])}。筛选高值会高估效果。"
                if len(vals) > 5
                else ""
            )
        }
    if op == "demo":
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "dm_core/zernike_demo.py")],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return {"text": "51 促动器随机矩阵演示，禁止用作设备参数。\n" + result.stdout}
    if op == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(HEAD)
        rows = [g for g in groups(r) if g["n"] and (r["archive"] or g["closed"])]
        check(
            rows and all(g.get("vector") for g in rows), "完成的有效组须全部关联面形。"
        )
        for g in rows:
            sd = g["sd"]
            writer.writerow(
                g["vector"]
                + [
                    g["avg"],
                    g["avg"],
                    sd,
                    g["n"],
                    sd**2 if sd is not None else None,
                    ",".join(map(str, g["raw"])),
                ]
            )
        return dict(text=out.getvalue())
    b = baseline(r)
    if op in ("gp", "rf", "diagnose"):
        return dict(base=b, **train(r, b, op, d.get("precise") is True))
    if op == "check":
        z = profile(d["vector"]) if d.get("vector") else b
        return dict(
            base=b,
            items=[z],
            text="符合当前基准约束。" if valid(z, b) else "超出当前约束，仅供查看。",
        )
    if op == "xls":
        z = read_sheet(d["file"], integer(d["row"], 10000))
        return process(r, dict(op="check", vector=z))
    if op == "lhs":
        n = integer(d["count"], 300)
        seed = integer(d["seed"], 999999)
        lo, hi = model.build_constrained_bounds(np.array(b))
        x = qmc.LatinHypercube(10, seed=seed).random(n)
        rows = [
            validated(list(map(int, row)) + b[10:], b)
            for row in np.floor(lo[:10] + x * (hi[:10] - lo[:10] + 1))
        ]
        return dict(
            base=b,
            items=rows,
            text=f"LHS 生成 {n} 个候选，随机种子 {seed}。取整后请复核。",
        )
    if op == "xlsx":
        check(0 < len(d["items"]) <= 300, "请选择 1 至 300 行。")
        return xlsx([validated(v, b) for v in d["items"]])
    if op == "txt":
        z = validated(d["vector"], b)
        stamp = datetime.now()
        return dict(
            text="\t".join(map(str, z))
            + "\nSet-up\t"
            + stamp.strftime("%m/%d/%Y %I:%M:%S")
            + (" PM\n" if stamp.hour >= 12 else " AM\n")
        )
    raise ValueError("未知功能。")
