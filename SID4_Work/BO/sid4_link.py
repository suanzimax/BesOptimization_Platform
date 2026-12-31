"""PC-SID4: file transport only, over the existing Bitvise service."""

import asyncio
import os
import getpass
import json
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
import asyncssh

HOST = os.environ.get("SID4_HOST","")
SOURCE = os.environ.get("SID4_SOURCE","")
PIN = os.environ.get("SID4_HOST_KEY","")
WORK = Path(__file__).resolve().parents[1]


def trusted_keys():
    db = asyncssh.read_known_hosts(str(Path.home() / ".ssh" / "known_hosts"))
    keys = [k for k in db.match(HOST, HOST, None)[0] if k.get_fingerprint() == PIN]
    if not keys:
        raise ValueError("PC-SID4 主机指纹未核对，停止登录。")
    return keys, [], []


class Files:
    def __init__(self, sftp):
        self.sftp = sftp

    @staticmethod
    def path(name):
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,100}", name):
            raise ValueError("Invalid exchange filename")
        return "SID4_Exchange/" + name

    async def read(self, name, limit=4096):
        try:
            async with self.sftp.open(self.path(name), "rb") as stream:
                data = await stream.read(limit + 1)
        except (asyncssh.SFTPNoSuchFile, asyncssh.SFTPNoSuchPath):
            return None
        if len(data) > limit:
            raise ValueError("Remote file too large")
        return data

    async def publish(self, name, data):
        """Exclusive temp file; publish by non-overwriting SFTP rename."""
        if not data or len(data) > 1048576:
            raise ValueError("Unexpected payload length")
        tmp = uuid4().hex + ".part"
        async with self.sftp.open(self.path(tmp), "xb") as stream:
            await stream.write(data)
        if await self.read(tmp, len(data)) != data:
            raise IOError("Remote staging readback mismatch")
        await self.sftp.rename(self.path(tmp), self.path(name))
        if await self.read(name, len(data)) != data:
            raise IOError("Remote final readback mismatch")


@asynccontextmanager
async def connect(user, password):
    if not (HOST and SOURCE and PIN) or ((WORK / "DEMO_ONLY").exists() and HOST != "127.0.0.1"):
        raise ValueError("Demo or unconfigured checkout: equipment connection disabled")
    async with asyncssh.connect(
        HOST,
        username=user,
        password=password,
        local_addr=(SOURCE, 0),
        config=None,
        known_hosts=trusted_keys(),
        client_keys=None,
        agent_path=None,
        preferred_auth="password",
        login_timeout=18,
        connect_timeout=18,
        keepalive_interval=15,
        keepalive_count_max=2,
    ) as conn:
        if conn.get_server_host_key().get_fingerprint() != PIN:
            raise ValueError("Server key changed")
        async with conn.start_sftp_client() as sftp:
            await sftp.makedirs("SID4_Exchange", exist_ok=True)
            yield Files(sftp)


async def probe(user, password):
    async with asyncio.timeout(32):
        async with connect(user, password) as files:
            name = "connection-" + uuid4().hex + ".check"
            data = ("Connectivity check only. Do not load.\n" + name).encode("ascii")
            await files.publish(name, data)
            return await files.sftp.realpath("SID4_Exchange")


def login():
    if not sys.stdin.isatty():
        raise RuntimeError("Please use an interactive console.")
    print("PC-SID4   configured source -> pinned instrument   Bitvise SFTP")
    print("只在目标账户主目录的 SID4_Exchange 中收发文件。密码不会保存。")
    user = input("Bitvise 登录名 [dmtransfer]：").strip() or "dmtransfer"
    return user, getpass.getpass("密码（输入不回显）：")


if __name__ == "__main__":
    report = WORK / "connection.json"
    try:
        print("仅测试认证和普通文件的写入、重命名、回读，不加载面形。")
        path = asyncio.run(probe(*login()))
        status = {"result": "SFTP_READBACK_OK", "directory": path}
    except Exception as exc:
        status = {"result": "FAILED", "error": type(exc).__name__}
        print("连接未完成：", str(exc))
    report.write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(status)
    input("按回车关闭。")
