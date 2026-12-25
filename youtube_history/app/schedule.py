"""Variable poll frequency by time of day (poll_schedule option).

Each schedule line is "HH:MM-HH:MM=minutes", e.g. "22:30-06:00=60".
Rules (user-approved design):
- Empty schedule = fixed poll_minutes (previous behaviour).
- Hours not covered by any frame fall back to poll_minutes.
- Frames may wrap past midnight (start > end). Start is inclusive,
  end is exclusive.
- Overlapping frames: the first listed wins.
- Malformed lines are skipped with a warning; other frames still work.
- Minutes outside [5, 1440] are clamped, with a warning (the user's
  intent is clear, so the frame is kept rather than dropped).

Times are local wall-clock in the same timezone as the recorded
seen_at timestamps; this module works on naive minute-of-day values
plus aware datetimes supplied by the caller.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

MIN_MINUTES = 5
MAX_MINUTES = 1440
_MINUTES_PER_DAY = 24 * 60

_LINE_RE = re.compile(
    r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*=\s*(\d+)\s*$"
)


@dataclass(frozen=True)
class Frame:
    start: int  # minute of day, inclusive
    end: int  # minute of day, exclusive; < start means wraps midnight
    minutes: int
    raw: str

    def covers(self, minute_of_day: int) -> bool:
        if self.start < self.end:
            return self.start <= minute_of_day < self.end
        return minute_of_day >= self.start or minute_of_day < self.end

    def covered_minutes(self):
        minute = self.start
        while minute != self.end:
            yield minute
            minute = (minute + 1) % _MINUTES_PER_DAY


def parse_schedule(lines) -> tuple[list[Frame], list[str]]:
    """Parse poll_schedule lines -> (frames, warnings).

    Warnings describe every skipped line, clamped value and overlap so
    the caller can log them once at startup.
    """
    frames: list[Frame] = []
    warnings: list[str] = []
    claimed: set[int] = set()
    for line in lines or []:
        raw = str(line).strip()
        if not raw:
            continue
        match = _LINE_RE.match(raw)
        if not match:
            warnings.append(
                f"poll_schedule: skipping malformed line {raw!r} "
                '(expected "HH:MM-HH:MM=minutes", e.g. "22:30-06:00=60")'
            )
            continue
        start_h, start_m, end_h, end_m, minutes = (int(g) for g in match.groups())
        if start_h > 23 or end_h > 23 or start_m > 59 or end_m > 59:
            warnings.append(
                f"poll_schedule: skipping line {raw!r}: invalid time of day"
            )
            continue
        start = start_h * 60 + start_m
        end = end_h * 60 + end_m
        if start == end:
            warnings.append(
                f"poll_schedule: skipping line {raw!r}: start equals end "
                "(empty frame; use poll_minutes for a fixed interval)"
            )
            continue
        clamped = max(MIN_MINUTES, min(MAX_MINUTES, minutes))
        if clamped != minutes:
            warnings.append(
                f"poll_schedule: line {raw!r}: interval {minutes} min "
                f"clamped to {clamped} min (allowed {MIN_MINUTES}-{MAX_MINUTES})"
            )
            minutes = clamped
        frame = Frame(start=start, end=end, minutes=minutes, raw=raw)
        overlap = [m for m in frame.covered_minutes() if m in claimed]
        if overlap:
            warnings.append(
                f"poll_schedule: frame {raw!r} overlaps an earlier frame; "
                "the first listed frame wins in the overlapping hours"
            )
        claimed.update(frame.covered_minutes())
        frames.append(frame)
    return frames, warnings


def _minute_of_day(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def interval_at(frames: list[Frame], moment: datetime, fallback_minutes: int) -> int:
    """Poll interval (minutes) in effect at `moment`."""
    minute = _minute_of_day(moment)
    for frame in frames:
        if frame.covers(minute):
            return frame.minutes
    return fallback_minutes


def next_boundary_after(
    frames: list[Frame], moment: datetime, fallback_minutes: int
) -> datetime | None:
    """Next moment > `moment` where the effective interval changes.

    Only boundaries that actually change the interval count (a frame
    shadowed by an earlier overlapping frame, or one equal to the
    fallback, does not force an early wake-up).
    """
    if not frames:
        return None
    boundary_minutes = sorted({f.start for f in frames} | {f.end for f in frames})
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    for day_offset in (0, 1):
        for boundary in boundary_minutes:
            candidate = midnight + timedelta(days=day_offset, minutes=boundary)
            if candidate <= moment:
                continue
            before = interval_at(
                frames, candidate - timedelta(seconds=1), fallback_minutes
            )
            at = interval_at(frames, candidate, fallback_minutes)
            if before != at:
                return candidate
    return None


def sleep_seconds(
    frames: list[Frame], moment: datetime, fallback_minutes: int
) -> float:
    """How long to sleep after a poll finishing at `moment`.

    The current frame's interval, capped at the next frame boundary so
    a long night sleep wakes (and polls) exactly when the next frame
    starts instead of overshooting into it.
    """
    interval = interval_at(frames, moment, fallback_minutes) * 60
    boundary = next_boundary_after(frames, moment, fallback_minutes)
    if boundary is not None:
        until_boundary = (boundary - moment).total_seconds()
        if 0 < until_boundary < interval:
            return until_boundary
    return float(interval)
