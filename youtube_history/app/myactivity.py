"""EXPERIMENTAL spike: extract watch rows from Google My Activity.

Diagnostic only. This module does NOT write to the statistics DB and
does not change polling. It exists to answer, on the user's real HAOS:
can the add-on's logged-in Chromium profile open
https://myactivity.google.com/product/youtube and read watch rows
(video id + exact watch time to the minute) without Google
challenging the session?

Gentleness rules (the login session is the add-on's lifeline):
- Manual trigger only, one attempt, no retries.
- Cooldown between manual runs (default 10 minutes).
- Hard overall timeout, capped scroll steps and extracted rows.
- Stops scrolling once rows older than the cutoff appear
  (spike cutoff: start of yesterday, local time).
- Login/challenge/reauth page detected -> abort immediately,
  never interact with it.
- Runs through BrowserManager's state machine, so it can never
  overlap the headed login browser or headless cookie refresh.

The DOM structure of My Activity is the big unknown: extraction is
deliberately generic (watch links + nearest preceding date header +
time text in the surrounding card) rather than tied to Google's
obfuscated class names. Whether that works on the real page is
exactly what the spike is meant to find out.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
from urllib.parse import parse_qs, urlparse

from .browser import BrowserBusy, BrowserManager

log = logging.getLogger(__name__)

MYACTIVITY_URL = "https://myactivity.google.com/product/youtube"
OVERALL_TIMEOUT_S = 90.0
MAX_SCROLL_STEPS = 10
MAX_ROWS = 500
COOLDOWN_S = 600.0
_INITIAL_WAIT_S = 5.0
_SCROLL_WAIT_S = 2.5


# ----------------------------------------------------------------------
# Pure parsing / filtering (unit-tested)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class WatchRow:
    video_id: str
    title: str
    channel: str
    watched_at: datetime  # naive local wall-clock, minute precision


_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,}$")


def video_id_from_url(url: str) -> str | None:
    """Video id from a YouTube watch/shorts URL, else None.

    Search rows link to /results?search_query=... and have no video
    id, so link shape alone filters them out (language-tolerant).
    """
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if host.endswith("youtube.com"):
        if parsed.path == "/watch":
            values = parse_qs(parsed.query).get("v") or []
            if values and _VIDEO_ID_RE.match(values[0]):
                return values[0]
            return None
        for prefix in ("/shorts/", "/live/"):
            if parsed.path.startswith(prefix):
                candidate = parsed.path[len(prefix):].split("/")[0]
                if _VIDEO_ID_RE.match(candidate):
                    return candidate
        return None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
        if _VIDEO_ID_RE.match(candidate):
            return candidate
    return None


_VI_MONTHS = {f"thg {m}": m for m in range(1, 13)}
_VI_MONTHS.update({f"tháng {m}": m for m in range(1, 13)})
_EN_MONTHS = {
    name: i + 1
    for i, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun",
         "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
_EN_MONTHS.update({
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
})


def parse_date_header(text: str, today: date) -> date | None:
    """Parse a My Activity date-group header (VI or EN).

    Covered: "Hôm nay"/"Today", "Hôm qua"/"Yesterday" (optionally
    with a weekday prefix), "25 thg 12, 2026", "25 tháng 12 năm
    2026", "Dec 25, 2026", "December 25, 2026", "25 Dec 2026",
    "25/12/2026". Anything else returns None (row is then dropped,
    never guessed).
    """
    if not text:
        return None
    cleaned = " ".join(str(text).strip().lower().split())
    # Drop a leading weekday ("thứ năm, ..." / "thursday, ...").
    if "," in cleaned:
        head, _, rest = cleaned.partition(",")
        if not any(ch.isdigit() for ch in head):
            cleaned = rest.strip()
    if cleaned in ("hôm nay", "today"):
        return today
    if cleaned in ("hôm qua", "yesterday"):
        return today - timedelta(days=1)
    # Vietnamese: 25 thg 12, 2026 / 25 tháng 12 năm 2026
    m = re.fullmatch(r"(\d{1,2})\s+(thg|tháng)\s+(\d{1,2})(?:\s+năm)?[,\s]+(\d{4})", cleaned)
    if m:
        return _safe_date(int(m.group(4)), int(m.group(3)), int(m.group(1)))
    # English: Dec 25, 2026 / December 25 2026
    m = re.fullmatch(r"([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", cleaned)
    if m and m.group(1) in _EN_MONTHS:
        return _safe_date(int(m.group(3)), _EN_MONTHS[m.group(1)], int(m.group(2)))
    # English: 25 Dec 2026
    m = re.fullmatch(r"(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})", cleaned)
    if m and m.group(2) in _EN_MONTHS:
        return _safe_date(int(m.group(3)), _EN_MONTHS[m.group(2)], int(m.group(1)))
    # Numeric d/m/Y (Vietnamese convention)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", cleaned)
    if m:
        return _safe_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm|sa|ch)?", re.I)


def parse_time_text(text: str) -> dtime | None:
    """First HH:MM in text; handles 24h, AM/PM and VI SA/CH markers."""
    if not text:
        return None
    m = _TIME_RE.search(str(text))
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    marker = (m.group(4) or "").lower()
    if marker in ("pm", "ch") and hour < 12:
        hour += 12
    elif marker in ("am", "sa") and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return dtime(hour, minute)


_TITLE_PREFIXES = ("đã xem ", "watched ")


def clean_title(text: str) -> str:
    title = " ".join(str(text or "").split())
    lowered = title.lower()
    for prefix in _TITLE_PREFIXES:
        if lowered.startswith(prefix):
            return title[len(prefix):].strip()
    return title


def rows_from_raw(raw_rows, today: date) -> list[WatchRow]:
    """Filter/parse raw DOM rows into watch rows (searches dropped)."""
    rows: list[WatchRow] = []
    seen: set[tuple[str, datetime]] = set()
    for raw in raw_rows or []:
        if not isinstance(raw, dict):
            continue
        video_id = video_id_from_url(str(raw.get("href", "")))
        if not video_id:
            continue  # search row or non-video link
        day = parse_date_header(str(raw.get("date_header", "")), today)
        tod = parse_time_text(str(raw.get("time_text", "")))
        if day is None or tod is None:
            continue
        watched_at = datetime.combine(day, tod)
        key = (video_id, watched_at)
        if key in seen:
            continue  # same card re-read after scrolling
        seen.add(key)
        rows.append(
            WatchRow(
                video_id=video_id,
                title=clean_title(str(raw.get("title", ""))),
                channel=" ".join(str(raw.get("channel", "")).split()),
                watched_at=watched_at,
            )
        )
    rows.sort(key=lambda r: r.watched_at, reverse=True)
    return rows


def reached_cutoff(rows: list[WatchRow], cutoff: datetime) -> bool:
    """True once any extracted row is older than the cutoff: rows are
    newest-first, so everything further down is older still."""
    return any(r.watched_at < cutoff for r in rows)


def filter_since(rows: list[WatchRow], cutoff: datetime) -> list[WatchRow]:
    return [r for r in rows if r.watched_at >= cutoff][:MAX_ROWS]


def detect_challenge(url: str, title: str, flags: dict | None) -> bool:
    """Login / reauth / captcha page? Abort, never interact."""
    url_l, title_l = (url or "").lower(), (title or "").lower()
    if "accounts.google.com" in url_l or "/signin" in url_l:
        return True
    if "sign in" in title_l or "đăng nhập" in title_l:
        return True
    flags = flags or {}
    return bool(flags.get("has_password") or flags.get("has_captcha"))


class Cooldown:
    """Refuse manual runs more often than every `seconds`."""

    def __init__(self, seconds: float = COOLDOWN_S):
        self.seconds = seconds
        self._last_run: float | None = None

    def check(self, now: float | None = None) -> float:
        """Seconds to wait before another run is allowed (0 = allowed)."""
        now = time.monotonic() if now is None else now
        if self._last_run is None:
            return 0.0
        remaining = self.seconds - (now - self._last_run)
        return max(0.0, remaining)

    def mark(self, now: float | None = None) -> None:
        self._last_run = time.monotonic() if now is None else now


# ----------------------------------------------------------------------
# DOM extraction script (generic; real structure unverified)
# ----------------------------------------------------------------------
_EXTRACT_JS = r"""
JSON.stringify((() => {
  const timeRe = /\d{1,2}:\d{2}/;
  const headerRe = /(hôm nay|hôm qua|today|yesterday|thg\s+\d|tháng\s+\d|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|\d{1,2}\/\d{1,2}\/\d{4})/i;
  const headers = [];
  document.querySelectorAll('h1,h2,h3,h4,[role="heading"]').forEach(el => {
    const text = (el.innerText || '').trim();
    if (text && text.length < 80 && headerRe.test(text)) headers.push({el, text});
  });
  function dateHeaderFor(node) {
    let best = '';
    for (const h of headers) {
      const pos = h.el.compareDocumentPosition(node);
      if (pos & Node.DOCUMENT_POSITION_FOLLOWING) best = h.text;
      else break;
    }
    return best;
  }
  const rows = [];
  const anchors = document.querySelectorAll(
    'a[href*="youtube.com/watch"], a[href*="youtu.be/"], a[href*="/shorts/"], a[href*="/results"]');
  anchors.forEach(a => {
    let card = a, timeText = '', channel = '';
    for (let depth = 0; depth < 8 && card; depth++) {
      const text = card.innerText || '';
      const m = text.match(timeRe);
      if (m && text.length < 800) {
        timeText = m[0];
        const ch = card.querySelector('a[href*="/channel/"], a[href*="/@"]');
        if (ch) channel = (ch.innerText || '').trim();
        break;
      }
      card = card.parentElement;
    }
    rows.push({
      href: a.href,
      title: (a.innerText || a.textContent || '').trim(),
      channel: channel,
      date_header: dateHeaderFor(a),
      time_text: timeText,
    });
  });
  return {
    url: location.href,
    title: document.title,
    has_password: !!document.querySelector('input[type="password"]'),
    has_captcha: !!document.querySelector(
      'iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha'),
    rows: rows.slice(0, 1000),
  };
})())
"""

_SCROLL_JS = "window.scrollTo(0, document.body.scrollHeight); 'scrolled'"


async def _evaluate(call, expression: str):
    result = await call(
        "Runtime.evaluate", {"expression": expression, "returnByValue": True}
    )
    if result.get("exceptionDetails"):
        raise RuntimeError(f"JS evaluation failed: {result['exceptionDetails']}")
    return result.get("result", {}).get("value")


class MyActivityExtractor:
    """Manual, diagnostic-only extraction. Writes nothing anywhere."""

    def __init__(self, browser: BrowserManager, now_fn):
        self.browser = browser
        self.now_fn = now_fn  # aware local datetime (Store.now)
        self.cooldown = Cooldown()

    async def run(self) -> dict:
        wait = self.cooldown.check()
        if wait > 0:
            return {
                "status": "cooldown",
                "detail": (
                    f"Chờ thêm {int(wait // 60) + 1} phút nữa mới chạy lại "
                    "được (giới hạn bảo vệ phiên đăng nhập). / "
                    f"Wait about {int(wait // 60) + 1} more minute(s) "
                    "before running again (session-protection cooldown)."
                ),
                "retry_after_seconds": int(wait) + 1,
            }
        self.cooldown.mark()
        started = time.monotonic()
        now_local = self.now_fn()
        today = now_local.date()
        cutoff = datetime.combine(today - timedelta(days=1), dtime.min)
        try:
            result = await asyncio.wait_for(
                self.browser.with_headless_page(
                    MYACTIVITY_URL, lambda call: self._extract(call, today, cutoff)
                ),
                timeout=OVERALL_TIMEOUT_S,
            )
        except BrowserBusy as exc:
            return {"status": "busy", "detail": str(exc),
                    "duration_seconds": round(time.monotonic() - started, 1)}
        except asyncio.TimeoutError:
            result = {"status": "error",
                      "detail": f"Quá thời gian {int(OVERALL_TIMEOUT_S)} giây / timed out"}
        except Exception as exc:  # noqa: BLE001 - diagnostic, report plainly
            log.exception("My Activity spike failed")
            result = {"status": "error", "detail": str(exc)}
        result["duration_seconds"] = round(time.monotonic() - started, 1)
        result["cutoff"] = cutoff.isoformat()
        log.info(
            "My Activity spike: status=%s rows=%s duration=%.1fs detail=%s",
            result.get("status"), result.get("rows_count"),
            result["duration_seconds"], result.get("detail", ""),
        )
        return result

    async def _extract(self, call, today: date, cutoff: datetime) -> dict:
        await asyncio.sleep(_INITIAL_WAIT_S)
        rows: list[WatchRow] = []
        scroll_steps = 0
        stale_rounds = 0
        while True:
            payload = json.loads(await _evaluate(call, _EXTRACT_JS) or "{}")
            if detect_challenge(payload.get("url", ""), payload.get("title", ""), payload):
                return {
                    "status": "challenge_detected",
                    "detail": (
                        "Google đưa tới trang đăng nhập/xác minh, đã dừng ngay, "
                        "không tương tác. / Google showed a login/verification "
                        "page; aborted immediately without interacting."
                    ),
                    "rows_count": 0, "sample": [], "scroll_steps": scroll_steps,
                }
            merged = rows_from_raw(payload.get("rows", []), today)
            if len(merged) > len(rows):
                rows = merged
                stale_rounds = 0
            else:
                stale_rounds += 1
            if reached_cutoff(rows, cutoff) or len(rows) >= MAX_ROWS:
                break
            if scroll_steps >= MAX_SCROLL_STEPS or stale_rounds >= 2:
                break
            await _evaluate(call, _SCROLL_JS)
            scroll_steps += 1
            await asyncio.sleep(_SCROLL_WAIT_S)
        kept = filter_since(rows, cutoff)
        return {
            "status": "ok",
            "rows_count": len(kept),
            "rows_before_cutoff_filter": len(rows),
            "scroll_steps": scroll_steps,
            "newest": kept[0].watched_at.isoformat() if kept else None,
            "oldest": kept[-1].watched_at.isoformat() if kept else None,
            "sample": [
                {
                    "watched_at": r.watched_at.isoformat(),
                    "title": r.title,
                    "channel": r.channel,
                    "video_id": r.video_id,
                }
                for r in kept[:5]
            ],
        }
