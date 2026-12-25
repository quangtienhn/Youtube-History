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
- Hard overall timeout, capped "Load more" clicks and rows.
- Stops paging once rows older than the cutoff appear
  (spike cutoff: start of yesterday, local time).
- Login/challenge/reauth page detected -> abort immediately,
  never interact with it.
- Runs through BrowserManager's state machine, so it can never
  overlap the headed login browser or headless cookie refresh.
- Runs headed on a private Xvfb display (no VNC), YouTube history
  FIRST, then My Activity in the same live session — mirroring the
  manual login flow. Verified 2026-12-25: headless extraction got
  the "Welcome to My Activity" shell (0 links, 270 chars), headed
  extraction navigating straight to My Activity STILL got the
  shell, while the headed login browser (YouTube first, user
  navigates to My Activity afterwards) renders the full list.
  Exported poll cookies also died after extraction runs, so
  shutdown is graceful (CDP Browser.close) to flush the profile.
  No UA spoofing/stealth.

DOM structure verified on the user's real logged-in page
(2026-12-25): rows are [role=listitem] cards in one flat list;
date groups are h2 headers ("Hôm nay", "9 tháng 12" — no year);
each watch card has a title anchor and a thumbnail/play anchor
with the same watch href, an optional channel anchor, and a
"HH:MM •" time before a Details button. Window scroll does NOT
append rows; an explicit "Tải thêm"/"Load more" button loads the
next batch of ~100 listitems. Direct navigation to My Activity
(headless AND headed) landed on the "Welcome to My Activity"
shell at myactivity.google.com/ (0 rows) even after the user
signed in headed and saw the full list there; the shell state is
detected explicitly as `not_signed_in` instead of "OK: 0 rows",
and a dead profile session (YouTube-first landing on a login
page) as `session_dead`.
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

from .autologin import SIGNIN_URL, STOP_MESSAGES, STOP_STATES, classify_login_page, totp_code
from .browser import HISTORY_URL, BrowserBusy, BrowserManager
from .cookies import parse_netscape_cookies

log = logging.getLogger(__name__)

# pli=1: persistent-login param Google itself appended on the
# headed URL that rendered the full list (verified 2026-12-25).
MYACTIVITY_URL = "https://myactivity.google.com/product/youtube?pli=1"
OVERALL_TIMEOUT_S = 90.0
MAX_LOAD_MORE_CLICKS = 3
MAX_ROWS = 500
COOLDOWN_S = 600.0
_CONTENT_WAIT_S = 15.0  # poll DOM until listitems appear (bounded)
_CONTENT_POLL_S = 1.0
_LOAD_MORE_WAIT_S = 10.0  # wait for listitem count to grow after a click
# YouTube-first warmup: mirror the manual flow (login browser opens
# YouTube history, user navigates to My Activity in the live
# session) so SSO/cookie rotation settles before My Activity.
WARMUP_URL = HISTORY_URL
WARMUP_SETTLE_S = 4.0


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
    "25/12/2026", and the year-less forms the real page uses:
    "9 tháng 12", "Dec 9", "December 9", "9 Dec" (year inferred:
    current year, previous year when the month is after the
    current month). Anything else returns None (row is then
    dropped, never guessed).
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
    # Year-less forms (verified real headers: "9 tháng 12", "10 tháng 11")
    m = re.fullmatch(r"(\d{1,2})\s+(?:thg|tháng)\s+(\d{1,2})", cleaned)
    if m:
        return _infer_year_date(today, int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r"([a-z]+)\.?\s+(\d{1,2})", cleaned)
    if m and m.group(1) in _EN_MONTHS:
        return _infer_year_date(today, _EN_MONTHS[m.group(1)], int(m.group(2)))
    m = re.fullmatch(r"(\d{1,2})\s+([a-z]+)\.?", cleaned)
    if m and m.group(2) in _EN_MONTHS:
        return _infer_year_date(today, _EN_MONTHS[m.group(2)], int(m.group(1)))
    return None


def _infer_year_date(today: date, month: int, day: int) -> date | None:
    """Year-less header: current year, unless the month is still in
    the future, in which case the header belongs to last year
    (e.g. "10 tháng 11" seen in January)."""
    year = today.year - 1 if month > today.month else today.year
    return _safe_date(year, month, day)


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
    # Year-less forms last, so explicit-year matches win.
    re.compile(r"\b\d{1,2}\s+(?:thg|tháng)\s+\d{1,2}\b", re.I),
    re.compile(
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
        r"\d{1,2}\b", re.I),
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
    Ad-like cards carry an extra "Đã xem lúc 15:37" / "Watched at
    3:37 PM" line whose time can differ from the card time; that
    line is removed first so it can never be picked.
    """
    if not text:
        return None
    text = re.sub(
        r"(đã xem lúc|watched at)\s*\d{1,2}:\d{2}(?::\d{2})?\s*(am|pm|sa|ch)?",
        " ", str(text), flags=re.I,
    )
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
_NEW_TAB_SUFFIXES = (
    "(mở trong thẻ mới)", "(opens in new tab)", "(open in new tab)",
)


def clean_title(text: str) -> str:
    """Title anchor text as seen on the real page: may carry the
    verb prefix, the title twice (visible + screen-reader copy),
    and a localized "(Mở trong thẻ mới)"/"(Opens in new tab)"
    suffix. Strip all three; leave genuine titles untouched."""
    title = " ".join(str(text or "").split())
    lowered = title.lower()
    for suffix in _NEW_TAB_SUFFIXES:
        if lowered.endswith(suffix):
            title = title[: -len(suffix)].strip()
            lowered = title.lower()
            break
    for prefix in _TITLE_PREFIXES:
        if lowered.startswith(prefix):
            title = title[len(prefix):].strip()
            break
    # Doubled title: "ABC ABC" or "ABCABC" from textContent copies.
    if len(title) >= 2 and len(title) % 2 == 0:
        half = len(title) // 2
        if title[:half] == title[half:]:
            title = title[:half].strip()
    elif " " in title:
        words = title.split(" ")
        # At least 2 words per half, so a genuine short title like
        # "Song Song" is not mangled.
        if (len(words) >= 4 and len(words) % 2 == 0
                and words[: len(words) // 2] == words[len(words) // 2:]):
            title = " ".join(words[: len(words) // 2])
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
            tod = parse_time_text(str(raw.get("card_text", "")))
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


def cookie_domain_counts(cookies) -> dict:
    """Cookie counts by domain suffix. Names/domains only — values
    are never read into debug output."""
    counts = {"google.com": 0, "youtube.com": 0, "other": 0, "total": 0}
    for cookie in cookies or []:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain", "")).lower().lstrip(".")
        counts["total"] += 1
        if domain == "google.com" or domain.endswith(".google.com"):
            counts["google.com"] += 1
        elif domain == "youtube.com" or domain.endswith(".youtube.com"):
            counts["youtube.com"] += 1
        else:
            counts["other"] += 1
    return counts


# Session cookies whose presence distinguishes a full Google
# sign-in from a YouTube-only one (verified symptom 2026-12-25:
# yt-dlp poll OK yet myactivity.google.com says "Sign in").
KEY_COOKIES = (
    "SID", "HSID", "SSID", "APISID", "SAPISID",
    "__Secure-1PSID", "__Secure-3PSID",
    "__Secure-1PAPISID", "__Secure-3PAPISID",
    "LOGIN_INFO", "VISITOR_INFO1_LIVE",
)
_COOKIE_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\.]{1,64}$")


def _cookie_group(domain: str) -> str:
    domain = str(domain or "").lower().lstrip(".")
    if domain == "google.com" or domain.endswith(".google.com"):
        return "google.com"
    if domain == "youtube.com" or domain.endswith(".youtube.com"):
        return "youtube.com"
    return "other"


def cookie_names_by_domain(cookies) -> dict:
    """Cookie NAMES grouped by domain suffix, sorted, deduplicated.
    Values are never read; names failing a strict pattern are
    dropped so nothing arbitrary reaches the panel."""
    groups: dict[str, set] = {"google.com": set(), "youtube.com": set()}
    for cookie in cookies or []:
        if not isinstance(cookie, dict):
            continue
        group = _cookie_group(cookie.get("domain", ""))
        name = str(cookie.get("name", ""))
        if group in groups and _COOKIE_NAME_RE.match(name):
            groups[group].add(name)
    return {k: sorted(v) for k, v in groups.items()}


def key_cookie_presence(cookies) -> dict:
    """Presence/absence of the key session cookies, any domain."""
    present = {
        str(c.get("name", ""))
        for c in cookies or [] if isinstance(c, dict)
    }
    return {name: name in present for name in KEY_COOKIES}


def classify_warmup_signin(probe: dict | None) -> str:
    """Warmup YouTube page: 'signed_in' (avatar, no sign-in
    button), 'signed_out' (sign-in button, no avatar), else
    'unknown' (both/neither marker seen — never guessed)."""
    probe = probe or {}
    avatar = bool(probe.get("has_avatar"))
    sign_in = bool(probe.get("has_sign_in"))
    if avatar and not sign_in:
        return "signed_in"
    if sign_in and not avatar:
        return "signed_out"
    return "unknown"


def sanitize_link(link) -> dict:
    """Welcome-page link for debug: visible text + host/path only.
    Query is stripped except a plain `service` value and the
    `continue` target reduced to host+path, so the sign-in
    destination pattern is visible without any token."""
    if not isinstance(link, dict):
        return {"text": "", "href": ""}
    text = " ".join(str(link.get("text", "")).split())[:60]
    raw = str(link.get("href", ""))
    try:
        parsed = urlparse(raw)
    except ValueError:
        return {"text": text, "href": ""}
    if not parsed.hostname:
        return {"text": text, "href": (parsed.path or "")[:120]}
    href = f"{parsed.scheme}://{parsed.hostname}{parsed.path}"
    params = parse_qs(parsed.query)
    service = (params.get("service") or [""])[0]
    if re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", service or ""):
        href += f"?service={service}"
    cont = (params.get("continue") or [""])[0]
    if cont:
        try:
            cp = urlparse(cont)
        except ValueError:
            cp = None
        if cp is not None and cp.hostname:
            href += f" continue={cp.scheme}://{cp.hostname}{cp.path}"
    return {"text": text, "href": href[:200]}


def build_debug(payload: dict, dropped: dict,
                load_more_clicks: int = 0,
                extra: dict | None = None) -> dict:
    """Compact, token-free diagnostics for the panel debug line.

    `extra` carries warmup landing + cookie-domain counts gathered
    during extraction. The page-text snippet is only included when
    no activity list rendered (welcome shell chrome), never with
    real rows."""
    payload = payload or {}
    extra = extra or {}
    headings = payload.get("headings") or []
    welcome = detect_welcome_shell(
        str(payload.get("url", "")), str(payload.get("title", "")), payload)
    snippet = ""
    if welcome or int(payload.get("listitem_count") or 0) == 0:
        snippet = " ".join(str(payload.get("text_snippet", "")).split())[:200]
    warmup = extra.get("warmup") or {}
    return {
        "url": sanitize_url(str(payload.get("url", ""))),
        "page_title": str(payload.get("title", ""))[:80],
        "total_anchors": int(payload.get("total_anchors") or 0),
        "watch_links": int(payload.get("watch_links") or 0),
        "listitem_count": int(payload.get("listitem_count") or 0),
        "load_more_clicks": int(load_more_clicks),
        "welcome_shell": welcome,
        "heading_count": int(payload.get("heading_count") or len(headings)),
        "headings": [str(h)[:60] for h in headings[:5]],
        "body_text_length": int(payload.get("body_text_length") or 0),
        "consent_present": bool(payload.get("consent_present")),
        "dropped": {r: int(dropped.get(r, 0)) for r in DROP_REASONS},
        "warmup_url": sanitize_url(str(warmup.get("url", ""))),
        "warmup_title": str(warmup.get("title", ""))[:80],
        "cookie_counts": {
            k: int((extra.get("cookie_counts") or {}).get(k, 0))
            for k in ("google.com", "youtube.com", "other", "total")
        },
        "cookie_names": {
            k: [str(n)[:64] for n in
                ((extra.get("cookie_names") or {}).get(k) or [])][:40]
            for k in ("google.com", "youtube.com")
        },
        "key_cookies": {
            name: bool((extra.get("key_cookies") or {}).get(name))
            for name in KEY_COOKIES
        },
        "cookie_injection": {
            "status": str(
                (extra.get("cookie_injection") or {}).get("status", ""))[:40],
            "injected": int(
                (extra.get("cookie_injection") or {}).get("injected", 0)),
            "failed": int(
                (extra.get("cookie_injection") or {}).get("failed", 0)),
            "skipped": int(
                (extra.get("cookie_injection") or {}).get("skipped", 0)),
            "expired": int(
                (extra.get("cookie_injection") or {}).get("expired", 0)),
        },
        "warmup_signin": classify_warmup_signin(warmup),
        "warmup_watch_links": int(warmup.get("watch_links") or 0),
        "warmup_snippet": " ".join(
            str(warmup.get("text_snippet", "")).split())[:200],
        "page_links": (
            [sanitize_link(link)
             for link in (payload.get("links") or [])[:12]]
            if welcome or int(payload.get("listitem_count") or 0) == 0
            else []
        ),
        "user_agent": str(payload.get("user_agent", ""))[:160],
        "webdriver": bool(payload.get("webdriver")),
        "text_snippet": snippet,
    }


def reached_cutoff(rows: list[WatchRow], cutoff: datetime) -> bool:
    """True once any extracted row is older than the cutoff: rows are
    newest-first, so everything further down is older still."""
    return any(r.watched_at < cutoff for r in rows)


def filter_since(rows: list[WatchRow], cutoff: datetime) -> list[WatchRow]:
    return [r for r in rows if r.watched_at >= cutoff][:MAX_ROWS]


def detect_welcome_shell(url: str, title: str, payload: dict | None) -> bool:
    """My Activity welcome shell (verified 2026-12-25: landed on
    https://myactivity.google.com/, title "Welcome to My Activity",
    ~270 chars, no activity list). Headless Chromium gets this shell
    even when signed in, which is why extraction runs headed; if a
    headed run still lands here, the profile session really is not
    accepted by My Activity and the user should check/sign in via
    the login screen. Distinct from a challenge page."""
    payload = payload or {}
    if int(payload.get("listitem_count") or 0) > 0:
        return False
    if int(payload.get("watch_links") or 0) > 0:
        return False
    if "welcome to my activity" in (title or "").lower():
        return True
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return host == "myactivity.google.com" and parsed.path.rstrip("/") == ""


def should_load_more(oldest: datetime | None, cutoff: datetime,
                     clicks: int, has_button: bool,
                     rows_count: int) -> bool:
    """Click "Tải thêm"/"Load more" only while the oldest extracted
    row is still within the cutoff window (older rows may follow),
    the button exists, and click/row caps are not hit. No parsed
    rows -> do not page blindly."""
    if not has_button or clicks >= MAX_LOAD_MORE_CLICKS:
        return False
    if rows_count >= MAX_ROWS or oldest is None:
        return False
    return oldest >= cutoff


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
    listitem_count: document.querySelectorAll('[role="listitem"]').length,
    body_text_length: document.body ? (document.body.innerText || '').length : 0,
    has_password: !!document.querySelector('input[type="password"]'),
    has_captcha: !!document.querySelector(
      'iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha'),
    user_agent: navigator.userAgent || '',
    webdriver: !!navigator.webdriver,
    text_snippet: document.body
      ? (document.body.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200)
      : '',
    links: Array.from(document.querySelectorAll('a[href]')).slice(0, 12)
      .map(a => ({text: (a.innerText || a.textContent || '')
        .replace(/\s+/g, ' ').trim().slice(0, 60), href: a.href})),
  };
})())
"""

# Warmup probe: signed-in markers on the YouTube history page.
# Avatar/account button vs a Sign in / Dang nhap button; history
# video-link count; first text. Markers only, no interaction.
_WARMUP_PROBE_JS = r"""
JSON.stringify((() => {
""" + _WATCH_LINK_JS + r"""
  let watch = 0;
  document.querySelectorAll('a[href]').forEach(a => {
    if (isWatchHref(a.href)) watch++;
  });
  const avatar = !!document.querySelector(
    '#avatar-btn, button#avatar-btn, ytd-topbar-menu-button-renderer img, ' +
    'button[aria-label*="Google Account" i], button[aria-label*="Tài khoản Google" i]');
  const signIn = Array.from(document.querySelectorAll('a[href], button'))
    .some(el => /accounts\.google\.com\/(ServiceLogin|signin)/i
        .test(el.href || '') ||
      /^(sign in|đăng nhập)$/i.test(
        (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()));
  return {
    url: location.href,
    title: document.title,
    watch_links: watch,
    listitem_count: 0,
    has_avatar: avatar,
    has_sign_in: signIn,
    has_password: !!document.querySelector('input[type="password"]'),
    has_captcha: !!document.querySelector(
      'iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha'),
    user_agent: navigator.userAgent || '',
    webdriver: !!navigator.webdriver,
    text_snippet: document.body
      ? (document.body.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200)
      : '',
  };
})())
"""

# Verified real structure (2026-12-25): h2 date headers interleaved
# with [role=listitem] cards in one flat list. One raw row per card:
# title anchor preferred over the thumbnail/play anchor (same href);
# search cards keep their /results href so Python counts the drop.
_EXTRACT_JS = r"""
JSON.stringify((() => {
""" + _WATCH_LINK_JS + r"""
  const playRe = /^(phát video|play video)\b/i;
  const timeRe = /\d{1,2}:\d{2}(?:\s*(?:am|pm|sa|ch))?\s*[•·]/i;
  const rows = [];
  const headings = [];
  let currentHeader = '';
  let totalAnchors = 0, watchLinks = 0, listitems = 0;
  document.querySelectorAll('a[href]').forEach(a => {
    totalAnchors++;
    if (isWatchHref(a.href)) watchLinks++;
  });
  document.querySelectorAll('h2, [role="listitem"]').forEach(node => {
    if (node.tagName === 'H2') {
      currentHeader = (node.innerText || '').trim().replace(/\s+/g, ' ');
      if (currentHeader) headings.push(currentHeader);
      return;
    }
    listitems++;
    const anchors = Array.from(node.querySelectorAll('a[href]'));
    const watchAnchors = anchors.filter(a => isWatchHref(a.href));
    const searchAnchor = anchors.find(a => a.href.includes('/results'));
    const channelAnchor = anchors.find(a =>
      a.href.includes('/channel/') || /youtube\.com\/@/.test(a.href));
    const cardText = (node.innerText || '').replace(/\s+/g, ' ').trim();
    const timeMatch = cardText.match(timeRe);
    const base = {
      channel: channelAnchor
        ? (channelAnchor.innerText || '').trim().replace(/\s+/g, ' ') : '',
      date_header: currentHeader,
      date_text: '',
      time_text: timeMatch ? timeMatch[0] : '',
      card_text: cardText.slice(0, 600),
    };
    if (watchAnchors.length) {
      const titleAnchor = watchAnchors.find(a =>
        !playRe.test((a.innerText || a.textContent || '').trim()))
        || watchAnchors[0];
      rows.push(Object.assign({}, base, {
        href: titleAnchor.href,
        title: (titleAnchor.innerText || titleAnchor.textContent || '').trim(),
      }));
    } else if (searchAnchor) {
      rows.push(Object.assign({}, base, {
        href: searchAnchor.href,
        title: (searchAnchor.innerText || '').trim(),
      }));
    }
  });
  const loadMore = Array.from(document.querySelectorAll('button'))
    .some(b => /^(tải thêm|load more)$/i
      .test((b.innerText || '').trim().replace(/\s+/g, ' ')));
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
    listitem_count: listitems,
    load_more_present: loadMore,
    heading_count: headings.length,
    headings: headings.slice(0, 5),
    body_text_length: bodyText.length,
    consent_present: consentPresent,
    user_agent: navigator.userAgent || '',
    webdriver: !!navigator.webdriver,
    text_snippet: bodyText.replace(/\s+/g, ' ').trim().slice(0, 200),
    rows: rows.slice(0, 1000),
  };
})())
"""

# Window scroll does not append rows on the real page; only the
# explicit "Tải thêm"/"Load more" button loads the next batch.
_LOAD_MORE_JS = r"""
JSON.stringify((() => {
  const before = document.querySelectorAll('[role="listitem"]').length;
  const btn = Array.from(document.querySelectorAll('button')).find(b =>
    /^(tải thêm|load more)$/i
      .test((b.innerText || '').trim().replace(/\s+/g, ' ')));
  if (!btn) return {clicked: false, listitem_count: before};
  btn.click();
  return {clicked: true, listitem_count: before};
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
        return await self._run(live=False)

    async def run_live(self) -> dict:
        """Extract inside the running, manually signed-in login
        browser — the only session Google accepts (verified
        2026-12-25: automated launches stay signed_out even with
        injected exported cookies). Same cooldown/timeout/caps/
        challenge-abort/no-DB-write safeguards as run()."""
        return await self._run(live=True)

    async def _run(self, live: bool) -> dict:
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
        injection: dict = {}
        try:
            if live:
                coro = self.browser.with_live_login_page(
                    lambda call: self._extract_live(call, today, cutoff))
            else:
                coro = self.browser.with_headed_page(
                    WARMUP_URL,
                    lambda call: self._extract(
                        call, today, cutoff, injection),
                    before_navigate=lambda call: self._inject_cookies(
                        call, injection),
                )
            result = await asyncio.wait_for(coro, timeout=OVERALL_TIMEOUT_S)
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


    # ---- manual auto-login + extraction (v0.6.1) --------------------
    async def run_autologin(self, email: str, password: str,
                            totp_secret: str = "") -> dict:
        """One manual auto-login attempt with the dedicated account,
        then My Activity extraction in that live session, cookie
        export so polling continues. No schedule, no retries on
        wrong password/challenge/captcha. Secrets never logged or
        returned. My Activity rows still not written to DB (spike).
        """
        if not email or not password:
            return {"status": "not_configured", "detail": (
                "Chưa cấu hình google_email/google_password trong "
                "Configuration của add-on. / google_email/"
                "google_password are not configured in the add-on "
                "Configuration.")}
        wait = self.cooldown.check()
        if wait > 0:
            return {"status": "cooldown",
                    "detail": f"Chờ thêm {int(wait // 60) + 1} phút nữa / wait about {int(wait // 60) + 1} more minute(s)",
                    "retry_after_seconds": int(wait) + 1}
        self.cooldown.mark()
        started = time.monotonic()
        now_local = self.now_fn(); today = now_local.date()
        cutoff = datetime.combine(today - timedelta(days=1), dtime.min)
        try:
            result = await asyncio.wait_for(
                self.browser.with_headed_page(
                    SIGNIN_URL,
                    lambda call: self._autologin_extract(
                        call, today, cutoff, email, password, totp_secret)),
                timeout=OVERALL_TIMEOUT_S + 60)
        except BrowserBusy as exc:
            result = {"status": "busy", "detail": str(exc)}
        except asyncio.TimeoutError:
            result = {"status": "error", "detail": "Quá thời gian / timed out"}
        except Exception as exc:  # noqa: BLE001 - never echo secrets
            log.exception("Auto-login extraction failed")
            result = {"status": "error", "detail": type(exc).__name__}
        result["duration_seconds"] = round(time.monotonic() - started, 1)
        result["cutoff"] = cutoff.isoformat()
        log.info("Auto-login extraction: status=%s rows=%s duration=%.1fs",
                 result.get("status"), result.get("rows_count"),
                 result["duration_seconds"])
        return result

    _LOGIN_PROBE_JS = r"""
JSON.stringify((() => {
  const vis = el => !!el && el.offsetParent !== null;
  const q = sel => document.querySelector(sel);
  return {
    url: location.href, title: document.title,
    text: document.body ? (document.body.innerText || '').replace(/\s+/g,' ').slice(0,1500) : '',
    has_email_input: vis(q('input[type="email"], input#identifierId, input[name="identifier"]')),
    has_password_input: vis(q('input[type="password"]')),
    has_totp_input: vis(q('input[name="totpPin"], input#totpPin, input[autocomplete="one-time-code"]')),
    has_captcha: !!q('iframe[src*="recaptcha"], iframe[src*="captcha"], .g-recaptcha, input[name="ca"]'),
    account_chooser: /choose an account|chọn một tài khoản/i.test(document.body ? document.body.innerText : ''),
    listitem_count: document.querySelectorAll('[role="listitem"]').length,
  };
})())
"""

    @staticmethod
    def _fill_js(selector: str, value: str) -> str:
        return (
            "(() => { const el = document.querySelector("
            + json.dumps(selector) + "); if (!el) return false;"
            " el.focus();"
            " const setter = Object.getOwnPropertyDescriptor("
            "window.HTMLInputElement.prototype, 'value').set;"
            " setter.call(el, " + json.dumps(value) + ");"
            " el.dispatchEvent(new Event('input', {bubbles:true}));"
            " el.dispatchEvent(new Event('change', {bubbles:true}));"
            " return true; })()")

    _CLICK_NEXT_JS = r"""
(() => {
  const byId = document.querySelector('#identifierNext button, #passwordNext button, #totpNext button, button#identifierNext, button#passwordNext');
  if (byId) { byId.click(); return true; }
  const btns = Array.from(document.querySelectorAll('button, [role="button"]'));
  const b = btns.find(x => /^(next|tiếp theo|verify|xác minh)$/i.test((x.innerText||'').trim()));
  if (b) { b.click(); return true; }
  return false;
})()
"""

    async def _login_probe(self, call) -> tuple[str, dict]:
        probe = json.loads(await _evaluate(call, self._LOGIN_PROBE_JS) or "{}")
        state = classify_login_page(probe.get("url",""), probe.get("title",""),
                                    probe.get("text",""), probe)
        return state, probe

    async def _autologin_extract(self, call, today, cutoff, email,
                                 password, totp_secret) -> dict:
        filled = set()
        deadline = time.monotonic() + 75
        state = "loading"
        while time.monotonic() < deadline:
            state, probe = await self._login_probe(call)
            if state == "signed_in":
                break
            if state in STOP_STATES:
                return {"status": state, "detail": STOP_MESSAGES[state],
                        "rows_count": 0, "sample": []}
            if state == "account_chooser" and "chooser" not in filled:
                filled.add("chooser")
                clicked = await _evaluate(call,
                    "(() => { const els = Array.from(document.querySelectorAll('[data-identifier], li, div[role=link]'));"
                    " const el = els.find(e => (e.getAttribute('data-identifier')||'') === "
                    + json.dumps(email) + " || (e.innerText||'').includes("
                    + json.dumps(email) + ")); if (el) { el.click(); return true; } return false; })()")
                if not clicked:
                    return {"status": "challenge",
                            "detail": STOP_MESSAGES["challenge"],
                            "rows_count": 0, "sample": []}
            elif state == "email" and "email" not in filled:
                filled.add("email")
                await _evaluate(call, self._fill_js(
                    'input[type="email"], input#identifierId, input[name="identifier"]', email))
                await asyncio.sleep(0.5)
                await _evaluate(call, self._CLICK_NEXT_JS)
            elif state == "password" and "password" not in filled:
                filled.add("password")
                await _evaluate(call, self._fill_js('input[type="password"]', password))
                await asyncio.sleep(0.5)
                await _evaluate(call, self._CLICK_NEXT_JS)
            elif state == "totp" and "totp" not in filled:
                if not totp_secret:
                    return {"status": "totp_missing",
                            "detail": STOP_MESSAGES["totp_missing"],
                            "rows_count": 0, "sample": []}
                filled.add("totp")
                try:
                    code = totp_code(totp_secret)
                except ValueError:
                    return {"status": "totp_rejected",
                            "detail": STOP_MESSAGES["totp_rejected"],
                            "rows_count": 0, "sample": []}
                await _evaluate(call, self._fill_js(
                    'input[name="totpPin"], input#totpPin, input[autocomplete="one-time-code"]', code))
                await asyncio.sleep(0.5)
                await _evaluate(call, self._CLICK_NEXT_JS)
            elif state in ("email", "password", "totp") and state in filled:
                # Same form still shown after submit: wait briefly for
                # navigation/error text, then classify as stop. The
                # loop re-probes; wrong-password text is caught above.
                await asyncio.sleep(2)
                state2, _ = await self._login_probe(call)
                if state2 == state:
                    key = "totp_rejected" if state == "totp" else "wrong_password"
                    return {"status": key, "detail": STOP_MESSAGES[key],
                            "rows_count": 0, "sample": []}
                continue
            await asyncio.sleep(1.5)
        if state != "signed_in":
            return {"status": "challenge", "detail": STOP_MESSAGES["challenge"],
                    "rows_count": 0, "sample": []}
        extra = {"cookie_injection": {"status": "auto-login"},
                 **await self._cookie_debug(call)}
        result = await self._extract_page(call, today, cutoff, extra)
        if result.get("status") == "ok":
            try:
                result["cookies_exported"] = await self.browser.export_cookies()
            except Exception:  # noqa: BLE001
                log.warning("Cookie export after auto-login failed")
                result["cookies_exported"] = 0
        return result

    async def _inject_cookies(self, call, info: dict) -> None:
        """Inject exported /data/cookies.txt into Chromium BEFORE
        the warmup navigation. Verified 2026-12-25: the profile
        session is signed out on automated launches (warmup says
        "Watch history isn't viewable when signed out") while the
        exported cookie file still polls fine via yt-dlp, so the
        file — not the profile — is the valid session source.
        Counts only in `info`; values never logged or surfaced.
        Missing/unparseable file: record status, flow continues.
        Cookies are NOT re-exported afterwards in this version, so
        a bad extraction run cannot clobber the working file."""
        info.update({"status": "error", "injected": 0, "failed": 0,
                     "skipped": 0, "expired": 0})
        cookies_file = getattr(self.browser, "cookies_file", None)
        try:
            text = cookies_file.read_text(encoding="utf-8")
        except (OSError, AttributeError):
            info["status"] = "missing"
            return
        params, stats = parse_netscape_cookies(text)
        info["skipped"] = stats["skipped"]
        info["expired"] = stats["expired"]
        if not params:
            info["status"] = "empty"
            return
        try:
            await call("Network.enable")
            await call("Network.setCookies", {"cookies": params})
            info["injected"] = len(params)
            info["status"] = "ok"
            return
        except Exception:  # noqa: BLE001 - fall back per-cookie
            log.info("Batch cookie injection failed; trying per-cookie")
        injected = failed = 0
        for param in params:
            try:
                await call("Network.setCookie", param)
                injected += 1
            except Exception:  # noqa: BLE001 - count, keep going
                failed += 1
        info["injected"] = injected
        info["failed"] = failed
        info["status"] = "ok" if injected else "error"
        log.info("Cookie injection: injected=%d failed=%d skipped=%d "
                 "expired=%d", injected, failed,
                 stats["skipped"], stats["expired"])

    async def _wait_for_content(self, call) -> dict:
        """Poll the DOM until activity listitems appear (bounded).
        Returns early on a challenge page, or on the unauthenticated
        welcome shell once it persists a few seconds (so a transient
        shell during redirect is not mistaken for signed-out)."""
        deadline = time.monotonic() + _CONTENT_WAIT_S
        welcome_since: float | None = None
        probe: dict = {}
        while True:
            probe = json.loads(await _evaluate(call, _PROBE_JS) or "{}")
            if detect_challenge(probe.get("url", ""), probe.get("title", ""), probe):
                return probe
            if int(probe.get("listitem_count") or 0) > 0:
                return probe
            now = time.monotonic()
            if detect_welcome_shell(probe.get("url", ""), probe.get("title", ""), probe):
                if welcome_since is None:
                    welcome_since = now
                elif now - welcome_since >= 3.0:
                    return probe
            else:
                welcome_since = None
            if now >= deadline:
                return probe
            await asyncio.sleep(_CONTENT_POLL_S)

    async def _wait_listitem_growth(self, call, before: int) -> bool:
        deadline = time.monotonic() + _LOAD_MORE_WAIT_S
        while time.monotonic() < deadline:
            await asyncio.sleep(_CONTENT_POLL_S)
            probe = json.loads(await _evaluate(call, _PROBE_JS) or "{}")
            if int(probe.get("listitem_count") or 0) > before:
                return True
        return False


    async def _cookie_debug(self, call) -> dict:
        """Cookie counts + names + key-cookie presence (names and
        domains only, values never leave the browser). Debug only;
        empty structures on failure."""
        try:
            await call("Network.enable")
            try:
                result = await call("Network.getAllCookies")
            except RuntimeError:
                result = await call("Storage.getCookies")
            cookies = result.get("cookies", [])
            return {
                "cookie_counts": cookie_domain_counts(cookies),
                "cookie_names": cookie_names_by_domain(cookies),
                "key_cookies": key_cookie_presence(cookies),
            }
        except Exception:  # noqa: BLE001 - diagnostic only
            return {}

    async def _warmup(self, call) -> tuple[dict, dict]:
        """YouTube history first (already navigated by the browser
        manager), settle, probe landing, then navigate to My
        Activity in the same live session — mirroring the manual
        flow that renders the list. Returns (warmup_probe, extra).
        If the YouTube landing is a login page, the caller aborts
        with session_dead and My Activity is never opened."""
        await asyncio.sleep(WARMUP_SETTLE_S)
        probe = json.loads(await _evaluate(call, _WARMUP_PROBE_JS) or "{}")
        extra = {
            "warmup": {
                "url": probe.get("url", ""),
                "title": probe.get("title", ""),
                "has_avatar": bool(probe.get("has_avatar")),
                "has_sign_in": bool(probe.get("has_sign_in")),
                "watch_links": int(probe.get("watch_links") or 0),
                "text_snippet": str(probe.get("text_snippet", ""))[:200],
            },
            **await self._cookie_debug(call),
        }
        if detect_challenge(probe.get("url", ""), probe.get("title", ""), probe):
            return probe, extra
        await call("Page.navigate", {"url": MYACTIVITY_URL})
        return probe, extra

    async def _extract(self, call, today: date, cutoff: datetime,
                       injection: dict | None = None) -> dict:
        dropped = {reason: 0 for reason in DROP_REASONS}
        warmup_probe, extra = await self._warmup(call)
        extra["cookie_injection"] = injection or {}
        if detect_challenge(warmup_probe.get("url", ""),
                            warmup_probe.get("title", ""), warmup_probe):
            return {
                "status": "session_dead",
                "detail": (
                    "Phiên trong profile Chromium đã chết: mở YouTube "
                    "history trước (như luồng thủ công) mà vẫn rơi vào "
                    "trang đăng nhập, nên không mở My Activity. Hãy "
                    "đăng nhập lại qua màn hình đăng nhập, bấm Xong, "
                    "poll OK rồi chạy lại trích xuất. / The profile "
                    "session is dead: the YouTube-first landing was a "
                    "login page, so My Activity was not opened. Log in "
                    "again via the login screen, click Done, confirm "
                    "polling works, then run extraction again."
                ),
                "rows_count": 0, "sample": [], "load_more_clicks": 0,
                "scroll_steps": 0,
                "debug": build_debug(warmup_probe, dropped, 0, extra),
            }
        return await self._extract_page(call, today, cutoff, extra)

    async def _extract_live(self, call, today: date,
                            cutoff: datetime) -> dict:
        """Live-session extraction: navigate the login tab to My
        Activity, extract, then navigate back to YouTube history
        so the user can press Done to export cookies. The login
        browser keeps running either way."""
        extra = {"cookie_injection": {"status": "live-session"},
                 **await self._cookie_debug(call)}
        try:
            await call("Page.navigate", {"url": MYACTIVITY_URL})
            return await self._extract_page(call, today, cutoff, extra)
        finally:
            try:
                await call("Page.navigate", {"url": HISTORY_URL})
            except Exception:  # noqa: BLE001 - best effort restore
                log.info("Could not navigate login tab back to history")

    async def _extract_page(self, call, today: date, cutoff: datetime,
                            extra: dict) -> dict:
        dropped = {reason: 0 for reason in DROP_REASONS}
        probe = await self._wait_for_content(call)
        if detect_challenge(probe.get("url", ""), probe.get("title", ""), probe):
            return self._challenge_result(probe, dropped, 0, extra)
        if detect_welcome_shell(probe.get("url", ""), probe.get("title", ""), probe):
            return {
                "status": "not_signed_in",
                "detail": (
                    "Trích xuất đã chạy headed, mở YouTube history trước "
                    "rồi mới vào My Activity, nhưng vẫn rơi vào trang "
                    "chào 'Welcome to My Activity', chưa đọc được lượt "
                    "xem nào. Phiên mở tự động bị Google coi là chưa "
                    "đăng nhập (đã kiểm chứng cả khi tiêm cookie đã "
                    "xuất). Hãy bấm 'Đăng nhập / Làm mới phiên', đăng "
                    "nhập, mở myactivity.google.com/product/youtube "
                    "thấy danh sách, rồi bấm 'Trích xuất My Activity "
                    "trong phiên này'. / Extraction landed on the "
                    "'Welcome to My Activity' shell: automated launches "
                    "are treated as signed out (verified even with "
                    "injected exported cookies). Click 'Log in / "
                    "Refresh session', sign in, open "
                    "myactivity.google.com/product/youtube until the "
                    "list shows, then click 'Extract My Activity in "
                    "this session'."
                ),
                "rows_count": 0, "sample": [], "load_more_clicks": 0,
                "scroll_steps": 0,
                "debug": build_debug(probe, dropped, 0, extra),
            }
        rows: list[WatchRow] = []
        payload: dict = {}
        clicks = 0
        while True:
            payload = json.loads(await _evaluate(call, _EXTRACT_JS) or "{}")
            if detect_challenge(payload.get("url", ""), payload.get("title", ""), payload):
                return self._challenge_result(payload, dropped, clicks, extra)
            # DOM accumulates batches, so re-analyzing the latest
            # payload covers every row loaded so far (dedupe inside).
            rows, dropped = analyze_raw(payload.get("rows", []), today, cutoff)
            oldest = rows[-1].watched_at if rows else None
            if not should_load_more(
                oldest, cutoff, clicks,
                bool(payload.get("load_more_present")), len(rows),
            ):
                break
            before = int(payload.get("listitem_count") or 0)
            clicked = json.loads(await _evaluate(call, _LOAD_MORE_JS) or "{}")
            if not clicked.get("clicked"):
                break
            clicks += 1
            if not await self._wait_listitem_growth(call, before):
                break
        kept = filter_since(rows, cutoff)
        return {
            "status": "ok",
            "rows_count": len(kept),
            "rows_before_cutoff_filter": len(rows),
            "load_more_clicks": clicks,
            "scroll_steps": clicks,  # compat with older panel wording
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
            "debug": build_debug(payload, dropped, clicks, extra),
        }

    @staticmethod
    def _challenge_result(payload: dict, dropped: dict, clicks: int,
                          extra: dict | None = None) -> dict:
        return {
            "status": "challenge_detected",
            "detail": (
                "Google đưa tới trang đăng nhập/xác minh, đã dừng ngay, "
                "không tương tác. / Google showed a login/verification "
                "page; aborted immediately without interacting."
            ),
            "rows_count": 0, "sample": [], "load_more_clicks": clicks,
            "scroll_steps": clicks,
            "debug": build_debug(payload, dropped, clicks, extra),
        }
