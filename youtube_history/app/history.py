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


def boundary_index(previous_ids: list[str] | None, current: list[Clip]) -> int:
    """Deepest index in `current` already in the previous snapshot.

    -1 when there is no previous snapshot or no overlap. This is the
    same boundary `detect_new_events` uses; exposed for diagnostics.
    """
    if not previous_ids:
        return -1
    previous = set(previous_ids)
    boundary = -1
    for index, clip in enumerate(current):
        if clip.video_id in previous:
            boundary = index
    return boundary


SNAPSHOT_DEBUG_HEAD = 15


def snapshot_debug(previous_ids: list[str] | None, current: list[Clip],
                   new_clips: list[Clip], taken_at: str,
                   channels: dict[str, str] | None = None) -> dict:
    """Diagnostic view of one poll's history snapshot (no logic change).

    Head clips are classified so a missing recording can be told
    apart: "new" (recorded this poll), "known" (already in the
    previous snapshot — a rewatch is not counted again),
    "unknown_below_boundary" (unknown but below the deepest known
    clip, so the boundary rule dropped it), "baseline" (first poll)
    or "no_overlap" (baseline reset). A clip absent from `head`
    entirely means yt-dlp's history feed did not return it.
    """
    channels = channels or {}
    new_ids = {c.video_id for c in new_clips}
    previous = set(previous_ids or [])
    boundary = boundary_index(previous_ids, current)
    head = []
    for index, clip in enumerate(current[:SNAPSHOT_DEBUG_HEAD]):
        if clip.video_id in new_ids:
            classification = "new"
        elif not previous_ids:
            classification = "baseline"
        elif boundary < 0:
            classification = "no_overlap"
        elif clip.video_id in previous:
            classification = "known"
        else:
            classification = "unknown_below_boundary"
        head.append({
            "position": index + 1,
            "video_id": clip.video_id,
            "title": clip.title,
            "channel": clip.channel or channels.get(clip.video_id, ""),
            "url": clip.url,
            "classification": classification,
        })
    return {
        "taken_at": taken_at,
        "entries": len(current),
        "new_events": len(new_clips),
        "previous_entries": len(previous_ids) if previous_ids else 0,
        "boundary_index": boundary,
        "boundary_position": boundary + 1 if boundary >= 0 else None,
        "head": head,
    }


def suspicious_snapshot(previous_ids: list[str] | None,
                        current_count: int) -> str | None:
    """Why this poll must not overwrite the snapshot, or None if fine.

    Snapshot poisoning guard (2026-12-25): several recently watched
    clips were already "known" in the snapshot without ever being
    recorded, while polls reported OK. The plausible path is a poll
    whose yt-dlp feed came back empty or drastically truncated: it
    overwrote the good snapshot, and the next full poll then diffed
    against the poisoned one and swallowed clips as baseline/known.
    Entry counts follow history_depth (the reporting install runs
    depth 50, so ~49 entries is expected, not shrinkage), so the
    guard is relative to the previous snapshot and only a collapse
    is rejected:

    - 0 entries: always suspicious (an empty snapshot would make the
      next poll swallow everything as already-known).
    - Fewer than half the previous snapshot, when the previous
      snapshot had at least 20 entries.

    A rejected poll records nothing and keeps the last good snapshot,
    so the next healthy poll diffs against it and catches up.
    """
    if current_count <= 0:
        return "yt-dlp returned 0 history entries"
    previous_count = len(previous_ids or [])
    if previous_count >= 20 and current_count * 2 < previous_count:
        return (f"yt-dlp returned {current_count} history entries, "
                f"less than half of the previous snapshot ({previous_count})")
    return None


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
