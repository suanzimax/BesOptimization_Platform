"""Rotating structured logs. No prompts, chat responses, keys, file contents or vectors."""

import json
import logging
import os
import threading
import time
import traceback
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path
from lab import now

ROOT = Path(__file__).resolve().parent
DIR = Path(os.getenv("DM_LOG_DIR", ROOT / "logs"))
logger = logging.getLogger("dm-lab")
logger.propagate = False
logger.setLevel(logging.INFO)
guard = threading.Lock()
ALLOWED = set(
    "decision replan configure agent_probe agent_model state ask preview model report export round lock review close correct shot void skip plan conclusion import new codex deepseek deepseek_probe ping engine baseline candidate share".split()
)
REASONS = {
    "auth": "登录",
    "network": "网络",
    "timeout": "超时",
    "permission": "权限",
    "quota": "额度",
    "model": "模型",
    "version": "版本",
    "input": "输入",
    "io": "读写",
    "internal": "运行",
    "stale": "窗口",
    "conflict": "冲突",
}


def record(action, data, start, trace, error=None, result=None):
    try:
        with guard:
            if not logger.handlers:
                DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
                h = RotatingFileHandler(
                    DIR / "events.jsonl",
                    maxBytes=2_000_000,
                    backupCount=4,
                    encoding="utf-8",
                )
                logger.addHandler(h)
        item = {
            "time": now(),
            "trace": trace,
            "action": action if action in ALLOWED else "unknown",
            "id": data.get("id") if type(data.get("id")) == int else None,
            "ms": round((time.monotonic() - start) * 1000),
            "level": "ERROR" if error else "INFO",
        }
        if result and "rev" in result:
            item.update(id=result["id"], revision=result["rev"])
        if action == "engine" and data.get("op") in (
            "lhs",
            "xls",
            "xlsx",
            "diagnose",
            "check",
            "gp",
            "rf",
            "demo",
            "stats",
            "status",
            "txt",
            "transfer",
            "test",
            "gpr_legacy",
            "csv",
        ):
            item.update(op=data["op"])
        if action in (
            "codex",
            "ping",
            "model",
            "deepseek",
            "deepseek_probe",
            "agent_model",
        ):
            item["turns"] = (
                len(data.get("history") or [])
                if type(data.get("history")) == list
                else 0
            )
            item["provider"] = {
                "deepseek": "DeepSeek",
                "deepseek_probe": "DeepSeek",
                "agent_model": "DeepSeek",
                "model": "API",
            }.get(action, "Codex")
            if not error:
                item["chars"] = len(result.get("text", ""))
        if error:
            item.update(error=type(error).__name__)
            frame = traceback.extract_tb(error.__traceback__)[-1]
            item["location"] = f"{Path(frame.filename).name}:{frame.lineno}"
            reason = next((k for k, v in REASONS.items() if v in str(error)), None)
            item["reason"] = reason or (
                "input" if isinstance(error, ValueError) else "internal"
            )
        logger.info(json.dumps(item, ensure_ascii=False))
    except Exception:
        pass


def recent():
    f = DIR / "events.jsonl"
    rows = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines()[-500:]:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return {"items": rows[::-1]}


def tracked(d, func):
    action = d.get("action")
    if action == "logs":
        return recent()
    trace = uuid.uuid4().hex[:12]
    start = time.monotonic()
    try:
        result = func(d)
    except Exception as exc:
        record(action, d, start, trace, error=exc)
        if isinstance(exc, ValueError):
            raise ValueError(f"{exc} 〔{trace}〕") from None
        raise ValueError(f"操作未完成，请在调试日志查找 {trace}。") from None
    record(action, d, start, trace, result=result)
    return dict(result, trace=trace)
