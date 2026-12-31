import asyncio
import json
import secrets
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from sid4_loop import Run, BASE, HERE, Folder, observed
import asyncssh
import sid4_link
from experiment import load_measurement

REPLAY = HERE.parent / "receiver" / "Replay.exe"
HISTORY = sorted(
    (HERE.parents[1] / "SID4_Work/fixtures/seed/config").glob(
        "*.txt"
    )
)
INPUT = HISTORY[0].read_bytes()
TRAIN = (HERE / "lhs_data.csv").read_bytes()


class RoundTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # The sklearn cold start can take seconds on this host.
        asyncio.get_running_loop().slow_callback_duration = 30

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bus = self.root / "exchange"
        self.bus.mkdir()
        self.files = Folder(self.bus)
        self.runlog = Run(self.root / "local", simulation=True)
        self.addCleanup(self.runlog.db.close)
        self.runlog.seed(TRAIN)

    async def start(self, fault="ok", mode="apply"):
        self.proc = subprocess.Popen(
            [REPLAY, self.bus, HERE / "00102.txt", mode, fault],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        def shutdown():
            if self.proc.poll() is None:
                self.proc.terminate()
            self.proc.wait(timeout=5)

        self.addCleanup(shutdown)
        async with asyncio.timeout(7):
            while not (self.bus / "session.ready").exists():
                self.assertIsNone(self.proc.poll())
                await asyncio.sleep(0.03)

    def calls(self):
        log = self.bus / "calls.log"
        return log.read_text().count("APPLY") if log.exists() else 0

    async def execute(self, job, mode="apply", timeout=6):
        return await self.runlog.execute(
            self.files, job, mode, lambda phase: None, timeout
        )

    async def test_real_bo_two_rounds(self):
        await self.start()
        loop = self.runlog
        for i in range(2):
            row = loop.prepare()
            job = row["job"]
            self.assertEqual(await self.execute(job), "verified")
            self.assertEqual(self.calls(), i + 1)
            with self.assertRaises(ValueError):
                await self.execute(job)
            with self.assertRaises(ValueError):
                loop.record(job, [float("nan")])
            loop.record(job, [12345678.0, 16000000.0, 23456789.0])
            with self.assertRaises(ValueError):
                loop.record(job, [9.0])
            self.assertEqual(len(loop.rows()), 35 + i)
        self.assertEqual(self.calls(), 2)

    async def test_preview(self):
        await self.start(mode="preview")
        job = self.runlog.prepare(INPUT)["job"]
        with self.assertRaises(ValueError):
            await self.execute(job)
        self.assertEqual(await self.execute(job, "preview"), "preview_done")
        with self.assertRaises(ValueError):
            self.runlog.record(job, [1])
        self.assertEqual(self.calls(), 0)

    async def test_repeat_target_skips_second_apply(self):
        await self.start()
        for expected in ("verified", "already_current"):
            job = self.runlog.prepare(INPUT)["job"]
            self.assertEqual(await self.execute(job), expected)
            self.runlog.record(job, [2, 4, 6])
        self.assertEqual(self.calls(), 1)

    async def test_lost_reply_and_restart(self):
        await self.start("lost")
        job = self.runlog.prepare(INPUT)["job"]
        with self.assertRaises(TimeoutError):
            await self.execute(job, timeout=2)
        self.assertEqual(self.calls(), 1)
        self.assertTrue((self.bus / "audit" / "pending.lock").exists())
        restart = Run(self.root / "local", True)
        self.addCleanup(restart.db.close)
        self.assertEqual(restart.current()["phase"], "review_required")
        with self.assertRaises(ValueError):
            restart.prepare(INPUT)
        with self.assertRaises(ValueError):
            await restart.execute(self.files, job, "apply")

    async def fault(self, kind, total):
        await self.start(kind)
        job = self.runlog.prepare(INPUT)["job"]
        with self.assertRaises(RuntimeError):
            await self.execute(job)
        self.assertEqual(self.runlog.current()["phase"], "review_required")
        self.assertEqual(self.calls(), total)
        with self.assertRaises(ValueError):
            self.runlog.record(job, [1.0])

    async def test_plan_mismatch(self):
        await self.fault("bad-plan", 0)

    async def test_failed_apply(self):
        await self.fault("unchanged", 1)

    async def test_changed_second_readback(self):
        await self.fault("bad-second", 1)

    async def test_host_rejects_modified_right(self):
        await self.start()
        job = self.runlog.prepare(INPUT)["job"]
        read = self.files.read

        async def tamper(name, limit=4096):
            if name.endswith(".right.txt"):
                return HISTORY[1].read_bytes()
            return await read(name, limit)

        self.files.read = tamper
        with self.assertRaisesRegex(ValueError, "右侧"):
            await self.execute(job)
        self.assertFalse(list(self.bus.glob("*.go")))
        self.assertEqual(self.calls(), 0)

    async def test_host_rejects_modified_left(self):
        await self.start()
        job = self.runlog.prepare(INPUT)["job"]
        read = self.files.read

        async def tamper(name, limit=4096):
            if name.endswith(".left2.txt"):
                return BASE
            return await read(name, limit)

        self.files.read = tamper
        with self.assertRaisesRegex(ValueError, "左侧"):
            await self.execute(job)
        self.assertEqual(self.calls(), 1)

    async def test_two_submitters(self):
        await self.start()
        job = self.runlog.prepare(INPUT)["job"]
        replies = await asyncio.gather(
            self.execute(job), self.execute(job), return_exceptions=True
        )
        self.assertEqual(replies.count("verified"), 1)
        self.assertEqual(self.calls(), 1)

    async def test_invalid_files_and_replay_isolation(self):
        with self.assertRaises(ValueError):
            self.runlog.prepare(BASE)
        with self.assertRaises(ValueError):
            self.runlog.prepare(INPUT.replace(b"\n", b"\r\n"))
        with self.assertRaises(ValueError):
            observed(INPUT, "left")
        await self.start()
        live = Run(self.root / "live")
        self.addCleanup(live.db.close)
        live.seed(TRAIN)
        job = live.prepare(INPUT)["job"]
        with self.assertRaises(ValueError):
            await live.execute(self.files, job, "apply")
        self.assertEqual(self.calls(), 0)

    async def test_all_history_preview(self):
        await self.start(mode="preview")
        self.assertEqual(len(HISTORY), 33)
        for sample in HISTORY:
            job = self.runlog.prepare(sample.read_bytes())["job"]
            self.assertEqual(await self.execute(job, "preview"), "preview_done")
        self.assertEqual(self.calls(), 0)

    async def test_sftp_authenticated_loopback(self):
        # Real SSH, SFTP, and receipt path. Only loopback, random port, throwaway test key.
        secret = secrets.token_urlsafe(24)
        key = asyncssh.generate_private_key("ssh-ed25519")

        class Login(asyncssh.SSHServer):
            def password_auth_supported(self):
                return True

            def validate_password(self, user, password):
                return user == "offline" and secrets.compare_digest(secret, password)

        async with asyncssh.listen(
            "127.0.0.1",
            0,
            server_factory=Login,
            server_host_keys=[key],
            sftp_factory=lambda c: asyncssh.SFTPServer(
                c, chroot=self.bus.as_posix().encode()
            ),
        ) as srv:
            client = asyncssh.connect

            def dial(host, **kwargs):
                return client(host, srv.get_port(), **kwargs)

            with (
                patch.object(sid4_link, "HOST", "127.0.0.1"),
                patch.object(sid4_link, "SOURCE", "127.0.0.1"),
                patch.object(sid4_link, "PIN", key.get_fingerprint()),
                patch.object(
                    sid4_link,
                    "trusted_keys",
                    return_value=([key.convert_to_public()], [], []),
                ),
                patch.object(asyncssh, "connect", dial),
            ):
                async with sid4_link.connect("offline", secret) as files:
                    self.bus = self.bus / "SID4_Exchange"
                    await self.start()
                    row = self.runlog.prepare(INPUT)
                    state = await self.runlog.execute(
                        files, row["job"], "apply", lambda s: None, 15
                    )
                    self.assertEqual(state, "verified")
                    self.assertEqual(self.calls(), 1)
                    self.assertEqual(len(list(self.bus.glob("*.part"))), 0)

    async def test_diagnostic_input(self):
        path = self.root / "measurement.json"
        packet = dict(job="a", sha256="b", unit="protons", valid=True, shots=[100, 200])
        path.write_text(json.dumps(packet), encoding="utf-8")
        self.assertEqual(load_measurement(path, "a", "b"), [100, 200])
        for key, v in {
            "job": "c",
            "sha256": "d",
            "unit": "MeV",
            "valid": False,
        }.items():
            path.write_text(json.dumps({**packet, key: v}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_measurement(path, "a", "b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
