"""Grouped out-of-fold comparison for the dashboard. No device imports."""

from pathlib import Path
from datetime import datetime
import json
import numpy as np
from sklearn.model_selection import GroupKFold
from sid4_loop import BASE, COLS, training, sha
from sid4_profile import encode, decode
import config
import model
import utils

HERE = Path(__file__).resolve().parent


def arrays(rows):
    x = np.array([[int(row[c]) for c in COLS[:10]] for row in rows])
    y, sd, count = [
        np.array([float(row[k]) for row in rows])
        for k in ("energy", "shot_std", "repeat_count")
    ]
    return x, y, sd, count


def fit(rows, normalized, precise=False):
    x, y, sd, count = arrays(rows)
    mode = dict(
        config.PRECISE_MODE_PARAMS if precise else config.FAST_MODE_PARAMS,
        normalized_noise=normalized,
    )
    models, _ = model.train_surrogate(
        x, y, sd, mode, utils.compute_sample_weights(sd, count)
    )
    return x, y, mode, models


def recommend(rows, normalized, precise):
    x, y, mode, models = fit(rows, normalized, precise)
    reference = np.array(decode(BASE)[1])
    values, mean, spread, n, radius, top = model.propose_next(
        models, reference, x, y, mode
    )
    if not np.isfinite([mean, spread]).all():
        raise ValueError("模型输出无效，请检查输入")
    return encode(values, datetime.now(), BASE), dict(
        mean=mean,
        sigma=spread,
        candidates=n,
        radius=radius,
        top=top,
        best=float(max(y)),
        rows=len(rows),
        unique=len(np.unique(x, axis=0)),
        variant="校准版" if normalized else "原版",
        precise=precise,
    )


def benchmark(data):
    raw = training(data)
    # Only in this benchmark. Never discard legitimate replicated shots in runs.
    rows = list({tuple(r.items()): r for r in raw}.values())
    x, y, _, _ = arrays(rows)
    unique, groups = np.unique(x, axis=0, return_inverse=True)
    scores = {}
    for name in ("mean", "original", "normalized"):
        pred = np.empty(len(rows))
        for train, test in GroupKFold(4).split(x, y, groups):
            assert not set(groups[train]).intersection(groups[test])
            if name == "mean":
                pred[test] = y[train].mean()
            else:
                _, _, _, models = fit([rows[i] for i in train], name == "normalized")
                pred[test] = model.predict_with_uncertainty(models, x[test])[0]
        scores[name] = {
            "mae": float(np.mean(abs(y - pred))),
            "rmse": float(np.sqrt(np.mean((y - pred) ** 2))),
        }
        print(name, scores[name], flush=True)
    return dict(
        sha256=sha(data),
        source_rows=len(raw),
        rows=len(rows),
        groups=len(unique),
        folds=4,
        scores=scores,
    )


if __name__ == "__main__":
    result = benchmark((HERE / "lhs_data.csv").read_bytes())
    (HERE / "bo_comparison.json").write_text(
        json.dumps(result, indent=2, allow_nan=False), encoding="utf-8"
    )
