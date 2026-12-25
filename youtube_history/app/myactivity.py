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
_CONTENT_WAIT_S = 15.0  # poll DOM until watch links appear (bounded)
_CONTENT_POLL_S = 1.0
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


_DATE_IN_TEXT_RES = [
    re.compile(r"\b(hôm nay|hôm qua|today|yesterday)\b", re.I),
    re.compile(r"\b\d{1,2}\s+(?:thg|tháng)\s+\d{1,2}(?:\s+năm)?[,\s]+\d{4}\b", re.I),
    re.compile(
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
        r"\d{1,2},?\s+\d{4}\b", re.I),
    re.compile(
        r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"[a-z]*\.?\s+\d{4}\b", re.I),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"),
]


def find_date_in_text(text: str, today: date) -> date | None:
    """Fallback: find a date pattern inside longer ancestor text.

    Used when the date is not in a heading element we recognised but
    appears somewhere in the card's surrounding text. Only the same
    formats parse_date_header covers; anything else stays None.
    """
    if not text:
        return None
    for pattern in _DATE_IN_TEXT_RES:
        m = pattern.search(str(text))
        if m:
            parsed = parse_date_header(m.group(0), today)
            if parsed is not None:
                return parsed
    return None


_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm|sa|ch)?", re.I)


def parse_time_text(text: str) -> dtime | None:
    """Watch time HH:MM in text; handles 24h, AM/PM and VI SA/CH.

    Card text can also contain a video duration ("5:03") before the
    watch time ("12:48 · Chi tiết"), so a match followed by a detail
    marker or carrying AM/PM/SA/CH wins over a bare first match.
    """
    if not text:
        return None
    text = str(text)
    candidates = []
    for m in _TIME_RE.finditer(text):
        hour, minute = int(m.group(1)), int(m.group(2))
        marker = (m.group(4) or "").lower()
        if marker in ("pm", "ch") and hour < 12:
            hour += 12
        elif marker in ("am", "sa") and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            continue
        tail = text[m.end():m.end() + 24].lower()
        score = 0
        if marker:
            score += 2
        if "chi tiết" in tail or "details" in tail or "·" in tail[:4]:
            score += 3
        candidates.append((score, dtime(hour, minute)))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0], reverse=True)
    return candidates[0][1]


_TITLE_PREFIXES = ("đã xem ", "watched ")


def clean_title(text: str) -> str:
    title = " ".join(str(text or "").split())
    lowered = title.lower()
    for prefix in _TITLE_PREFIXES:
        if lowered.startswith(prefix):
            return title[len(prefix):].strip()
    return title


DROP_REASONS = (
    "not_watch_link", "no_date_header", "unparseable_date",
    "no_time", "older_than_cutoff", "duplicate",
)


def analyze_raw(raw_rows, today: date, cutoff: datetime | None = None):
    """Filter/parse raw DOM rows; also count drops by reason.

    The first real run returned 0 rows with no clue which stage
    failed, so every dropped watch anchor is accounted for here and
    surfaced in the panel debug line. Watch anchors whose date
    cannot be associated are counted (no_date_header /
    unparseable_date) instead of vanishing silently.
    """
    rows: list[WatchRow] = []
    dropped = {reason: 0 for reason in DROP_REASONS}
    seen: set[tuple[str, datetime]] = set()
    for raw in raw_rows or []:
        if not isinstance(raw, dict):
            dropped["not_watch_link"] += 1
            continue
        video_id = video_id_from_url(str(raw.get("href", "")))
        if not video_id:
            dropped["not_watch_link"] += 1  # search row or non-video link
            continue
        header = str(raw.get("date_header", "") or "")
        day = parse_date_header(header, today)
        if day is None:
            day = find_date_in_text(str(raw.get("date_text", "") or ""), today)
        if day is None:
            dropped["unparseable_date" if header.strip() else "no_date_header"] += 1
            continue
        tod = parse_time_text(str(raw.get("time_text", "")))
        if tod is None:
            dropped["no_time"] += 1
            continue
        watched_at = datetime.combine(day, tod)
        if cutoff is not None and watched_at < cutoff:
            dropped["older_than_cutoff"] += 1
        key = (video_id, watched_at)
        if key in seen:
            dropped["duplicate"] += 1  # same card re-read after scrolling
            continue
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
    return rows, dropped


def rows_from_raw(raw_rows, today: date) -> list[WatchRow]:
    """Filter/parse raw DOM rows into watch rows (searches dropped)."""
    return analyze_raw(raw_rows, today)[0]


def sanitize_url(url: str) -> str:
    """Scheme+host+path only: debug output must never carry query
    strings (they can contain session-ish tokens)."""
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return ""
    if not parsed.hostname:
        return (parsed.path or "")[:120]
    return f"{parsed.scheme}://{parsed.hostname}{parsed.path}"[:160]


def build_debug(payload: dict, dropped: dict) -> dict:
    """Compact, token-free diagnostics for the panel debug line."""
    payload = payload or {}
    headings = payload.get("headings") or []
    return {
        "url": sanitize_url(str(payload.get("url", ""))),
        "page_title": str(payload.get("title", ""))[:80],
        "total_anchors": int(payload.get("total_anchors") or 0),
        "watch_links": int(payload.get("watch_links") or 0),
        "heading_count": int(payload.get("heading_count") or len(headings)),
        "headings": [str(h)[:60] for h in headings[:5]],
        "body_text_length": int(payload.get("body_text_length") or 0),
        "consent_present": bool(payload.get("consent_present")),
        "dropped": {r: int(dropped.get(r, 0)) for r in DROP_REASONS},
    }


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
_WATCH_LINK_JS = r"""
  const isWatchHref = href => {
    try {
      const u = new URL(href);
      const host = u.hostname.toLowerCase();
      if (host === 'youtu.be') return u.pathname.length > 1;
      if (!host.endsWith('youtube.com')) return false;
      return u.pathname === '/watch' ||
        u.pathname.startsWith('/shorts/') ||
        u.pathname.startsWith('/live/');
    } catch (e) { return false; }
  };
"""

_PROBE_JS = r"""
JSON.stringify((() => {
""" + _WATCH_LINK_JS + r"""
  let watch = 0;
  document.querySelectorAll('a[href]').forEach(a => {
    if (isWatchHref(a.href)) watch++;
  });
  return {
    url: location.href,
    title: document.title,
    watch_links: watch,
    has_password: !!document.querySelector('input[type="password"]'),
    has_captcha: !!document.querySelector(
      'iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha'),
  };
})())
"""

_EXTRACT_JS = r"""
JSON.stringify((() => {
""" + _WATCH_LINK_JS + r"""
  const headerRe = /(hôm nay|hôm qua|today|yesterday|thg\s+\d|tháng\s+\d|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}|\d{1,2}\/\d{1,2}\/\d{4})/i;
  // Date headers may not be heading tags on the real page: accept any
  // short leaf-ish element whose whole text looks like a date and
  // which contains no watch link.
  const headers = [];
  const seenHeaderEls = new Set();
  document.querySelectorAll(
      'h1,h2,h3,h4,[role="heading"],div,span,p').forEach(el => {
    if (seenHeaderEls.has(el)) return;
    const text = (el.innerText || '').trim().replace(/\s+/g, ' ');
    if (!text || text.length > 60 || !headerRe.test(text)) return;
    if (el.querySelector('a[href]')) return;
    // Prefer the outermost short element; skip if an ancestor was taken.
    for (const h of headers) if (h.el.contains(el)) return;
    seenHeaderEls.add(el);
    headers.push({el, text});
  });
  function dateHeaderFor(node) {
    let best = '';
    for (const h of headers) {
      const pos = h.el.compareDocumentPosition(node);
      if (pos & Node.DOCUMENT_POSITION_FOLLOWING) best = h.text;
    }
    return best;
  }
  const dateSnippetRe = /(hôm nay|hôm qua|today|yesterday|\d{1,2}\s+(thg|tháng)\s+\d{1,2}([,\s]+năm)?[,\s]+\d{4}|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}\/\d{1,2}\/\d{4})/i;
  const rows = [];
  let totalAnchors = 0, watchLinks = 0;
  document.querySelectorAll('a[href]').forEach(a => {
    totalAnchors++;
    if (!isWatchHref(a.href) &&
        !a.href.includes('/results')) return;
    if (isWatchHref(a.href)) watchLinks++;
    let card = a, timeText = '', channel = '', dateText = '';
    for (let depth = 0; depth < 12 && card; depth++) {
      const text = card.innerText || '';
      if (text.length < 2500) {
        if (!timeText) {
          // Prefer "HH:MM · Chi tiết/Details" over a duration "5:03".
          const detailed = text.match(
            /\d{1,2}:\d{2}\s*(am|pm|sa|ch)?\s*[·•]\s*(chi tiết|details)/i);
          const marked = text.match(/\d{1,2}:\d{2}\s*(am|pm|sa|ch)\b/i);
          const any = text.match(/\d{1,2}:\d{2}/);
          const m = detailed || marked || any;
          if (m) timeText = m[0];
        }
        if (!dateText) {
          const dm = text.match(dateSnippetRe);
          if (dm) dateText = dm[0];
        }
        if (!channel) {
          const ch = card.querySelector('a[href*="/channel/"], a[href*="/@"]');
          if (ch) channel = (ch.innerText || '').trim();
        }
        if (timeText && dateText && channel) break;
      }
      card = card.parentElement;
    }
    rows.push({
      href: a.href,
      title: (a.innerText || a.textContent || '').trim(),
      channel: channel,
      date_header: dateHeaderFor(a),
      date_text: dateText,
      time_text: timeText,
    });
  });
  const bodyText = document.body ? (document.body.innerText || '') : '';
  const consentPresent = !!document.querySelector(
      '[aria-label*="consent" i], [aria-label*="đồng ý" i], form[action*="consent"]') ||
    /(trước khi tiếp tục|before you continue|accept all|chấp nhận tất cả)/i
      .test(bodyText.slice(0, 4000));
  return {
    url: location.href,
    title: document.title,
    has_password: !!document.querySelector('input[type="password"]'),
    has_captcha: !!document.querySelector(
      'iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha'),
    total_anchors: totalAnchors,
    watch_links: watchLinks,
    heading_count: headers.length,
    headings: headers.slice(0, 5).map(h => h.text),
    body_text_length: bodyText.length,
    consent_present: consentPresent,
    rows: rows.slice(0, 1000),
  };
})())
"""

_SCROLL_JS = r"""
JSON.stringify((() => {
  const before = document.documentElement.scrollHeight;
  window.scrollTo(0, document.body ? document.body.scrollHeight : before);
  // My Activity may scroll an inner container instead of the window.
  let best = null, bestArea = 0;
  document.querySelectorAll('div,main,section').forEach(el => {
    if (el.scrollHeight > el.clientHeight + 200) {
      const area = el.clientWidth * el.clientHeight;
      if (area > bestArea) { bestArea = area; best = el; }
    }
  });
  let scrolledElement = false;
  if (best) { best.scrollTop = best.scrollHeight; scrolledElement = true; }
  return {window_height: before, scrolled_element: scrolledElement};
})())
"""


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

    async def _wait_for_content(self, call) -> dict:
        """Poll the DOM until watch links appear (bounded), instead of
        a fixed sleep that may extract before the page renders.
        Returns the last probe payload (also used for challenge
        detection before any extraction)."""
        deadline = time.monotonic() + _CONTENT_WAIT_S
        probe: dict = {}
        while True:
            probe = json.loads(await _evaluate(call, _PROBE_JS) or "{}")
            if detect_challenge(probe.get("url", ""), probe.get("title", ""), probe):
                return probe
            if int(probe.get("watch_links") or 0) > 0:
                return probe
            if time.monotonic() >= deadline:
                return probe
            await asyncio.sleep(_CONTENT_POLL_S)

    async def _extract(self, call, today: date, cutoff: datetime) -> dict:
        probe = await self._wait_for_content(call)
        rows: list[WatchRow] = []
        dropped = {reason: 0 for reason in DROP_REASONS}
        payload: dict = {}
        scroll_steps = 0
        stale_rounds = 0
        while True:
            if scroll_steps == 0 and detect_challenge(
                probe.get("url", ""), probe.get("title", ""), probe
            ):
                payload = probe
            else:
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
                    "debug": build_debug(payload, dropped),
                }
            merged, dropped = analyze_raw(payload.get("rows", []), today, cutoff)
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
            "debug": build_debug(payload, dropped),
        }
