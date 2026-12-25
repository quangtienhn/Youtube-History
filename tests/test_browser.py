"""Tests for BrowserManager spawn plans / mode handling (logic level).

EXTRACT must run headed on Xvfb: verified 2026-12-25 that Google
serves the "Welcome to My Activity" shell to headless Chromium even
with a valid signed-in profile, while headed renders the list.
REFRESH stays headless (YouTube cookie refresh path unchanged).
"""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.browser import (  # noqa: E402
    DISPLAY,
    BrowserBusy,
    BrowserManager,
    BrowserMode,
)
from app.myactivity import MYACTIVITY_URL  # noqa: E402


def make_manager() -> BrowserManager:
    return BrowserManager(Path("/tmp/profile"), Path("/tmp/cookies.txt"))


class SpawnPlanTest(unittest.TestCase):
    def test_extract_plan_is_xvfb_plus_headed_chromium_no_vnc(self):
        commands = make_manager()._extract_commands()
        self.assertEqual(len(commands), 2)
        (xvfb_args, xvfb_env), (chromium_args, chromium_env) = commands
        self.assertEqual(
            xvfb_args, ["Xvfb", DISPLAY, "-screen", "0", "1280x800x24"])
        self.assertIsNone(xvfb_env)
        self.assertEqual(chromium_args[0], "chromium")
        self.assertNotIn("--headless=new", chromium_args)
        self.assertEqual(chromium_env["DISPLAY"], DISPLAY)
        flat = [arg for args, _ in commands for arg in args]
        self.assertNotIn("x11vnc", flat)
        self.assertNotIn("websockify", flat)

    def test_refresh_args_stay_headless(self):
        args = make_manager()._chromium_args(headless=True)
        self.assertIn("--headless=new", args)

    def test_myactivity_url_is_the_verified_headed_one(self):
        self.assertEqual(
            MYACTIVITY_URL,
            "https://myactivity.google.com/product/youtube?pli=1",
        )


class _FakeWs:
    async def close(self):
        pass


def stub_browser(manager: BrowserManager, spawned: list, navigated: list):
    async def fake_spawn(*args, env=None):
        spawned.append((list(args), env))

    async def fake_ws_url(timeout=20.0):
        return "ws://127.0.0.1/devtools/page/1"

    async def fake_session():
        async def call(method, params=None):
            if method == "Page.navigate":
                navigated.append(params["url"])
            return {}

        return _FakeWs(), call

    manager._spawn = fake_spawn
    manager._cdp_ws_url = fake_ws_url
    manager._cdp_session = fake_session


class HeadedPageModeTest(unittest.TestCase):
    def test_runs_handler_in_extract_mode_and_returns_idle(self):
        manager = make_manager()
        spawned, navigated, modes = [], [], []
        stub_browser(manager, spawned, navigated)

        async def handler(call):
            modes.append(manager.mode)
            return "done"

        # Xvfb settle sleep would slow the test; shrink it.
        orig_sleep = asyncio.sleep

        async def fast_sleep(_seconds):
            await orig_sleep(0)

        asyncio.sleep = fast_sleep
        try:
            result = asyncio.run(
                manager.with_headed_page(MYACTIVITY_URL, handler))
        finally:
            asyncio.sleep = orig_sleep
        self.assertEqual(result, "done")
        self.assertEqual(modes, [BrowserMode.EXTRACT])
        self.assertEqual(manager.mode, BrowserMode.IDLE)
        self.assertEqual(navigated, [MYACTIVITY_URL])
        self.assertEqual([args[0] for args, _ in spawned],
                         ["Xvfb", "chromium"])
        self.assertNotIn("--headless=new", spawned[1][0])
        self.assertEqual(spawned[1][1]["DISPLAY"], DISPLAY)

    def test_before_navigate_runs_before_first_navigation(self):
        manager = make_manager()
        spawned, navigated, order = [], [], []
        stub_browser(manager, spawned, navigated)
        orig_navigate = None

        async def before(call):
            order.append(("before", list(navigated)))
            await call("Network.enable")
            await call("Network.setCookies", {"cookies": []})

        async def handler(call):
            order.append(("handler", list(navigated)))
            return "done"

        orig_sleep = asyncio.sleep

        async def fast_sleep(_seconds):
            await orig_sleep(0)

        asyncio.sleep = fast_sleep
        try:
            result = asyncio.run(manager.with_headed_page(
                MYACTIVITY_URL, handler, before_navigate=before))
        finally:
            asyncio.sleep = orig_sleep
        self.assertEqual(result, "done")
        # Injection hook saw no navigation yet; handler saw it done.
        self.assertEqual(order, [("before", []),
                                 ("handler", [MYACTIVITY_URL])])

    def test_busy_when_login_running(self):
        manager = make_manager()
        manager.mode = BrowserMode.LOGIN

        async def handler(call):  # pragma: no cover - must not run
            raise AssertionError("handler ran while busy")

        with self.assertRaises(BrowserBusy):
            asyncio.run(manager.with_headed_page(MYACTIVITY_URL, handler))
        self.assertEqual(manager.mode, BrowserMode.LOGIN)

    def test_handler_error_still_returns_idle(self):
        manager = make_manager()
        spawned, navigated = [], []
        stub_browser(manager, spawned, navigated)

        async def handler(call):
            raise RuntimeError("boom")

        orig_sleep = asyncio.sleep

        async def fast_sleep(_seconds):
            await orig_sleep(0)

        asyncio.sleep = fast_sleep
        try:
            with self.assertRaises(RuntimeError):
                asyncio.run(manager.with_headed_page(MYACTIVITY_URL, handler))
        finally:
            asyncio.sleep = orig_sleep
        self.assertEqual(manager.mode, BrowserMode.IDLE)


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


class LiveLoginPageTest(unittest.TestCase):
    def test_refuses_when_login_not_running(self):
        manager = make_manager()

        async def handler(call):  # pragma: no cover - must not run
            raise AssertionError("handler ran without login browser")

        with self.assertRaises(BrowserBusy) as ctx:
            asyncio.run(manager.with_live_login_page(handler))
        self.assertIn("login browser is not running", str(ctx.exception))
        self.assertEqual(manager.mode, BrowserMode.IDLE)

    def test_runs_in_login_mode_without_spawn_or_stop(self):
        manager = make_manager()
        manager.mode = BrowserMode.LOGIN
        spawned, navigated, modes = [], [], []
        stub_browser(manager, spawned, navigated)

        async def handler(call):
            modes.append(manager.mode)
            return "done"

        result = asyncio.run(manager.with_live_login_page(handler))
        self.assertEqual(result, "done")
        self.assertEqual(modes, [BrowserMode.LOGIN])
        self.assertEqual(manager.mode, BrowserMode.LOGIN)  # not stopped
        self.assertEqual(spawned, [])  # no new browser
