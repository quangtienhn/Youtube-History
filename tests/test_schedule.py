import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo

    SAIGON = ZoneInfo("Asia/Saigon")
except Exception:
    SAIGON = timezone(timedelta(hours=7))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.schedule import interval_at, next_boundary_after, parse_schedule, sleep_seconds

EXAMPLE = ["22:30-06:00=60", "06:00-16:30=15", "16:30-22:30=5"]
FALLBACK = 10


def at(hour, minute=0, second=0, day=25):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=SAIGON)


class ParseTest(unittest.TestCase):
    def test_example_frames(self):
        frames, warnings = parse_schedule(EXAMPLE)
        self.assertEqual(len(frames), 3)
        self.assertEqual(warnings, [])
        self.assertEqual([f.minutes for f in frames], [60, 15, 5])

    def test_empty_schedule(self):
        self.assertEqual(parse_schedule([]), ([], []))
        self.assertEqual(parse_schedule(None), ([], []))
        self.assertEqual(parse_schedule(["", "  "]), ([], []))

    def test_spaces_tolerated(self):
        frames, warnings = parse_schedule([" 22:30 - 06:00 = 60 "])
        self.assertEqual(len(frames), 1)
        self.assertEqual(warnings, [])

    def test_malformed_lines_skipped_others_kept(self):
        frames, warnings = parse_schedule(
            ["garbage", "25:00-26:00=10", "06:00-16:30", "06:00-06:00=10",
             "16:30-22:30=5"]
        )
        self.assertEqual([f.raw for f in frames], ["16:30-22:30=5"])
        self.assertEqual(len(warnings), 4)
        for bad in ("garbage", "25:00-26:00=10", "06:00-16:30", "06:00-06:00=10"):
            self.assertTrue(any(bad in w for w in warnings), bad)

    def test_minutes_clamped_with_warning(self):
        frames, warnings = parse_schedule(["16:30-22:30=3", "22:30-06:00=9999"])
        self.assertEqual([f.minutes for f in frames], [5, 1440])
        self.assertEqual(len(warnings), 2)
        self.assertIn("clamped to 5", warnings[0])
        self.assertIn("clamped to 1440", warnings[1])

    def test_overlap_warns(self):
        frames, warnings = parse_schedule(["06:00-12:00=15", "10:00-18:00=5"])
        self.assertEqual(len(frames), 2)
        self.assertEqual(len(warnings), 1)
        self.assertIn("overlaps", warnings[0])


class IntervalTest(unittest.TestCase):
    def setUp(self):
        self.frames, _ = parse_schedule(EXAMPLE)

    def test_inside_frames(self):
        self.assertEqual(interval_at(self.frames, at(23, 0), FALLBACK), 60)
        self.assertEqual(interval_at(self.frames, at(3, 0), FALLBACK), 60)
        self.assertEqual(interval_at(self.frames, at(9, 0), FALLBACK), 15)
        self.assertEqual(interval_at(self.frames, at(20, 0), FALLBACK), 5)

    def test_wrap_midnight(self):
        self.assertEqual(interval_at(self.frames, at(22, 45), FALLBACK), 60)
        self.assertEqual(interval_at(self.frames, at(0, 0), FALLBACK), 60)
        self.assertEqual(interval_at(self.frames, at(5, 59), FALLBACK), 60)

    def test_boundary_start_inclusive_end_exclusive(self):
        self.assertEqual(interval_at(self.frames, at(6, 0), FALLBACK), 15)
        self.assertEqual(interval_at(self.frames, at(16, 30), FALLBACK), 5)
        self.assertEqual(interval_at(self.frames, at(22, 30), FALLBACK), 60)
        self.assertEqual(interval_at(self.frames, at(16, 29), FALLBACK), 15)

    def test_uncovered_hours_fall_back(self):
        frames, _ = parse_schedule(["22:30-06:00=60"])
        self.assertEqual(interval_at(frames, at(12, 0), FALLBACK), FALLBACK)
        self.assertEqual(interval_at(frames, at(23, 0), FALLBACK), 60)

    def test_empty_schedule_always_fallback(self):
        self.assertEqual(interval_at([], at(20, 0), FALLBACK), FALLBACK)

    def test_overlap_first_listed_wins(self):
        frames, _ = parse_schedule(["06:00-12:00=15", "10:00-18:00=5"])
        self.assertEqual(interval_at(frames, at(11, 0), FALLBACK), 15)
        self.assertEqual(interval_at(frames, at(13, 0), FALLBACK), 5)


class BoundarySleepTest(unittest.TestCase):
    def setUp(self):
        self.frames, _ = parse_schedule(EXAMPLE)

    def test_sleep_capped_at_boundary(self):
        # 05:30 in the 60-min night frame: wake at 06:00, not 06:30.
        self.assertEqual(sleep_seconds(self.frames, at(5, 30), FALLBACK), 30 * 60)

    def test_sleep_full_interval_inside_frame(self):
        self.assertEqual(sleep_seconds(self.frames, at(9, 0), FALLBACK), 15 * 60)
        self.assertEqual(sleep_seconds(self.frames, at(20, 0), FALLBACK), 5 * 60)
        self.assertEqual(sleep_seconds(self.frames, at(23, 0), FALLBACK), 60 * 60)

    def test_sleep_capped_entering_fast_frame(self):
        # 16:20 in the 15-min day frame: wake at 16:30 boundary.
        self.assertEqual(sleep_seconds(self.frames, at(16, 20), FALLBACK), 10 * 60)

    def test_sleep_empty_schedule(self):
        self.assertEqual(sleep_seconds([], at(9, 0), FALLBACK), FALLBACK * 60)
        self.assertIsNone(next_boundary_after([], at(9, 0), FALLBACK))

    def test_next_boundary_wraps_to_next_day(self):
        boundary = next_boundary_after(self.frames, at(23, 0), FALLBACK)
        self.assertEqual(boundary, at(6, 0, day=26))

    def test_boundary_equal_to_fallback_does_not_wake(self):
        frames, _ = parse_schedule(["06:00-16:30=10"])  # == fallback
        self.assertIsNone(next_boundary_after(frames, at(5, 0), FALLBACK))
        self.assertEqual(sleep_seconds(frames, at(5, 55), FALLBACK), 10 * 60)

    def test_shadowed_boundary_does_not_wake(self):
        frames, _ = parse_schedule(["06:00-18:00=15", "10:00-12:00=5"])
        # 10:00/12:00 are shadowed by the first frame; next real change 18:00.
        self.assertEqual(
            next_boundary_after(frames, at(9, 0), FALLBACK), at(18, 0)
        )


if __name__ == "__main__":
    unittest.main()
