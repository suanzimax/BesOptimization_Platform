"""BO to SID4. A commit is never retried, including after process restart."""

import asyncio
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import statistics
import uuid
from datetime import datetime
from pathlib import Path

from sid4_profile import decode, encode, validate

HERE = Path(__file__).resolve().parent
BASE = (HERE / "00102.txt").read_bytes()
REFERENCE = "8bad7d44f5447b98ab72d465e789ea9c077b75df70bc48a7276479550a9112c6"
COLS = [f"a{i}" for i in range(52)]
FIELDS = COLS + [
    "energy",
    "shot_mean",
    "shot_std",
    "repeat_count",
    "shot_var",
    "repeat_values",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def training(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    require(reader.fieldnames == FIELDS, "训练表须为 BO 格式，含 52 维及全部测量列")
    rows = list(reader)
    for r in rows:
        require(None not in r and None not in r.values(), "训练表列数不符")
        z = tuple(int(r[c]) for c in COLS)
        encode(z, datetime.now(), BASE)
        y, sd = float(r["energy"]), float(r["shot_std"])
        require(
            math.isfinite(y)
            and y >= 0
            and math.isfinite(sd)
            and sd >= 0
            and int(r["repeat_count"]) >= 1,
            "训练数据无效",
        )
    return rows


def recommend(rows, precise=False):
    import numpy as np
    import model
    import config
    import utils

    require(len(rows) >= 2, "至少需要两组本场数据，或指定第一份面形")
    x = np.array([[int(r[c]) for c in COLS[:10]] for r in rows])
    y = np.array([float(r["energy"]) for r in rows])
    sd = np.array([float(r["shot_std"]) for r in rows])
    count = np.array([int(r["repeat_count"]) for r in rows])
    require(len(np.unique(x, axis=0)) > 1 and np.ptp(y) > 0, "面形或实测值缺乏变化")
    mode = config.PRECISE_MODE_PARAMS if precise else config.FAST_MODE_PARAMS
    params, _ = model.train_surrogate(
        x, y, sd, mode, utils.compute_sample_weights(sd, count)
    )
    ref = np.array(decode(BASE)[1])
    v, mean, sigma, *_ = model.propose_next(params, ref, x, y, mode)
    require(np.isfinite([mean, sigma]).all(), "模型返回非有限值")
    return encode(v, datetime.now(), BASE)


def observed(data, side):
    """Read only numerical exports. Do not infer voltages from colors or labels."""
    require(isinstance(data, bytes) and 0 < len(data) <= 4096, "缺失回读")
    # Native saves can have unpadded dates and CRLF. Never modify the input file.
    match = re.fullmatch(
        rb"([^\r\n]+)\r?\n(Applied voltages|Set-up)\t"
        rb"(\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d\d:\d\d [AP]M)(?:\r?\n)?",
        data,
    )
    require(
        match and match[2] == (b"Applied voltages" if side == "left" else b"Set-up"),
        "保存文件的左右区标签或格式不符",
    )
    return decode(match[1] + b"\r\nApplied voltages\t" + match[3])[1]


class Folder:
    """For a pre-authorized shared directory or the isolated replay harness."""

    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)

    async def read(self, name, limit=4096):
        try:
            with (self.path / name).open("rb") as f:
                data = f.read(limit + 1)
        except FileNotFoundError:
            return None
        require(len(data) <= limit, "响应文件过大")
        return data

    async def publish(self, name, data):
        dest = self.path / name
        tmp = self.path / (uuid.uuid4().hex + ".part")
        with tmp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        require(tmp.read_bytes() == data, "临时文件校验失败")
        if os.name == "nt":
            tmp.rename(dest)  # Windows rename fails on existing destinations
        else:
            os.link(tmp, dest)
            tmp.unlink()
        require(await self.read(name, len(data)) == data, "落盘回读不一致")


class Run:
    """Transaction log is authoritative. No updates to the original training CSV."""

    def __init__(self, location, simulation=False):
        require(sha(BASE) == REFERENCE, "00102.txt 与交接基准不符")
        self.root = Path(location)
        self.root.mkdir(parents=True, exist_ok=True)
        self.simulation = simulation
        self.db = sqlite3.connect(self.root / "rounds.sqlite", timeout=3)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v BLOB);
        CREATE TABLE IF NOT EXISTS jobs(
          n INTEGER PRIMARY KEY, job TEXT UNIQUE NOT NULL, phase TEXT NOT NULL,
          target BLOB NOT NULL, digest TEXT NOT NULL, session TEXT, shots TEXT, error TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS one_active ON jobs((1))
            WHERE phase NOT IN ('recorded','abandoned','preview_done');
        CREATE TABLE IF NOT EXISTS events(job TEXT, at TEXT, phase TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS evidence(job TEXT, name TEXT, raw BLOB, PRIMARY KEY(job,name));
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO meta VALUES('simulation',?)", (int(simulation),)
            )
        require(self.meta("simulation") == int(simulation), "仿真与实验目录必须分开")

    def meta(self, key):
        row = self.db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row[0] if row else None

    def seed(self, raw):
        training(raw)
        with self.db:
            self.db.execute("INSERT INTO meta VALUES('seed',?)", (raw,))
            self.db.execute("INSERT INTO meta VALUES('reference',?)", (REFERENCE,))

    def rows(self):
        data = training(self.meta("seed"))
        for r in self.db.execute(
            "SELECT * FROM jobs WHERE phase='recorded' ORDER BY n"
        ):
            shots = json.loads(r["shots"])
            mean = statistics.mean(shots)
            sd = statistics.stdev(shots) if len(shots) > 1 else 0.0
            data.append(
                dict(
                    zip(
                        FIELDS,
                        [
                            *validate(r["target"], BASE),
                            mean,
                            mean,
                            sd,
                            len(shots),
                            sd**2,
                            ",".join(map(str, shots)),
                        ],
                    )
                )
            )
        return data

    def export(self):
        tmp = self.root / (uuid.uuid4().hex + ".part")
        with tmp.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(self.rows())
        try:
            tmp.replace(self.root / "measurements.csv")
        except PermissionError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise ValueError(
                "结果已记入数据库，measurements.csv 无法更新。请关闭占用文件的程序并检查写入权限，"
                "再点“生成下一轮”。无需重复录入。"
            ) from exc

    def current(self):
        return self.db.execute("SELECT * FROM jobs ORDER BY n DESC LIMIT 1").fetchone()

    def event(self, job, phase, detail=""):
        self.db.execute(
            "INSERT INTO events VALUES(?,?,?,?)",
            (job, datetime.now().isoformat(timespec="milliseconds"), phase, detail),
        )

    def prepare(self, data=None, precise=False):
        require(self.meta("reference") == REFERENCE, "请先创建独立场次")
        latest = self.current()
        require(
            not latest or latest["phase"] in ("recorded", "abandoned", "preview_done"),
            "上轮未结束，禁止再次推荐或发送",
        )
        if data is None:
            data = recommend(self.rows(), precise)
        validate(data, BASE)
        job = uuid.uuid4().hex
        with self.db:
            self.db.execute(
                "INSERT INTO jobs(job,phase,target,digest) VALUES(?,?,?,?)",
                (job, "prepared", data, sha(data)),
            )
            self.event(job, "prepared", sha(data))
        return self.current()

    def move(self, job, previous, phase, **updates):
        require(set(updates) <= {"shots", "error", "session"}, "非法状态字段")
        with self.db:
            fields = "".join(", " + k + "=?" for k in updates)
            row = self.db.execute(
                "UPDATE jobs SET phase=?" + fields + " WHERE job=? AND phase=?",
                (phase, *updates.values(), job, previous),
            )
            require(row.rowcount == 1, "任务已处理或状态已变化")
            self.event(job, phase, updates.get("error", ""))

    def record(self, job, shots):
        require(
            isinstance(shots, list)
            and 1 <= len(shots) <= 1000
            and all(
                type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in shots
            ),
            "请提供真实、非负、有限的逐发有效读数",
        )
        row = self.current()
        require(
            row
            and row["job"] == job
            and row["phase"] in ("verified", "already_current"),
            "本轮尚无可靠的左侧确认",
        )
        self.move(job, row["phase"], "recorded", shots=json.dumps(shots))
        self.export()

    async def execute(self, files, job, mode, status=print, timeout=60, *, station=None):
        row = self.current()
        require(
            row and row["job"] == job and row["phase"] == "prepared", "禁止重发任务"
        )
        target = validate(row["target"], BASE)
        digest = sha(row["target"])
        require(
            row["digest"] == digest and mode in ("preview", "apply"), "摘要或模式不符"
        )
        ready = await asyncio.wait_for(files.read("session.ready"), 8)
        require(ready, "请先在 SID4 桌面启动接收程序")
        session, remote_mode, baseline, flavor = ready.decode("ascii").split()
        require(
            re.fullmatch("[0-9a-f]{32}", session)
            and mode == remote_mode
            and baseline == REFERENCE
            and flavor == ("test" if self.simulation else "live"),
            "会话模式、基准或测试环境不一致",
        )
        prefix = session + "-" + job
        key = f"{prefix} {digest} {mode}"
        if station:
            station.guard(ready)
        # A stale ready file is not a live receiver. This check cannot issue a Load.
        challenge = session + "-" + uuid.uuid4().hex
        try:
            async with asyncio.timeout(7):
                await files.publish(challenge + ".ping", challenge.encode("ascii"))
                while await files.read(challenge + ".pong") != challenge.encode(
                    "ascii"
                ):
                    await asyncio.sleep(0.1)
        except TimeoutError:
            raise TimeoutError("接收端离线或忙碌，未发送面形") from None
        require(not (self.root / "STOP").exists(), "STOP 已请求暂停")
        if station:
            station.guard(ready)
        phase = "transferring"
        self.move(job, "prepared", phase, session=session)

        def advance(new):
            nonlocal phase
            self.move(job, phase, new)
            phase = new
            status(new)

        async def wait_for(suffix):
            while True:
                data = await files.read(prefix + suffix)
                if data is not None:
                    return data.decode("ascii")
                error = await files.read(prefix + ".error")
                if error is not None:
                    raise RuntimeError(error.decode("utf-8", errors="replace")[:350])
                await asyncio.sleep(0.12)

        async def evidence(name, side):
            data = await files.read(prefix + "." + name + ".txt")
            require(data is not None, "没有独立回读文件")
            with self.db:
                self.db.execute("INSERT INTO evidence VALUES(?,?,?)", (job, name, data))
            return observed(data, side)

        try:
            async with asyncio.timeout(timeout):
                await files.publish(prefix + ".txt", row["target"])
                require(
                    await files.read(prefix + ".txt") == row["target"],
                    "目标文件回读错误",
                )
                advance("bytes_verified")
                if station:
                    station.guard(await files.read("session.ready"))
                await files.publish(prefix + ".job", key.encode("ascii"))
                advance("loading")
                msg = await wait_for(".plan")
                require(msg == key, "计划回执与本轮不符")
                left = await evidence("before", "left")
                right = await evidence("right", "right")
                require(right == target, "右侧计划与目标不符")
                if station:
                    station.check_before(left, target)
                advance("plan_checked")
                if mode == "preview":
                    require(await wait_for(".done") == key + " preview", "预览回执无效")
                    advance("preview_done")
                    return phase
                if left != target:
                    require(
                        await files.read("session.ready") == ready, "执行前会话发生变化"
                    )
                    require(not (self.root / "STOP").exists(), "STOP 已阻止 Apply")
                    advance("commit_pending")
                    if station:
                        station.guard(await files.read("session.ready"))
                    await files.publish(prefix + ".go", key.encode("ascii"))
                expected = "already_current" if left == target else "verified"
                require(
                    await wait_for(".done") == key + " " + expected,
                    "执行回执与本轮不符",
                )
                for name in ("left1", "left2"):
                    require(
                        await evidence(name, "left") == target, "左侧实际回读未匹配"
                    )
                if station:
                    require(await wait_for(".closed")==key,"执行标记未闭合")
                    await station.completed(files, self, key, job, expected)
                advance(expected)
                return phase
        except BaseException as exc:
            if phase not in ("verified", "already_current", "preview_done"):
                self.move(
                    job,
                    phase,
                    "review_required",
                    error=type(exc).__name__ + ": " + str(exc)[:350],
                )
            raise
