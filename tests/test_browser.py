"""Tests for BrowserManager spawn plans / mode handling (logic level).

LOGIN runs headed on Xvfb (manual sign-in); REFRESH stays headless
(YouTube cookie refresh). No automated-login/extraction modes.
"""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.browser import (  # noqa: E402
    BrowserManager,
    BrowserMode,
)


def make_manager() -> BrowserManager:
    return BrowserManager(Path("/tmp/profile"), Path("/tmp/cookies.txt"))


class SpawnPlanTest(unittest.TestCase):
    def test_refresh_args_stay_headless(self):
        args = make_manager()._chromium_args(headless=True)
        self.assertIn("--headless=new", args)

    def test_login_args_headed_and_modes(self):
        args = make_manager()._chromium_args(headless=False)
        self.assertNotIn("--headless=new", args)
        self.assertEqual(
            [m.value for m in BrowserMode], ["idle", "login", "refresh"])


class _FakeProc:
    def __init__(self):
        self.returncode = None
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    async def wait(self):
        return 0

    def kill(self):  # pragma: no cover
        self.returncode = -9


class GracefulCloseTest(unittest.TestCase):
    def _manager_with_procs(self):
        manager = make_manager()
        chromium, xvfb = _FakeProc(), _FakeProc()
        manager._procs = [xvfb, chromium]
        manager._proc_names = ["Xvfb", "chromium"]
        return manager, chromium, xvfb

    def test_browser_close_sent_then_leftovers_terminated(self):
        manager, chromium, xvfb = self._manager_with_procs()
        sent = []

        async def fake_close():
            sent.append(True)
            chromium.returncode = 0  # Chromium exits by itself

        manager._send_browser_close = fake_close
        asyncio.run(manager._stop_procs())
        self.assertEqual(sent, [True])
        self.assertFalse(chromium.terminated)  # flushed, not SIGTERM
        self.assertTrue(xvfb.terminated)
        self.assertEqual(manager._procs, [])

    def test_close_failure_falls_back_to_terminate(self):
        manager, chromium, xvfb = self._manager_with_procs()

        async def failing_close():
            raise RuntimeError("CDP gone")

        manager._send_browser_close = failing_close
        asyncio.run(manager._stop_procs())  # must not raise or hang
        self.assertTrue(chromium.terminated)
        self.assertTrue(xvfb.terminated)
        self.assertEqual(manager._procs, [])

    def test_no_procs_no_close_attempt(self):
        manager = make_manager()

        async def failing_close():  # pragma: no cover
            raise AssertionError("close attempted with no procs")

        manager._send_browser_close = failing_close
        asyncio.run(manager._stop_procs())


if __name__ == "__main__":
    unittest.main()


