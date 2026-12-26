"""Experimental diagnostic: read exact watch times from My Activity
inside the live manual-login Chromium session.

No DB writes, no schedule, no stored credentials, no auto-login.
One attempt per cooldown window; stops immediately on Welcome /
sign-in / challenge pages. Tries the page's own batchexecute RPC
(y3VFHd) same-origin from within the signed-in page first, then
falls back to DOM extraction. Tokens/cookies never leave the page
and are never logged or returned.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone

MYACTIVITY_URL = "https://myactivity.google.com/product/youtube?pli=1"
COOLDOWN_SECONDS = 600
TIMEOUT_SECONDS = 90
MAX_ROWS = 500
MAX_LOAD_MORE = 3

VN_TZ = timezone(timedelta(hours=7))


class CooldownError(RuntimeError):
    def __init__(self, retry_after: int):
        super().__init__(f"cooldown {retry_after}s")
        self.retry_after = retry_after


class DiagnosticGate:
    """One attempt per cooldown window (in-memory only)."""

    def __init__(self, cooldown: int = COOLDOWN_SECONDS, clock=time.monotonic):
        self.cooldown = cooldown
        self.clock = clock
        self._last: float | None = None

    def check_and_mark(self) -> None:
        now = self.clock()
        if self._last is not None and now - self._last < self.cooldown:
            raise CooldownError(int(self.cooldown - (now - self._last)) + 1)
        self._last = now


def classify_page(state: dict) -> str:
    """ready | welcome | sign_in | challenge | loading"""
    url = str(state.get("url", "")).lower()
    title = str(state.get("title", "")).lower()
    text = str(state.get("text_head", "")).lower()
    if state.get("cards", 0) > 0:
        return "ready"
    if "accounts.google.com" in url or state.get("password_input"):
        return "challenge" if state.get("captcha") else "sign_in"
    if state.get("captcha"):
        return "challenge"
    if "welcome to my activity" in title or "welcome to my activity" in text:
        return "welcome"
    if "sign in" in title or "đăng nhập" in title:
        return "sign_in"
    return "loading"


# ---------------------------------------------------------------- DOM rows
_MONTHS_VI = {f"thg {i}": i for i in range(1, 13)}
_MONTHS_VI.update({f"tháng {i}": i for i in range(1, 13)})
_MONTHS_EN = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_heading_date(heading: str, today: datetime) -> datetime | None:
    """Parse My Activity h2 headings (VI/EN, often without year)."""
    h = " ".join(str(heading).strip().lower().split())
    if h in ("hôm nay", "today"):
        return today.replace(hour=0, minute=0, second=0, microsecond=0)
    if h in ("hôm qua", "yesterday"):
        return (today - timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)
    m = re.search(r"(\d{1,2})\s+(?:thg|tháng)\s*(\d{1,2})(?:[,\s]+(\d{4}))?", h)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        try:
            d = datetime(year, month, day, tzinfo=today.tzinfo)
        except ValueError:
            return None
        if not m.group(3) and d.date() > today.date():
            d = d.replace(year=year - 1)
        return d
    m = re.search(r"([a-z]{3})[a-z]*\s+(\d{1,2})(?:,\s*(\d{4}))?", h)
    if m and m.group(1) in _MONTHS_EN:
        month, day = _MONTHS_EN[m.group(1)], int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        try:
            d = datetime(year, month, day, tzinfo=today.tzinfo)
        except ValueError:
            return None
        if not m.group(3) and d.date() > today.date():
            d = d.replace(year=year - 1)
        return d
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", h)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)),
                            int(m.group(1)), tzinfo=today.tzinfo)
        except ValueError:
            return None
    return None


_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})\s*(?:•|·|\|)")


def parse_dom_rows(raw_rows: list[dict], today: datetime) -> list[dict]:
    """Normalise rows scraped from listitem cards.

    Each raw row: {heading, title, channel, url, text}. Rows without a
    watch/shorts URL, a parseable heading date or an 'HH:MM •' time are
    dropped. Ad rows ('Đã xem lúc HH:MM' without the bullet) are
    dropped by the bullet requirement.
    """
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for raw in raw_rows[:MAX_ROWS]:
        url = str(raw.get("url", ""))
        m = re.search(r"(?:watch\?v=|/shorts/|youtu\.be/)([\w-]{6,})", url)
        if not m:
            continue
        video_id = m.group(1)
        day = parse_heading_date(str(raw.get("heading", "")), today)
        if day is None:
            continue
        tm = _TIME_RE.search(str(raw.get("text", "")))
        if not tm:
            continue
        hour, minute = int(tm.group(1)), int(tm.group(2))
        if hour > 23 or minute > 59:
            continue
        watched = day.replace(hour=hour, minute=minute)
        title = " ".join(str(raw.get("title", "")).split())
        title = re.sub(r"\s*\((?:Mở trong thẻ mới|Opens in new tab)\)\s*$",
                       "", title)
        half = len(title) // 2
        if half and title[:half].strip() == title[half:].strip():
            title = title[:half].strip()
        key = (video_id, watched.isoformat())
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "video_id": video_id,
            "title": title,
            "channel": " ".join(str(raw.get("channel", "")).split()),
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "watched_at": watched.isoformat(),
        })
    out.sort(key=lambda r: r["watched_at"], reverse=True)
    return out


# ---------------------------------------------------------------- RPC rows
def _walk(node, out: list) -> None:
    if isinstance(node, list):
        out.append(node)
        for item in node:
            _walk(item, out)
    elif isinstance(node, dict):
        for item in node.values():
            _walk(item, out)


def parse_rpc_response(text: str) -> list[dict]:
    """Defensively extract watch rows from a batchexecute response.

    Format is undocumented; scan every nested list for a video id /
    watch URL near an epoch-seconds timestamp. Returns [] when the
    shape is unrecognised (caller falls back to DOM).
    """
    body = text.strip()
    if body.startswith(")]}'"):
        body = body[4:].lstrip()
    payloads: list = []
    for line in body.splitlines():
        line = line.strip()
        if not line or line.isdigit():
            continue
        try:
            payloads.append(json.loads(line))
        except ValueError:
            continue
    inners: list = []
    nodes: list = []
    _walk(payloads, nodes)
    for node in nodes:
        if (len(node) >= 3 and node[0] == "wrb.fr" and node[1] == "y3VFHd"
                and isinstance(node[2], str)):
            try:
                inners.append(json.loads(node[2]))
            except ValueError:
                pass
    if not inners:
        inners = payloads
    rows: list[dict] = []
    seen: set[tuple[str, int]] = set()
    all_nodes: list = []
    _walk(inners, all_nodes)
    now = int(time.time())
    def _scalars(n, acc):
        if isinstance(n, list):
            for i in n:
                _scalars(i, acc)
        elif isinstance(n, (str, int, float)):
            acc.append(n)
        return acc

    for node in all_nodes:
        flat = _scalars(node, [])
        video_id = None
        title = ""
        epoch = None
        for item in flat:
            if isinstance(item, str):
                m = re.search(r"(?:watch\?v=|/shorts/)([\w-]{6,})", item)
                if m:
                    video_id = m.group(1)
                elif len(item) > len(title) and not item.startswith("http"):
                    title = item
            elif isinstance(item, (int, float)):
                # epoch seconds in a plausible recent range, or
                # [seconds, nanos] handled via the seconds element
                if 1_500_000_000 < item <= now + 86400:
                    epoch = int(item)
        if video_id and epoch and (video_id, epoch) not in seen:
            seen.add((video_id, epoch))
            rows.append({
                "video_id": video_id,
                "title": " ".join(title.split())[:200],
                "channel": "",
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "watched_at": datetime.fromtimestamp(
                    epoch, tz=VN_TZ).isoformat(),
            })
    rows.sort(key=lambda r: r["watched_at"], reverse=True)
    return rows[:MAX_ROWS]


def summarise(method: str, rows: list[dict], elapsed: float,
              diagnostics: dict) -> dict:
    return {
        "status": "ok" if rows else "no_rows",
        "method": method,
        "rows": len(rows),
        "newest": rows[0]["watched_at"] if rows else None,
        "oldest": rows[-1]["watched_at"] if rows else None,
        "samples": rows[:5],
        "elapsed_seconds": round(elapsed, 1),
        "diagnostics": diagnostics,
    }


# ---------------------------------------------------------------- page JS
PAGE_STATE_JS = """
JSON.stringify({
  url: location.href,
  title: document.title,
  cards: document.querySelectorAll('[role="listitem"]').length,
  password_input: !!document.querySelector('input[type="password"]'),
  captcha: !!document.querySelector('iframe[src*="recaptcha"], .g-recaptcha'),
  text_head: (document.body ? document.body.innerText.slice(0, 300) : '')
})
"""

DOM_EXTRACT_JS = """
JSON.stringify((() => {
  const rows = [];
  let heading = '';
  const walker = document.querySelectorAll('h2, [role="listitem"]');
  for (const el of walker) {
    if (el.tagName === 'H2') { heading = el.innerText.trim(); continue; }
    const links = [...el.querySelectorAll('a[href]')];
    const watch = links.find(a => /watch\\?v=|\\/shorts\\//.test(a.href)
      && !/^Phát video|^Play video/.test(a.innerText.trim()))
      || links.find(a => /watch\\?v=|\\/shorts\\//.test(a.href));
    if (!watch) continue;
    const chan = links.find(a => /\\/channel\\//.test(a.href));
    rows.push({
      heading,
      title: watch.innerText.trim(),
      channel: chan ? chan.innerText.trim() : '',
      url: watch.href,
      text: el.innerText.replace(/\\s+/g, ' ').trim(),
    });
    if (rows.length >= 500) break;
  }
  return rows;
})())
"""

LOAD_MORE_JS = """
(() => {
  const btn = [...document.querySelectorAll('button')].find(b =>
    /^(Tải thêm|Load more)$/.test(b.innerText.trim()));
  if (!btn) return 'none';
  btn.click();
  return 'clicked';
})()
"""


def rpc_fetch_js(min_epoch: int, max_epoch: int) -> str:
    """Same-origin batchexecute fetch inside the signed-in page.

    The at token / build metadata are read from page globals and used
    only inside the page; only status + response text come back.
    """
    params = [[None, ["youtube"], None,
               [[min_epoch, 0], [max_epoch, 0]]], None, 100]
    return """
(async () => {
  try {
    const wiz = window.WIZ_global_data || {};
    const at = wiz.SNlM0e || '';
    if (!at) return JSON.stringify({error: 'no_at_token'});
    const freq = [[['y3VFHd', %s, null, 'generic']]];
    const body = new URLSearchParams({
      'f.req': JSON.stringify(freq), 'at': at});
    const qs = new URLSearchParams({
      rpcids: 'y3VFHd',
      'source-path': location.pathname,
      bl: wiz.cfb2h || '',
      hl: document.documentElement.lang || 'vi',
      'f.sid': wiz.FdrFJe || '',
      _reqid: String(Math.floor(Math.random() * 900000) + 100000),
      rt: 'c',
    });
    const resp = await fetch(
      '/_/FootprintsMyactivityUi/data/batchexecute?' + qs,
      {method: 'POST', credentials: 'same-origin',
       headers: {'Content-Type':
         'application/x-www-form-urlencoded;charset=UTF-8'},
       body});
    const text = await resp.text();
    return JSON.stringify({status: resp.status,
                           length: text.length,
                           text: text.slice(0, 2000000)});
  } catch (e) {
    return JSON.stringify({error: String(e).slice(0, 200)});
  }
})()
""" % json.dumps(json.dumps(params))
