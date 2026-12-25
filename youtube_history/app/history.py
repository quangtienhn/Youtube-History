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


def _is_valid_suffix(ids: list[str], previous_ids: list[str]) -> bool:
    """True if `ids` can be the unwatched suffix below the watched top-k.

    Unwatched known clips keep their previous relative order, so the
    known clips in the suffix must be a subsequence of the previous
    snapshot. Unknown clips may only appear as a tail after them:
    widening history_depth lets older clips enter the window below
    every previously known clip (regression 2026-12-25: depth
    100 -> 200 flooded ~90 old clips under set-difference). An
    unknown clip followed by a known one means the unknown clip was
    watched (it jumped above known clips), so that split is invalid.
    Deleted clips and depth truncation only remove suffix entries,
    which keeps the suffix valid.
    """
    previous = set(previous_ids)
    pointer = 0
    in_unknown_tail = False
    for video_id in ids:
        if video_id not in previous:
            in_unknown_tail = True
            continue
        if in_unknown_tail:
            return False
        while pointer < len(previous_ids) and previous_ids[pointer] != video_id:
            pointer += 1
        if pointer >= len(previous_ids):
            return False  # known clip out of previous order: it moved
        pointer += 1
    return True


def watched_split(previous_ids: list[str] | None,
                  current: list[Clip]) -> int | None:
    """Split k: top-k of `current` were watched since the last poll.

    Order-based recording (v0.6.0, user design 2026-12-25): show the
    exact order of clips watched between poll milestones, including
    rewatches, instead of only first-seen clips.

    Model: clips watched since the last poll move to the top of the
    history in reverse watch order; unwatched clips keep their
    previous relative order below them. So k is the smallest split
    whose suffix C[k:] is a valid unwatched suffix (see
    `_is_valid_suffix`).

    Smallest, not largest: with no watches k=0 already qualifies,
    and the largest k would flood today with the whole history. The
    price is inherent ambiguity, not a bug: a rewatch sequence that
    restores the previous order (rewatching the top clip, or
    watching b then a when P=[a,b,...]) is indistinguishable from
    fewer/no watches and is under-counted. Identical adjacent
    rewatches of one clip collapse to a single history entry anyway.

    Returns None when there is no usable baseline: first poll
    (`previous_ids` None/empty) or zero overlap (history cleared /
    account changed) — the caller records nothing and re-baselines.
    """
    if not previous_ids:
        return None
    current_ids = [c.video_id for c in current]
    if not set(previous_ids) & set(current_ids):
        return None
    for k in range(len(current_ids) + 1):
        if _is_valid_suffix(current_ids[k:], previous_ids):
            return k
    return len(current_ids)  # unreachable: empty suffix always valid


def detect_watched_events(previous_ids: list[str] | None,
                          current: list[Clip]) -> list[Clip]:
    """Clips watched since the previous snapshot, chronological order.

    Top-k of `current` (newest first) reversed, so events are
    recorded in the order they were watched within the poll
    interval. Rewatches are events again; the events table has no
    uniqueness constraint on video_id. No baseline / no overlap:
    no events (baseline reset).
    """
    k = watched_split(previous_ids, current)
    if not k:
        return []
    return list(reversed(current[:k]))


SNAPSHOT_DEBUG_HEAD = 15


def snapshot_debug(previous_ids: list[str] | None, current: list[Clip],
                   watched_clips: list[Clip], taken_at: str,
                   channels: dict[str, str] | None = None) -> dict:
    """Diagnostic view of one poll's history snapshot.

    Head clips are classified "watched_since_last_poll" (top-k,
    recorded this poll, rewatches included), "unchanged" (suffix
    keeping previous relative order), "baseline" (first poll) or
    "no_overlap" (baseline reset). A clip absent from `head`
    entirely means yt-dlp's history feed did not return it.
    `split_k` is the detected watched count; `boundary_position`
    keeps the old field name for the panel summary (= split_k).
    """
    channels = channels or {}
    watched_ids = {c.video_id for c in watched_clips}
    k = watched_split(previous_ids, current)
    head = []
    for index, clip in enumerate(current[:SNAPSHOT_DEBUG_HEAD]):
        if not previous_ids:
            classification = "baseline"
        elif k is None:
            classification = "no_overlap"
        elif clip.video_id in watched_ids and index < k:
            classification = "watched_since_last_poll"
        else:
            classification = "unchanged"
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
        "new_events": len(watched_clips),
        "previous_entries": len(previous_ids) if previous_ids else 0,
        "split_k": k,
        "boundary_index": (k - 1) if k else -1,
        "boundary_position": k,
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
