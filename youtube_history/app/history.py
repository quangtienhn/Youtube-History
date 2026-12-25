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
    """New clips in the history since the previous snapshot.

    History is newest-first. The boundary is the deepest (largest
    index) clip in `current` that was already in the previous
    snapshot; new events are the unknown clips before that boundary,
    in current order.

    Why not a plain set difference: widening `history_depth` appends
    older unknown clips at the tail, below the deepest known clip, so
    they fall after the boundary and are not dumped into today.

    Why not just the unknown prefix before the first known clip:
    opening a new clip and then rewatching a known one moves the known
    clip to the top, burying the new clip below it. The prefix rule
    stopped at the rewatched clip and missed the new one forever
    (observed 2026-12-25); the boundary rule still counts it because
    deeper known clips sit below it.

    - `previous_ids=None` (no baseline yet, first successful poll) or
      an empty previous snapshot: no events.
    - Previous snapshot non-empty but zero overlap with `current`
      (history cleared, depth changed drastically, very long outage):
      no events; the caller treats this poll as a baseline reset
      instead of flooding today with old clips.
    - Rewatching known clips only: no unknown clips before the
      boundary, so rewatches are not counted.
    - Accepted trade-off: if every known clip sits above a new clip
      (previous snapshot had a single clip that was rewatched after
      the new one, or depth narrowed drastically), the new clip is
      after the boundary and is missed. That is the price of never
      flooding old clips when the window widens.
    """
    if not previous_ids:
        return []
    previous = set(previous_ids)
    boundary = -1
    for index, clip in enumerate(current):
        if clip.video_id in previous:
            boundary = index
    if boundary < 0:
        return []
    return [clip for clip in current[:boundary] if clip.video_id not in previous]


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
