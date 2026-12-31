"""Only typed, attended SID4 jobs. No remote process or desktop control endpoint."""

import re
from dataclasses import dataclass, field
from threading import Event
from time import perf_counter
from sid4_loop import REFERENCE, observed, require, sha
from sid4_profile import decode
from preview_receipts import verify
from station_latency import record_ms


async def inspect_stage(files, name, content, directory):
    """Independent inspection is also possible without local ARM permission."""
    require(re.fullmatch(r"station-[0-9a-f]{32}\.log", name), "预检文件名无效")
    text = content.decode("utf-8-sig", errors="replace")
    lines = text.strip().splitlines()
    report = dict(log=name, status="RUNNING", digest=sha(content), exports={})
    if not lines or "STOP " in lines[-1] or "CANCELLED" in lines[-1]:
        report["status"] = "STOPPED"
        # An interrupted preflight may still have useful native exports. Never
        # upgrade STOPPED, even when all of the logged files are available.
        for key in ("before-left","before-right","repeat-left","repeat-right",
                    "candidate-right","candidate-left","after-right","after-left"):
            if not any(line.endswith(" " + key + " 52 values") for line in lines):
                continue
            path = name[:-4] + "-" + key + ".txt"
            try:
                raw = await files.read(path)
                observed(raw, key.split("-")[1])
                require(await files.read(path) == raw, "停止后的文件发生变化")
                local = directory / path
                if not local.exists():
                    with local.open("xb") as output:
                        output.write(raw)
                require(local.read_bytes() == raw, "已缓存的文件与原件冲突")
                report["exports"][key] = sha(raw)
            except (ValueError, OSError):
                report.setdefault("unverified", []).append(key)
        return report
    if "SAVE_VERIFIED" not in text:
        return report
    records = {}
    steps = ["before-left", "before-right", "repeat-left", "repeat-right"]
    restored = "CANDIDATE_AND_RESTORE_OK" in text
    if restored:
        steps += ["candidate-left", "candidate-right", "after-left", "after-right"]
    for step in steps:
        path = name[:-4] + "-" + step + ".txt"
        raw = await files.read(path)
        require(raw, "缺少导出文件 " + step)
        records[step] = raw
        report["exports"][step] = sha(raw)
        (directory / path).write_bytes(raw)
    for side in ("left", "right"):
        require(
            observed(records["before-" + side], side)
            == observed(records["repeat-" + side], side),
            "Save 回读不稳定",
        )
    report["status"] = verify(records, True) if restored else "SAVE_VERIFIED"
    return report


def allowed(current, target, absolute, step):
    require(
        all(abs(x) <= absolute for x in (*current, *target)), "数值超过现场绝对限值"
    )
    require(current[10:] == target[10:], "42 路固定通道与当前值不一致")
    require(
        all(abs(x - y) <= step for x, y in zip(current, target)),
        "目标超出现场允许的单步变化",
    )


async def preflight(files, expected=None):
    ready = await files.read("session.ready")
    require(ready, "Win7 未提供接收会话")
    parts = ready.decode("ascii").split()
    require(
        len(parts) == 4
        and parts[1:] == ["apply", REFERENCE, "live"]
        and re.fullmatch("[0-9a-f]{32}", parts[0]),
        "非本程序的受控会话",
    )
    sid = parts[0]
    require(expected is None or sid == expected, "Win7 会话已变化，旧授权已失效")
    prefix = "station-" + sid
    raw = await files.read(prefix + ".limits")
    require(raw and re.fullmatch(rb"\d{1,5} \d{1,3} \d{1,2}", raw), "缺少现场设置")
    absolute, step, count = map(int, raw.split())
    require(
        1 <= absolute <= 17000 and 1 <= step <= 250 and 1 <= count <= 20, "现场限值无效"
    )
    records = {}
    for name in (
        "before-left",
        "before-right",
        "repeat-left",
        "repeat-right",
        "candidate-left",
        "candidate-right",
        "after-left",
        "after-right",
        "armed-left",
    ):
        records[name] = await files.read(prefix + "-" + name + ".txt")
        require(records[name], "缺少预检文件 " + name)
    verify(records, True)
    current = observed(records["before-left"], "left")
    require(
        current
        == observed(records["repeat-left"], "left")
        == observed(records["armed-left"], "left")
        and observed(records["before-right"], "right")
        == observed(records["repeat-right"], "right"),
        "两组 Save 或授权前当前值不匹配",
    )
    allowed(current, current, absolute, step)
    require(
        await files.read("pending.lock") is None and await files.read("STOP") is None,
        "有未结任务或 STOP，停止下发",
    )
    require(await files.read("session.ready") == ready, "预检期间会话变化")
    return dict(sid=sid, absolute=absolute, step=step, count=count), current, records


@dataclass
class Session:
    tag: str
    sid: str
    absolute: int
    step: int
    count: int
    epoch: int
    cancelled: Event = field(default_factory=Event)
    current: tuple = ()
    sent: float = 0.0

    def guard(self, ready):
        require(
            not self.cancelled.is_set() and self.count > 0,
            "受控场次已暂停或已到轮数上限",
        )
        require(
            ready == f"{self.sid} apply {REFERENCE} live".encode("ascii"), "会话已变化"
        )

    def check_before(self, left, target):
        require(left == self.current, "左侧当前值与上一次实机回读不同")
        allowed(left, target, self.absolute, self.step)

    async def run(self, files, r, row, progress):
        require(
            not r.simulation and r.root.name == self.tag and row["phase"] == "prepared",
            "只能执行当前实验场次的新任务",
        )
        info, initial, records = await preflight(files, self.sid)
        require(
            (info["step"], info["absolute"]) == (self.step, self.absolute)
            and self.count <= info["count"],
            "现场限制已变化",
        )
        if not self.current:
            self.current = initial
        target = decode(row["target"])[1]
        self.check_before(self.current, target)
        job = row["job"]
        path = r.root / (job + ".txt")
        require(
            path.read_bytes() == row["target"]
            and not path.with_suffix(".transfer").exists(),
            "目标已变化或已单独发送，禁止再次下发",
        )
        require(
            not r.db.execute("SELECT 1 FROM evidence WHERE job=?", (job,)).fetchone(),
            "已有回读记录",
        )
        with r.db:
            r.event(
                job, "preflight", " ".join(k + "=" + sha(v) for k, v in records.items())
            )
        progress("preflight")
        self.sent = perf_counter()

        def update(stage):
            if stage == "bytes_verified":
                record_ms(
                    r.root,
                    "dispatch",
                    round(1000 * (perf_counter() - self.sent), 2),
                    job,
                )
            progress(stage)

        result = await r.execute(files, job, "apply", update, timeout=110, station=self)
        self.count -= 1
        self.current = target
        return result

    async def completed(self, files, r, key, job, outcome):
        prefix = key.split()[0]
        raw = await files.read(prefix + ".ms")
        require(raw and raw.startswith((key + " ").encode("ascii")), "缺少本轮耗时回执")
        fields = raw[len(key) + 1 :].split()
        require(
            len(fields) == 4 and all(re.fullmatch(rb"-?\d{1,6}", v) for v in fields),
            "计时回执格式异常",
        )
        save, load, apply, verify_ms = map(int, fields)
        require(
            min(save, load, verify_ms) >= 0
            and (apply == -1 if outcome == "already_current" else apply >= 0),
            "Apply 与计时回执冲突",
        )
        stamps = []
        for name in ("left1", "left2"):
            data = r.db.execute(
                "SELECT raw FROM evidence WHERE job=? AND name=?", (job, name)
            ).fetchone()[0]
            stamps.append(decode(b"\r\n".join(data.splitlines()))[2])
        require(stamps[1] > stamps[0], "两次左侧导出时间不独立，暂停核查")
        with r.db:
            r.db.execute("INSERT INTO evidence VALUES(?,?,?)", (job, "timing", raw))
        for name, value in [
            ("save", save),
            ("load", load),
            ("apply", apply),
            ("after", verify_ms),
        ]:
            if value >= 0:
                record_ms(r.root, name, value, job)
        record_ms(r.root, "device", round(1000 * (perf_counter() - self.sent), 2), job)
