"""Regression tests for the Windows copy. No network access or device control."""
import csv
from collections import Counter
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
BO = ROOT / "BO"
ARCHIVE = ROOT.parent / "DM_SID4_Complete_Project"
BASE = (BO / "00102.txt").read_bytes()
sys.path.insert(0, str(BO))
from sid4_profile import decode, encode, validate


def samples():
    for path in sorted((ARCHIVE / "01_Original_BO/code/config").glob("*.txt")):
        raw = path.read_bytes()
        kind, values, stamp = decode(raw)
        assert kind == "Set-up" and encode(values, stamp, BASE) == raw, path.name
        yield raw, values, stamp


def index_test():
    assert sha256(BASE).hexdigest() == "8bad7d44f5447b98ab72d465e789ea9c077b75df70bc48a7276479550a9112c6"
    counts = Counter()
    with (ARCHIVE / "07_Mirror_TXT_Files/TXT_INDEX.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw = (ARCHIVE / row["相对路径"]).read_bytes()
            assert sha256(raw).hexdigest() == row["SHA256"]
            try:
                kind, _, _ = decode(raw)
            except ValueError:
                kind = "非两种样本格式或超限"
            result = "无"
            if kind == "Set-up":
                try:
                    validate(raw, BASE)
                    result = "通过"
                except ValueError:
                    result = "不通过"
            assert (kind, result) == (row["C解析含绝对值检查"], row["相对本次基准检查"]), row["相对路径"]
            counts[kind, result] += 1
    assert sum(counts.values()) == 535
    print("Index matches archived C classifications:", dict(counts))
    _, ref, _ = decode(BASE)
    for hour in (0, 11, 12, 23):
        stamp = datetime(2024, 2, 29, hour, 3, 4)
        assert decode(encode(ref, stamp, BASE))[2] == stamp
    for bad in (ref[:-1], ref + (0,), (ref[0]+251,)+ref[1:], ref[:-1]+(ref[-1]+1,),
                (True,)+ref[1:], (float(ref[0]),)+ref[1:]):
        try:
            encode(bad, stamp, BASE)
        except ValueError:
            continue
        raise AssertionError("Invalid candidate accepted")


def bo_test():
    import file_io, config, model, utils
    import pandas as pd
    import numpy as np
    assert not config.COPY_TXT_TO_WINDOWS_SHARE and not file_io.COPY_TXT_TO_WINDOWS_SHARE
    history = list(samples())
    assert len(history) == 33
    with TemporaryDirectory() as tmp, patch.object(file_io, "BASELINE_FILE", BO / "00102.txt"), \
            patch.object(file_io, "LOCAL_CONFIG_DIR", tmp), patch.object(file_io, "append_operation_log"):
        for i, (raw, values, stamp) in enumerate(history):
            with patch.object(file_io, "datetime") as clock:
                clock.now.return_value = stamp
                path, share = file_io.save_dm_txt(np.array(values), i)
                assert share is None and Path(path).read_bytes() == raw
        print("BO: 33/33 disk exports identical to original bytes")
    src = BO / "lhs_data.csv"
    assert src.read_bytes() == (ARCHIVE / "01_Original_BO/code/lhs_data.csv").read_bytes()
    df = pd.read_csv(src)
    assert len(df) == 34 and df.iloc[15].equals(df.iloc[32])
    unique = df.drop_duplicates()
    columns = [f"a{i}" for i in range(52)]
    assert len(unique) == 33 and len(unique[columns].drop_duplicates()) == 32
    assert int(unique.repeat_count.sum()) == 164
    print("BO: 34 rows unchanged. Deduplication in memory only: 33 groups, 32 profiles, 164 shots")
    X, y, sd = df[columns[:10]].to_numpy(), df.energy.to_numpy(), df.shot_std.to_numpy()
    weights = utils.compute_sample_weights(sd, df.repeat_count.to_numpy())
    base = model.load_baseline_vector(BO / "00102.txt")
    for name, params in (("fast", config.FAST_MODE_PARAMS), ("precise", config.PRECISE_MODE_PARAMS)):
        models, _ = model.train_surrogate(X, y, sd, params, weights)
        v, mean, std, count, _, _ = model.propose_next(models, base, X, y, params)
        assert np.isfinite([mean, std]).all() and count > 0
        assert validate(encode(v, datetime.now(), BASE), BASE) == tuple(v)
        print(f"BO {name}: training, search and in-memory TXT validation passed")


def platform_test(app):
    sys.path.insert(0, str(ROOT / app))
    import integrated
    history = list(samples())
    assert len(history) == 33
    for raw, values, stamp in history:
        with patch.object(integrated, "datetime") as clock:
            clock.now.return_value = stamp
            result = integrated.process({"groups": []}, {"op": "txt", "vector": list(values)})
            assert result["text"].encode("ascii") == raw
    print(f"{app}: 33/33 TXT responses identical to original bytes")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions must be enabled")
    if len(sys.argv) > 1 and sys.argv[1] in ("DM-Lab", "AgentLab"):
        platform_test(sys.argv[1])
    else:
        index_test()
        bo_test()
        for app in ("DM-Lab", "AgentLab"):
            with TemporaryDirectory() as tmp:
                env = dict(os.environ, CODEX_HOME=tmp, DM_LOG_DIR=tmp, DM_DATABASE=str(Path(tmp)/"test.sqlite3"),
                           NO_PROXY="127.0.0.1,localhost")
                subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), app],
                               cwd=ROOT / app, env=env, check=True)
                subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                               cwd=ROOT / app, env=env, check=True)
        print("PASS - offline checks only")
