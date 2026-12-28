"""yt-dlp version age check (pure functions, unit-testable).

yt-dlp versions are dates (YYYY.MM.DD, optionally .N). The add-on
image installs yt-dlp unpinned at build time, so a long-running
install can silently age; the panel health line warns past
YTDLP_STALE_DAYS so the user rebuilds/updates before YouTube
changes break polling.
"""
from __future__ import annotations

import re
from datetime import date

YTDLP_STALE_DAYS = 90
_VERSION_RE = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})(?:\.\d+)?$")


def parse_ytdlp_version(text: str | None) -> date | None:
    """Release date from a `yt-dlp --version` string, or None."""
    if not text:
        return None
    m = _VERSION_RE.match(text.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def ytdlp_health(version: str | None, today: date) -> dict:
    """Panel-ready yt-dlp version/age/stale fields."""
    released = parse_ytdlp_version(version)
    age = (today - released).days if released else None
    return {
        "ytdlp_version": (version or "").strip() or None,
        "ytdlp_age_days": age,
        "ytdlp_stale": bool(age is not None and age > YTDLP_STALE_DAYS),
    }
