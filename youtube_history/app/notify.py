"""HA notifications/events via the Supervisor API proxy.

All functions are best-effort and never raise: a failed notification must
not crash the add-on or fail a poll.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)

NOTIFICATION_ID = "youtube_history_need_login"
SENSITIVE_EVENT = "youtube_history_sensitive_clip"
CLIP_EVENT = "youtube_history_clip"
SESSION_EVENT = "youtube_history_session"


def _post(path: str, payload: dict) -> bool:
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        log.warning("SUPERVISOR_TOKEN not set; cannot call HA API %s", path)
        return False
    req = urllib.request.Request(
        f"http://supervisor/core/api/{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            log.info("HA API %s -> HTTP %s", path, resp.status)
            return 200 <= resp.status < 300
    except Exception as exc:  # noqa: BLE001
        log.warning("HA API %s failed: %s", path, exc)
        return False


def notify_need_login() -> bool:
    """Create one persistent notification. Best-effort; never raises."""
    return _post(
        "services/persistent_notification/create",
        {
            "title": "YouTube History: cần đăng nhập lại / re-login required",
            "message": (
                "Phiên đăng nhập YouTube của add-on đã hết hạn. "
                "Mở panel YouTube History trong Home Assistant, bấm "
                "“Đăng nhập / Làm mới phiên” để đăng nhập lại.\n"
                "The add-on's YouTube login session has expired. "
                "Open the YouTube History panel in Home Assistant and "
                "click “Log in / Refresh session” to log in again."
            ),
            "notification_id": NOTIFICATION_ID,
        },
    )


def fire_clip_event(data: dict) -> bool:
    return _post(f"events/{CLIP_EVENT}", data)


def fire_session_event(data: dict) -> bool:
    return _post(f"events/{SESSION_EVENT}", data)


def alert_sensitive_clip(data: dict, send_event: bool = True,
                         send_notification: bool = True) -> bool:
    """Fire HA event + persistent notification for a sensitive clip.

    `data` keys: video_id, title, channel, url, keyword, seen_at.
    Returns True if the event was delivered.
    """
    event_ok = _post(f"events/{SENSITIVE_EVENT}", data) if send_event else False
    channel = data.get("channel") or ""
    keyword = data.get("keyword", "")
    message = (
        f"Clip vừa được mở khớp từ khoá nhạy cảm “{keyword}” "
        f"/ A newly opened clip matched the sensitive keyword “{keyword}”:\n"
        f"{data.get('title', '')}"
        + (f" — kênh/channel: {channel}" if channel else "")
        + f"\n{data.get('url', '')}"
    )
    if send_notification:
        _post(
            "services/persistent_notification/create",
            {
                "title": "YouTube History: clip nhạy cảm vừa được mở / sensitive clip opened",
                "message": message,
                "notification_id": f"youtube_history_sensitive_{data.get('video_id', '')}",
            },
        )
    return event_ok
