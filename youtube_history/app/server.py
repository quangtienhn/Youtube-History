"""Ingress web server: Vietnamese dashboard + noVNC reverse proxy.

All URLs in the UI are relative so the HA ingress path prefix works.
The noVNC/websockify backend binds 127.0.0.1 only; this server proxies
/novnc/* (HTTP + websocket) to it, so HA ingress auth is the gate.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import time
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web

from .browser import NOVNC_PORT, BrowserBusy, BrowserManager, NeedLogin
from .config import Config
from .myactivity_diag import TIMEOUT_SECONDS, CooldownError, DiagnosticGate
from .poller import Poller
from .store import STATE_UNKNOWN, Store

log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"


def build_app(cfg: Config, store: Store, browser: BrowserManager, poller: Poller) -> web.Application:
    app = web.Application()
    app["cfg"] = cfg
    app["store"] = store
    app["browser"] = browser
    app["poller"] = poller

    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_get("/api/status", api_status)
    app.router.add_get("/api/clips", api_clips)
    app.router.add_get("/api/export", api_export)
    app.router.add_post("/api/poll", api_poll)
    app.router.add_get("/api/cleanup/preview", api_cleanup_preview)
    app.router.add_post("/api/cleanup", api_cleanup)
    app.router.add_post("/api/login/start", api_login_start)
    app.router.add_post("/api/login/finish", api_login_finish)
    app.router.add_post("/api/login/cancel", api_login_cancel)
    app.router.add_post("/api/myactivity/diag", api_myactivity_diag)
    app["diag_gate"] = DiagnosticGate()
    app.router.add_route("*", "/novnc/{path:.*}", novnc_proxy)
    return app


async def index(request: web.Request) -> web.Response:
    return web.FileResponse(STATIC_DIR / "index.html")


async def health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True})


async def api_status(request: web.Request) -> web.Response:
    store: Store = request.app["store"]
    browser: BrowserManager = request.app["browser"]
    poller: Poller = request.app["poller"]
    cfg: Config = request.app["cfg"]
    return web.json_response(
        {
            "session_state": store.get_state("session_state", STATE_UNKNOWN),
            "session_detail": store.get_state("session_detail", ""),
            "browser_mode": browser.mode.value,
            "last_poll_at": store.get_state("last_poll_at", ""),
            "last_poll": store.last_poll(),
            "last_result": poller.last_result,
            "last_snapshot_debug": store.get_snapshot_debug(),
            "today": store.now().strftime("%Y-%m-%d"),
            "today_count": store.today_count(),
            "poll_minutes": cfg.poll_minutes,
            **poller.schedule_status(),
            "history_depth": cfg.history_depth,
            "dates": store.recent_dates(),
            "keyword_counts": store.keyword_counts(),
            "session_health": _session_health(cfg, store),
        }
    )


def _session_health(cfg: Config, store: Store) -> dict:
    health = store.poll_health()
    try:
        cookie_age = max(0, int(time.time() - cfg.cookies_file.stat().st_mtime))
    except OSError:
        cookie_age = None
    refresh = None
    raw = store.get_state("last_cookie_refresh", "")
    if raw:
        try:
            refresh = json.loads(raw)
        except ValueError:
            refresh = None
    return {
        **health,
        "history_depth": cfg.history_depth,
        "cookie_age_seconds": cookie_age,
        "last_cookie_refresh": refresh,
    }


def _valid_date(value: str) -> bool:
    parts = value.split("-")
    return len(parts) == 3 and all(p.isdigit() for p in parts) and len(value) == 10


async def api_clips(request: web.Request) -> web.Response:
    store: Store = request.app["store"]
    date = request.query.get("date") or store.now().strftime("%Y-%m-%d")
    if not _valid_date(date):
        return web.json_response({"error": "date must be YYYY-MM-DD"}, status=400)
    alerts_only = request.query.get("alerts") in ("1", "true")
    return web.json_response({"date": date,
                              "clips": store.clips_for_date(date, alerts_only)})


async def api_export(request: web.Request) -> web.Response:
    store: Store = request.app["store"]
    date = request.query.get("date") or store.now().strftime("%Y-%m-%d")
    fmt = request.query.get("format", "csv")
    if not _valid_date(date):
        return web.json_response({"error": "date must be YYYY-MM-DD"}, status=400)
    clips = store.clips_for_date(date)
    if fmt == "json":
        return web.Response(
            text=json.dumps({"date": date, "clips": clips}, ensure_ascii=False, indent=2),
            content_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="youtube-{date}.json"'},
        )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["first_seen_at", "title", "channel", "url", "video_id", "matched_keyword"])
    for c in clips:
        writer.writerow([c["first_seen_at"], c["title"], c["channel"], c["url"], c["video_id"], c.get("matched_keyword", "")])
    return web.Response(
        text=buf.getvalue(),
        content_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="youtube-{date}.csv"'},
    )


async def api_poll(request: web.Request) -> web.Response:
    poller: Poller = request.app["poller"]
    result = await poller.poll_once("manual")
    return web.json_response(result)


async def api_cleanup_preview(request: web.Request) -> web.Response:
    store: Store = request.app["store"]
    batch = store.largest_batch_today()
    return web.json_response({"batch": batch})


async def api_cleanup(request: web.Request) -> web.Response:
    store: Store = request.app["store"]
    result = store.delete_largest_batch_today()
    if result["deleted"]:
        log.warning("Cleaned abnormal batch: %d events at %s",
                    result["deleted"], result.get("minute"))
    return web.json_response(result)


async def api_login_start(request: web.Request) -> web.Response:
    browser: BrowserManager = request.app["browser"]
    try:
        await browser.start_login()
    except BrowserBusy as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001
        log.exception("start_login failed")
        return web.json_response({"error": f"Không mở được trình duyệt đăng nhập / could not open the login browser: {exc}"}, status=500)
    return web.json_response({"status": "login_started"})


async def api_login_finish(request: web.Request) -> web.Response:
    browser: BrowserManager = request.app["browser"]
    poller: Poller = request.app["poller"]
    try:
        count = await browser.finish_login()
    except NeedLogin as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except BrowserBusy as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001
        log.exception("finish_login failed")
        return web.json_response({"error": f"Lỗi khi kết thúc đăng nhập / error finishing login: {exc}"}, status=500)
    result = await poller.poll_once("after_login")
    return web.json_response({"status": "ok", "cookies": count, "poll": result})


async def api_login_cancel(request: web.Request) -> web.Response:
    browser: BrowserManager = request.app["browser"]
    await browser.cancel_login()
    return web.json_response({"status": "cancelled"})


async def api_myactivity_diag(request: web.Request) -> web.Response:
    """Experimental diagnostic only: no DB writes, one attempt per
    cooldown, requires the live manual-login browser."""
    import asyncio

    browser: BrowserManager = request.app["browser"]
    gate: DiagnosticGate = request.app["diag_gate"]
    if browser.mode.value != "login":
        return web.json_response(
            {"error": "Trình duyệt đăng nhập chưa chạy. Bấm “Đăng nhập / Làm mới phiên”, đăng nhập tay trước. / The login browser is not running. Click “Log in / Refresh session” and sign in manually first."},
            status=409)
    try:
        gate.check_and_mark()
    except CooldownError as exc:
        return web.json_response(
            {"error": f"Chờ {exc.retry_after} giây nữa mới thử lại được (mỗi lần thử cách nhau 10 phút). / Wait {exc.retry_after}s before retrying (one attempt per 10 minutes).",
             "retry_after": exc.retry_after},
            status=429)
    try:
        result = await asyncio.wait_for(
            browser.run_myactivity_diag(), timeout=TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return web.json_response(
            {"status": "timeout", "method": None, "rows": 0, "samples": []})
    except BrowserBusy as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except Exception as exc:  # noqa: BLE001
        log.exception("myactivity diag failed")
        return web.json_response(
            {"error": f"Lỗi chẩn đoán / diagnostic error: {exc}"}, status=500)
    log.info("My Activity diag: status=%s method=%s rows=%s",
             result.get("status"), result.get("method"), result.get("rows"))
    return web.json_response(result)


async def novnc_proxy(request: web.Request) -> web.StreamResponse:
    """Reverse-proxy HTTP and websocket traffic to websockify/noVNC."""
    path = request.match_info.get("path", "")
    target = f"http://127.0.0.1:{NOVNC_PORT}/{path}"
    if request.query_string:
        target += f"?{request.query_string}"

    if request.headers.get("Upgrade", "").lower() == "websocket":
        ws_server = web.WebSocketResponse()
        await ws_server.prepare(request)
        async with ClientSession() as session:
            try:
                async with session.ws_connect(
                    target.replace("http://", "ws://", 1),
                    protocols=request.headers.getall("Sec-WebSocket-Protocol", []),
                ) as ws_client:
                    async def _forward(src, dst):
                        async for msg in src:
                            if msg.type == WSMsgType.BINARY:
                                await dst.send_bytes(msg.data)
                            elif msg.type == WSMsgType.TEXT:
                                await dst.send_str(msg.data)
                            elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                                break

                    import asyncio

                    await asyncio.gather(
                        _forward(ws_server, ws_client),
                        _forward(ws_client, ws_server),
                        return_exceptions=True,
                    )
            except Exception as exc:  # noqa: BLE001
                log.warning("noVNC websocket proxy error: %s", exc)
        return ws_server

    async with ClientSession() as session:
        try:
            async with session.request(request.method, target) as resp:
                body = await resp.read()
                headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")
                }
                return web.Response(body=body, status=resp.status, headers=headers)
        except Exception as exc:  # noqa: BLE001
            log.warning("noVNC HTTP proxy error: %s", exc)
            return web.Response(
                text="Trình duyệt đăng nhập chưa chạy. Bấm “Đăng nhập / Làm mới phiên” trước. / The login browser is not running. Click “Log in / Refresh session” first.",
                status=502,
            )
