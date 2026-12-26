"""Chromium profile manager.

Modes, never at the same time (single state machine + lock):
- LOGIN: headed Chromium on Xvfb, exposed via x11vnc + websockify/noVNC
  bound to localhost only. The add-on's ingress server reverse-proxies
  it, so HA ingress authentication is the only gate (by user request,
  no extra VNC password inside the LAN/ingress).
- REFRESH: headless Chromium with the same profile, loads YouTube,
  exports cookies over CDP to /data/cookies.txt for yt-dlp.
Every mode ends with a graceful CDP Browser.close (bounded, with
terminate fallback) so Chromium flushes profile/cookies to disk;
killing it with SIGTERM may lose the Google session.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.request
from enum import Enum
from pathlib import Path

from .cookies import cdp_cookies_to_netscape, count_cookie_lines
from . import myactivity_diag as diag

log = logging.getLogger(__name__)

CDP_PORT = 9222
VNC_PORT = 5900
NOVNC_PORT = 6080
DISPLAY = ":99"
HISTORY_URL = "https://www.youtube.com/feed/history"
LOGIN_URL = "https://www.youtube.com/feed/history"


class BrowserMode(Enum):
    IDLE = "idle"
    LOGIN = "login"
    REFRESH = "refresh"


class BrowserBusy(RuntimeError):
    pass


class NeedLogin(RuntimeError):
    pass


class BrowserManager:
    def __init__(self, profile_dir: Path, cookies_file: Path):
        self.profile_dir = profile_dir
        self.cookies_file = cookies_file
        self.mode = BrowserMode.IDLE
        self._lock = asyncio.Lock()
        self._procs: list[asyncio.subprocess.Process] = []
        self._proc_names: list[str] = []

    # ------------------------------------------------------------------
    async def _spawn(self, *args: str, env: dict | None = None) -> asyncio.subprocess.Process:
        log.info("spawn: %s", " ".join(args))
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        self._procs.append(proc)
        self._proc_names.append(args[0] if args else "")
        return proc

    async def _send_browser_close(self) -> None:
        """CDP Browser.close over the browser-level websocket.

        Raises on any failure; the caller falls back to terminate.
        Bounded: short HTTP fetch + short websocket exchange."""
        import websockets  # local import: not needed for unit tests

        def _fetch() -> dict:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{CDP_PORT}/json/version", timeout=2
            ) as resp:
                return json.loads(resp.read().decode("utf-8"))

        version = await asyncio.wait_for(asyncio.to_thread(_fetch), timeout=3)
        ws_url = version["webSocketDebuggerUrl"]
        ws = await websockets.connect(
            ws_url, max_size=1024 * 1024, open_timeout=3, close_timeout=2
        )
        try:
            await ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
            # Chromium usually drops the socket while closing; a
            # reply or a closed connection both mean it heard us.
            try:
                await asyncio.wait_for(ws.recv(), timeout=3)
            except Exception:  # noqa: BLE001 - socket closing is success
                pass
        finally:
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass

    async def _graceful_close(self) -> bool:
        """Ask Chromium to close itself so profile/cookies flush.

        Returns True if the close was sent. Never raises, never
        hangs: total budget ~6s, then _stop_procs terminates."""
        if not any(proc.returncode is None for proc in self._procs):
            return False
        try:
            await asyncio.wait_for(self._send_browser_close(), timeout=6)
        except Exception as exc:  # noqa: BLE001 - fallback is terminate
            log.info("Graceful Browser.close failed (%s); terminating", exc)
            return False
        # Give Chromium a moment to exit on its own before SIGTERM.
        deadline = asyncio.get_event_loop().time() + 3
        while asyncio.get_event_loop().time() < deadline:
            if all(proc.returncode is not None or name != "chromium"
                   for proc, name in zip(self._procs, self._proc_names)):
                break
            await asyncio.sleep(0.2)
        return True

    async def _stop_procs(self) -> None:
        await self._graceful_close()
        for proc in reversed(self._procs):
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
        for proc in reversed(self._procs):
            if proc.returncode is None:
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
        self._procs.clear()
        self._proc_names.clear()

    def _chromium_args(self, headless: bool) -> list[str]:
        args = [
            "chromium",
            f"--user-data-dir={self.profile_dir}",
            f"--remote-debugging-port={CDP_PORT}",
            "--remote-debugging-address=127.0.0.1",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-first-run",
            "--disable-extensions",
            "--disk-cache-size=52428800",  # 50MB
            "--window-size=1280,800",
            "--lang=vi",
        ]
        if headless:
            args.append("--headless=new")
        args.append("about:blank")
        return args

    @staticmethod
    def _xvfb_args() -> list[str]:
        return ["Xvfb", DISPLAY, "-screen", "0", "1280x800x24"]

    # ---- CDP helpers ---------------------------------------------------
    async def _cdp_ws_url(self, timeout: float = 20.0) -> str:
        deadline = asyncio.get_event_loop().time() + timeout
        last_exc: Exception | None = None
        while asyncio.get_event_loop().time() < deadline:
            try:
                def _fetch() -> list:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=3
                    ) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                targets = await asyncio.to_thread(_fetch)
                for target in targets:
                    if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                        return target["webSocketDebuggerUrl"]
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
            await asyncio.sleep(0.5)
        raise RuntimeError(f"Chromium CDP not reachable: {last_exc}")

    async def _cdp_session(self):
        """Return (websocket, call) where call(method, params) -> result dict."""
        import websockets  # local import: not needed for unit tests

        ws_url = await self._cdp_ws_url()
        ws = await websockets.connect(
            ws_url, max_size=16 * 1024 * 1024, open_timeout=10, close_timeout=5
        )
        counter = {"id": 0}

        async def call(method: str, params: dict | None = None) -> dict:
            counter["id"] += 1
            msg_id = counter["id"]
            await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
            # Overall deadline: a stream of unrelated CDP events must
            # not keep this call (and the poll holding the lock) alive
            # forever; each recv alone was already bounded at 30s.
            deadline = asyncio.get_event_loop().time() + 30
            while True:
                remaining = deadline - asyncio.get_event_loop().time()
                if remaining <= 0:
                    raise asyncio.TimeoutError(f"CDP {method} timed out")
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                msg = json.loads(raw)
                if msg.get("id") == msg_id:
                    if "error" in msg:
                        raise RuntimeError(f"CDP {method} error: {msg['error']}")
                    return msg.get("result", {})

        return ws, call

    async def _export_cookies_via_cdp(self) -> int:
        """Export cookies from the running Chromium. Returns cookie count."""
        ws, call = await self._cdp_session()
        try:
            await call("Network.enable")
            try:
                result = await call("Network.getAllCookies")
                cookies = result.get("cookies", [])
            except RuntimeError:
                result = await call("Storage.getCookies")
                cookies = result.get("cookies", [])
        finally:
            await ws.close()
        text = cdp_cookies_to_netscape(cookies)
        count = count_cookie_lines(text)
        if count == 0:
            raise NeedLogin("No YouTube/Google cookies in profile (not logged in?)")
        tmp = self.cookies_file.with_suffix(".txt.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.cookies_file)
        log.info("Exported %d cookies to %s", count, self.cookies_file)
        return count

    async def _current_page_state(self) -> tuple[str, str]:
        """(url, title) of the running Chromium page via CDP."""
        ws, call = await self._cdp_session()
        try:
            result = await call(
                "Runtime.evaluate",
                {"expression": "JSON.stringify({url: location.href, title: document.title})",
                 "returnByValue": True},
            )
            value = result.get("result", {}).get("value", "{}")
            data = json.loads(value)
            return str(data.get("url", "")), str(data.get("title", ""))
        finally:
            await ws.close()

    @staticmethod
    def _looks_like_login(url: str, title: str) -> bool:
        url_l, title_l = url.lower(), title.lower()
        return (
            "accounts.google.com" in url_l
            or "/signin" in url_l
            or "sign in" in title_l
            or "đăng nhập" in title_l
        )

    # ---- LOGIN mode ----------------------------------------------------
    async def start_login(self) -> None:
        if self.mode is BrowserMode.LOGIN:
            return
        if self.mode is not BrowserMode.IDLE:
            raise BrowserBusy(f"Browser busy: {self.mode.value}")
        async with self._lock:
            if self.mode is not BrowserMode.IDLE:
                raise BrowserBusy(f"Browser busy: {self.mode.value}")
            self.mode = BrowserMode.LOGIN
            try:
                env = dict(os.environ, DISPLAY=DISPLAY)
                await self._spawn(*self._xvfb_args())
                await asyncio.sleep(1)
                await self._spawn(*self._chromium_args(headless=False), env=env)
                await self._cdp_ws_url()
                # Navigate to YouTube history; Google will redirect to
                # sign-in if the profile is not logged in yet.
                ws, call = await self._cdp_session()
                try:
                    await call("Page.enable")
                    await call("Page.navigate", {"url": LOGIN_URL})
                finally:
                    await ws.close()
                await self._spawn(
                    "x11vnc", "-display", DISPLAY, "-localhost", "-nopw",
                    "-forever", "-shared", "-rfbport", str(VNC_PORT), "-quiet",
                )
                await self._spawn(
                    "websockify", "--web=/usr/share/novnc",
                    f"127.0.0.1:{NOVNC_PORT}", f"127.0.0.1:{VNC_PORT}",
                )
                await asyncio.sleep(1)
                log.info("Login browser started (noVNC on 127.0.0.1:%d)", NOVNC_PORT)
            except Exception:
                await self._stop_procs()
                self.mode = BrowserMode.IDLE
                raise

    async def finish_login(self) -> int:
        """Export cookies from the login browser, then stop it."""
        if self.mode is not BrowserMode.LOGIN:
            raise BrowserBusy("Login browser is not running")
        async with self._lock:
            try:
                count = await self._export_cookies_via_cdp()
                url, title = await self._current_page_state()
                if self._looks_like_login(url, title):
                    raise NeedLogin(
                        "Vẫn đang ở trang đăng nhập Google. Hãy đăng nhập xong rồi bấm Xong. / Still on the Google login page. Finish logging in, then click Done."
                    )
                return count
            finally:
                await self._stop_procs()
                self.mode = BrowserMode.IDLE


    # ---- My Activity diagnostic (live login session only) --------------
    async def run_myactivity_diag(self) -> dict:
        """One diagnostic read inside the live manual-login session.

        No DB writes. Navigates the current tab to My Activity, waits
        for the real list, tries the page RPC then DOM extraction,
        and returns the tab to YouTube history afterwards so the user
        can press Done to export cookies + test poll.
        """
        import time as _time
        from datetime import datetime

        if self.mode is not BrowserMode.LOGIN:
            raise BrowserBusy("Login browser is not running")
        started = _time.monotonic()
        diagnostics: dict = {}
        async with self._lock:
            ws, call = await self._cdp_session()
            try:
                await call("Page.enable")
                await call("Runtime.enable")

                async def evaluate(expr: str, await_promise: bool = False):
                    result = await call("Runtime.evaluate", {
                        "expression": expr, "returnByValue": True,
                        "awaitPromise": await_promise})
                    if result.get("exceptionDetails"):
                        raise RuntimeError("page evaluate failed")
                    return result.get("result", {}).get("value")

                await call("Page.navigate", {"url": diag.MYACTIVITY_URL})
                state: dict = {}
                verdict = "loading"
                deadline = _time.monotonic() + 25
                while _time.monotonic() < deadline:
                    await asyncio.sleep(1)
                    raw = await evaluate(diag.PAGE_STATE_JS)
                    state = json.loads(raw or "{}")
                    verdict = diag.classify_page(state)
                    if verdict != "loading":
                        break
                diagnostics.update({
                    "page_state": verdict,
                    "cards": state.get("cards", 0),
                    "final_host_path": _host_path(state.get("url", "")),
                })
                if verdict != "ready":
                    return {
                        "status": verdict,
                        "method": None, "rows": 0, "samples": [],
                        "newest": None, "oldest": None,
                        "elapsed_seconds": round(_time.monotonic() - started, 1),
                        "diagnostics": diagnostics,
                    }
                # (a) RPC inside the signed-in page, last 2 days
                now_epoch = int(_time.time())
                rpc_raw = await evaluate(
                    diag.rpc_fetch_js(now_epoch - 2 * 86400, now_epoch),
                    await_promise=True)
                rpc = json.loads(rpc_raw or "{}")
                diagnostics["rpc_status"] = rpc.get("status")
                diagnostics["rpc_length"] = rpc.get("length")
                if rpc.get("error"):
                    diagnostics["rpc_error"] = str(rpc["error"])[:120]
                rows = []
                if rpc.get("status") == 200 and rpc.get("text"):
                    rows = diag.parse_rpc_response(rpc["text"])
                if rows:
                    return diag.summarise(
                        "rpc", rows, _time.monotonic() - started, diagnostics)
                # (b) DOM fallback with Load more (max 3)
                load_more = 0
                for _ in range(diag.MAX_LOAD_MORE):
                    raw_rows = json.loads(await evaluate(diag.DOM_EXTRACT_JS) or "[]")
                    rows = diag.parse_dom_rows(
                        raw_rows, datetime.now(diag.VN_TZ))
                    oldest = rows[-1]["watched_at"] if rows else None
                    cutoff = (datetime.now(diag.VN_TZ)
                              .replace(hour=0, minute=0, second=0, microsecond=0))
                    from datetime import timedelta as _td
                    if oldest and oldest < (cutoff - _td(days=1)).isoformat():
                        break
                    clicked = await evaluate(diag.LOAD_MORE_JS)
                    if clicked != "clicked":
                        break
                    load_more += 1
                    await asyncio.sleep(2)
                else:
                    raw_rows = json.loads(await evaluate(diag.DOM_EXTRACT_JS) or "[]")
                    rows = diag.parse_dom_rows(raw_rows, datetime.now(diag.VN_TZ))
                diagnostics["load_more_clicks"] = load_more
                return diag.summarise(
                    "dom", rows, _time.monotonic() - started, diagnostics)
            finally:
                try:
                    await call("Page.navigate", {"url": HISTORY_URL})
                except Exception:  # noqa: BLE001 - best effort return
                    pass
                await ws.close()

    async def cancel_login(self) -> None:
        if self.mode is BrowserMode.LOGIN:
            async with self._lock:
                await self._stop_procs()
                self.mode = BrowserMode.IDLE

    # ---- REFRESH mode --------------------------------------------------
    async def refresh_cookies(self) -> int:
        """Headless profile load + cookie export. Raises NeedLogin if the
        profile session is dead / challenged."""
        if self.mode is not BrowserMode.IDLE:
            raise BrowserBusy(f"Browser busy: {self.mode.value}")
        async with self._lock:
            if self.mode is not BrowserMode.IDLE:
                raise BrowserBusy(f"Browser busy: {self.mode.value}")
            self.mode = BrowserMode.REFRESH
            try:
                await self._spawn(*self._chromium_args(headless=True))
                await self._cdp_ws_url()
                ws, call = await self._cdp_session()
                try:
                    await call("Page.enable")
                    await call("Page.navigate", {"url": HISTORY_URL})
                finally:
                    await ws.close()
                await asyncio.sleep(6)  # let redirects / cookie rotation settle
                url, title = await self._current_page_state()
                log.info("Refresh landed on %s (%s)", url, title)
                if self._looks_like_login(url, title):
                    raise NeedLogin("Profile session expired or challenged by Google")
                return await self._export_cookies_via_cdp()
            finally:
                await self._stop_procs()
                self.mode = BrowserMode.IDLE


def _host_path(url: str) -> str:
    from urllib.parse import urlparse
    p = urlparse(url or "")
    return f"{p.scheme}://{p.netloc}{p.path}" if p.netloc else ""
