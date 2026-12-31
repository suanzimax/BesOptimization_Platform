"""Loopback-only DM Lab. Run with python3 server.py --open."""

import argparse
import getpass
import secrets
import http.client
import diagnostics
import codex_bridge
import sys
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from lab import (
    profile,
    load_csv,
    groups,
    summarize,
    advise,
    new_run,
    change,
    clean,
    check,
)
from analysis_tools import (
    with_advice,
    group_report,
    context,
    report,
    model_answer,
    DEEPSEEK_URL,
    DEEPSEEK_MODEL,
    model_info,
    answer,
    quality,
)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "runtime" / "pylib"))


@lru_cache(1)
def cli_status():
    return codex_bridge.identify()


DEEPSEEK_KEY = None
DEEPSEEK_VERIFIED = None
LOCAL_ONLY = False
DB = Path(os.getenv("DM_DATABASE", ROOT / "data" / "lab.sqlite3"))


def dump(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False)


def insert(con, r):
    return con.execute(
        "insert into runs(name,archive,body) values(?,?,?)",
        (r["name"], r["archive"], dump(r)),
    ).lastrowid


def init():
    DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DB)) as con, con:
        con.execute(
            "create table if not exists runs(id integer primary key, name text, archive integer, body text, revision integer default 0)"
        )
        if not con.execute("select count(*) from runs").fetchone()[0]:
            f = ROOT / "samples" / "2026-06-18.csv"
            b = profile(
                (ROOT / "samples" / "00102.txt").read_text().splitlines()[0].split()
            )
            r = load_csv(f.read_text(), "6 月 18 日 · 质子输运", b)
            r["source"] = hashlib.sha256(f.read_bytes()).hexdigest()
            insert(con, r)


def deepseek_call(payload, history=(), expected=None):
    global DEEPSEEK_VERIFIED
    check(not LOCAL_ONLY, "本服务仅支持本地统计。")
    check(DEEPSEEK_KEY, "本服务尚未配置 DeepSeek，请用 StartDeepSeek.command 启动。")
    cfg = {"model": DEEPSEEK_MODEL, "endpoint": DEEPSEEK_URL, "key": DEEPSEEK_KEY}
    try:
        reply = model_answer(payload, cfg, history=history)
        if expected:
            check(
                reply.strip().strip("`。 .") == expected,
                "模型回复未通过校验，请重新测试。",
            )
    except Exception:
        DEEPSEEK_VERIFIED = False
        raise
    DEEPSEEK_VERIFIED = True
    return {"text": reply, "model": DEEPSEEK_MODEL}


def deepseek_probe():
    token = "DM-" + secrets.token_hex(3).upper()
    deepseek_call(
        "连接自检。只输出下列编号，原样保留大小写，不要标点或其他文字。\n" + token,
        expected=token,
    )
    return {"text": "DeepSeek 已连接", "model": DEEPSEEK_MODEL}


def configure_deepseek():
    global DEEPSEEK_KEY
    check(not LOCAL_ONLY, "当前环境不允许连接 DeepSeek。")
    print(
        "DM Lab  ·  DeepSeek Flash  |  启动时发送一次短消息自检，不含实验数据。",
        flush=True,
    )
    while True:
        DEEPSEEK_KEY = getpass.getpass(
            "粘贴 DeepSeek API Key 后按回车（输入隐藏，留空退出） "
        ).strip()
        if not DEEPSEEK_KEY:
            return False
        while True:
            print("正在验证真实模型回复…", flush=True)
            try:
                result = diagnostics.tracked(
                    {"action": "deepseek_probe"}, lambda _: deepseek_probe()
                )
            except ValueError as exc:
                print("连接失败。", exc, flush=True)
                choice = (
                    input("回车重试，输入 K 更换密钥，输入 Q 退出  ").strip().lower()
                )
                if choice == "q":
                    DEEPSEEK_KEY = None
                    return False
                if choice == "k":
                    break
            else:
                print(result["text"], flush=True)
                return True


def existing_deepseek(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        data = json.loads(resp.read(2048))
        return (
            resp.status == 200
            and isinstance(data, dict)
            and data.get("service") == "dm-lab"
            and data.get("deepseek") is True
            and data.get("localOnly") is False
        )
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def api(d):
    action = d["action"]
    if LOCAL_ONLY and action in (
        "codex",
        "ping",
        "model",
        "deepseek",
        "deepseek_probe",
    ):
        raise ValueError(
            "本服务为本地统计模式。联网对话请在 Mac 上打开 StartDeepSeek.command 并使用新窗口。"
        )
    if action == "deepseek_probe":
        return deepseek_probe()
    with closing(sqlite3.connect(DB, timeout=8)) as con, con:
        if action not in (
            "state",
            "codex",
            "deepseek",
            "ping",
            "engine",
            "ask",
            "preview",
            "model",
            "report",
            "export",
            "round",
        ):
            con.execute("begin immediate")
        idx = d.get("id")
        if action == "new":
            idx = insert(
                con,
                new_run(
                    d["name"], d["operator"], d["budget"], d["ref"], d["candidate"]
                ),
            )
        elif action == "import":
            r = load_csv(d["csv"], d["name"])
            r["source"] = hashlib.sha256(d["csv"].encode()).hexdigest()
            idx = insert(con, r)
        if not idx:
            idx = con.execute("select max(id) from runs").fetchone()[0]
        row = con.execute(
            "select body,revision from runs where id=?", (idx,)
        ).fetchone()
        check(row, "找不到场次。")
        r, rev = json.loads(row[0]), row[1]
        if action not in ("state", "new", "import"):
            check(d["rev"] == rev, "另一窗口已更新记录，请刷新后核对，勿重复提交。")
            if action == "engine":
                from integrated import process

                return process(r, d)
            if action == "ping":
                cli_status.cache_clear()
                check(cli_status() == "ChatGPT 已登录", cli_status())
                return {"text": codex_bridge.probe()}
            if action == "deepseek":
                check(
                    DEEPSEEK_KEY,
                    "本服务尚未配置 DeepSeek，请用 StartDeepSeek.command 启动。",
                )
                q = clean(d["q"], 1400)
                payload = q
                if d.get("include") is True:
                    payload = context(r, q)
                    check(d.get("approved") == payload, "请重新预览本次摘要。")
                return deepseek_call(payload, d.get("history", []))
            if action == "codex":
                check(cli_status() == "ChatGPT 已登录", cli_status())
                prompt = codex_bridge.prompt_for(
                    r,
                    clean(d["q"], 1400),
                    d.get("history", []),
                    d.get("include") is True,
                )
                return {"text": codex_bridge.run_codex(prompt)}
            if action == "round":
                return {"text": group_report(r, d["group"])}
            if action == "report":
                return {"text": report(r)}
            if action == "export":
                return {"text": json.dumps(r, ensure_ascii=False, indent=2)}
            if action in ("model", "preview", "ask"):
                q = clean(d["q"], 1400)
                if action == "ask":
                    return {"text": answer(r, q)}
                payload = context(r, q)
                if action == "preview":
                    return {"text": payload}
                check(d["approved"] == payload, "请重新预览待发送内容。")
                return {"text": model_answer(payload, d.get("connection"))}
            change(r, d)
            rev += 1
            con.execute(
                "update runs set body=?,revision=? where id=?", (dump(r), rev, idx)
            )
        options = [
            dict(id=i, name=n, archive=a)
            for i, n, a in con.execute(
                "select id,name,archive from runs order by id desc"
            )
        ]
        s = summarize(r)
        return dict(
            id=idx,
            rev=rev,
            runs=options,
            quick={
                q: answer(r, q)
                for q in (
                    "能看出系统漂移吗？",
                    "下一步怎么安排？",
                    "哪组最稳定？",
                    "对比 #15 和 #16",
                )
            },
            info=dict(
                model_info(),
                localOnly=LOCAL_ONLY,
                deepseek=(
                    {
                        "model": DEEPSEEK_MODEL,
                        "endpoint": DEEPSEEK_URL,
                        "verified": DEEPSEEK_VERIFIED,
                    }
                    if DEEPSEEK_KEY and not LOCAL_ONLY
                    else None
                ),
                codex="本地统计模式" if LOCAL_ONLY else cli_status(),
                connection=codex_bridge.status(),
            ),
            run=dict(r, groups=with_advice(r)),
            summary=s,
            plan=advise(r),
            quality=quality(r, s),
        )


class Handler(BaseHTTPRequestHandler):
    def send(self, b, kind="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
        )
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def allowed(self):
        hosts = [f"{h}:{self.server.server_port}" for h in ["localhost", "127.0.0.1"]]
        return self.headers.get("Host") in hosts and self.headers.get("Origin") in [
            None,
            *["http://" + h for h in hosts],
        ]

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/health" and self.allowed():
            return self.send(
                dump(
                    {
                        "service": "dm-lab",
                        "localOnly": LOCAL_ONLY,
                        "deepseek": bool(DEEPSEEK_KEY) and not LOCAL_ONLY,
                        "verified": DEEPSEEK_VERIFIED,
                    }
                ).encode()
            )
        assets = {
            "/": ("index.html", "text/html"),
            "/style.css": ("style.css", "text/css"),
            "/lab-ui.js": ("lab-ui.js", "text/javascript"),
            "/app.js": ("app.js", "text/javascript"),
            "/mark.svg": ("mark.svg", "image/svg+xml"),
        }
        if not self.allowed() or self.path not in assets:
            return self.send(b"", status=404)
        f, m = assets[self.path]
        self.send((ROOT / "web" / f).read_bytes(), m)

    def do_POST(self):
        if (
            not self.allowed()
            or self.path != "/api"
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("X-DM-Lab") != "1"
        ):
            return self.send(b"", status=403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            check(0 < n < 8_000_000, "请求为空或超过 8 MB。")
            obj = json.loads(self.rfile.read(n))
            check(isinstance(obj, dict), "请求格式错误。")
            b = dump(diagnostics.tracked(obj, api)).encode()
        except ValueError as e:
            return self.send(dump({"error": str(e)}).encode(), status=400)
        except (KeyError, TypeError, OverflowError):
            return self.send(
                dump({"error": "请检查字段及数值类型。"}).encode(), status=400
            )
        except Exception:
            import traceback

            traceback.print_exc()
            return self.send(
                dump({"error": "处理失败。请刷新核对记录，并检查本机终端。"}).encode(),
                status=500,
            )
        self.send(b)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--test-chat", action="store_true")
    parser.add_argument("--deepseek", action="store_true")
    parser.add_argument("--local-only", action="store_true")
    args = parser.parse_args()
    LOCAL_ONLY = args.local_only or os.getenv("CODEX_SANDBOX_NETWORK_DISABLED") == "1"
    if LOCAL_ONLY:
        print("本地统计模式 · 不会向外部模型发起请求。", flush=True)
    if args.deepseek:
        if LOCAL_ONLY:
            parser.error("当前运行环境不允许访问 DeepSeek，未启动联网版。")
        if existing_deepseek(args.port):
            url = f"http://127.0.0.1:{args.port}/"
            print("DeepSeek 实验平台已启动，正在打开现有窗口。", url, flush=True)
            if args.open:
                webbrowser.open(url)
            sys.exit(0)
        if not sys.stdin.isatty():
            parser.error("请在交互式终端启动。")
        if not configure_deepseek():
            sys.exit(0)
    os.umask(0o077)
    init()
    try:
        http = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if args.deepseek:
            parser.error(f"端口 {args.port} 已被其他应用占用，请核对终端。")
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{http.server_port}/"
    print("DM Lab  ·  " + url + "   按 Ctrl+C 停止", flush=True)
    if args.test_chat and not LOCAL_ONLY:
        print("正在用随机编号校验 Codex 两轮问答，最长约 70 秒。", flush=True)
        try:
            check(cli_status() == "ChatGPT 已登录", cli_status())
            result = diagnostics.tracked(
                {"action": "ping"}, lambda _: {"text": codex_bridge.probe()}
            )
            print(result["text"], flush=True)
        except Exception as exc:
            codex_bridge.LAST = dict(ok=False, detail=str(exc))
            print("对话自检失败，已切换到本地统计。", exc, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()
