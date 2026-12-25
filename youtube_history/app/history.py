"""Parse yt-dlp watch-history JSON and detect new clip events.

Pure functions, no I/O, so they are unit-testable without aiohttp/yt-dlp.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict


@dataclass
class Clip:
    video_id: str
    title: str
    channel: str = ""
    url: str = ""
    duration: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def parse_ytdlp_history(raw: str | bytes | dict) -> list[Clip]:
    """Parse `yt-dlp --flat-playlist --dump-single-json :ythis` output.

    Returns clips in history order (most recent first). Entries without a
    video id are skipped; duplicate ids keep the first occurrence.
    Raises ValueError on unparseable input.
    """
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"yt-dlp output is not JSON: {exc}") from exc
    else:
        data = raw
    if not isinstance(data, dict):
        raise ValueError("yt-dlp output is not a JSON object")
    entries = data.get("entries")
    if entries is None:
        # A single video object instead of a playlist.
        entries = [data] if data.get("id") else []
    if not isinstance(entries, list):
        raise ValueError("yt-dlp entries is not a list")

    clips: list[Clip] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        video_id = str(entry.get("id") or "").strip()
        if not video_id or video_id in seen:
            continue
        seen.add(video_id)
        url = str(entry.get("url") or entry.get("webpage_url") or "").strip()
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={video_id}"
        duration = entry.get("duration")
        clips.append(
            Clip(
                video_id=video_id,
                title=str(entry.get("title") or "(không có tiêu đề / no title)").strip(),
                channel=str(entry.get("channel") or entry.get("uploader") or "").strip(),
                url=url,
                duration=float(duration) if isinstance(duration, (int, float)) else None,
            )
        )
    return clips


def detect_new_events(previous_ids: list[str] | None, current: list[Clip]) -> list[Clip]:
    """New clips at the top of the history since the previous snapshot.

    History is newest-first, so new events are the prefix of `current`
    before the first clip already present in the previous snapshot.
    This prefix rule (not a plain set difference) is what makes
    widening `history_depth` safe: older clips that newly enter the
    window sit below known clips and are not dumped into today.

    - `previous_ids=None` (no baseline yet, first successful poll) or
      an empty previous snapshot: no events.
    - Previous snapshot non-empty but zero overlap with `current`
      (history cleared, depth changed drastically, very long outage):
      no events; the caller treats this poll as a baseline reset
      instead of flooding today with old clips.
    - Rewatching a clip still in the previous snapshot moves it to the
      top, where it is already known, so the prefix stops immediately
      and the rewatch is not counted.
    """
    if not previous_ids:
        return []
    previous = set(previous_ids)
    if not any(clip.video_id in previous for clip in current):
        return []
    new: list[Clip] = []
    for clip in current:
        if clip.video_id in previous:
            break
        new.append(clip)
    return new


def has_snapshot_overlap(previous_ids: list[str] | None, current: list[Clip]) -> bool:
    """True if any current clip was in the previous snapshot."""
    if not previous_ids:
        return False
    previous = set(previous_ids)
    return any(clip.video_id in previous for clip in current)


_AUTH_PATTERNS = [
    r"sign in to confirm",
    r"cookies are no longer valid",
    r"login_required",
    r"please sign in",
    r"sign in to view",
    r"this video is private",
    r"account.*cookies.*rotated",
]
_AUTH_RE = re.compile("|".join(_AUTH_PATTERNS), re.IGNORECASE)


def looks_like_auth_failure(stderr: str, returncode: int) -> bool:
    """Heuristic: did yt-dlp fail because the session/cookies are dead?"""
    if returncode == 0:
        return False
    return bool(_AUTH_RE.search(stderr or ""))


def parse_oembed_channel(raw: str | bytes | dict) -> str:
    """Extract channel name from a YouTube oEmbed JSON response.

    GET https://www.youtube.com/oembed?url=<watch url>&format=json
    returns {"author_name": "<channel>", ...} without any auth.
    Returns "" when absent/unparseable.
    """
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return ""
    else:
        data = raw
    if not isinstance(data, dict):
        return ""
    return str(data.get("author_name") or "").strip()
