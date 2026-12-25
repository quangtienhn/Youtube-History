"""Tests for the experimental My Activity extraction spike (pure parts)."""
import sys
import unittest
from datetime import date, datetime, time as dtime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.myactivity import (  # noqa: E402
    Cooldown,
    clean_title,
    detect_challenge,
    filter_since,
    parse_date_header,
    parse_time_text,
    reached_cutoff,
    rows_from_raw,
    video_id_from_url,
)

TODAY = date(2026, 12, 25)


class VideoIdTest(unittest.TestCase):
    def test_watch_url(self):
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=abcDEF123_-"),
            "abcDEF123_-",
        )

    def test_watch_url_extra_params(self):
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=abcDEF123_-&t=42s"),
            "abcDEF123_-",
        )

    def test_shorts_and_short_link(self):
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/shorts/abcDEF123_-"),
            "abcDEF123_-",
        )
        self.assertEqual(
            video_id_from_url("https://youtu.be/abcDEF123_-"), "abcDEF123_-"
        )

    def test_search_and_channel_links_have_no_video_id(self):
        self.assertIsNone(
            video_id_from_url(
                "https://www.youtube.com/results?search_query=nhac+tre"
            )
        )
        self.assertIsNone(
            video_id_from_url("https://www.youtube.com/channel/UCxxxxxxxx")
        )
        self.assertIsNone(video_id_from_url(""))
        self.assertIsNone(video_id_from_url("not a url"))


class DateHeaderTest(unittest.TestCase):
    def test_relative_vi_en(self):
        self.assertEqual(parse_date_header("Hôm nay", TODAY), TODAY)
        self.assertEqual(parse_date_header("Today", TODAY), TODAY)
        self.assertEqual(parse_date_header("Hôm qua", TODAY), date(2026, 12, 24))
        self.assertEqual(parse_date_header("Yesterday", TODAY), date(2026, 12, 24))

    def test_weekday_prefix(self):
        self.assertEqual(
            parse_date_header("Thứ Năm, 25 thg 12, 2026", TODAY), TODAY
        )
        self.assertEqual(
            parse_date_header("Thursday, Dec 25, 2026", TODAY), TODAY
        )

    def test_explicit_vi(self):
        self.assertEqual(parse_date_header("25 thg 12, 2026", TODAY), TODAY)
        self.assertEqual(
            parse_date_header("25 tháng 12 năm 2026", TODAY), TODAY
        )
        self.assertEqual(parse_date_header("25/12/2026", TODAY), TODAY)

    def test_explicit_en(self):
        self.assertEqual(parse_date_header("Dec 25, 2026", TODAY), TODAY)
        self.assertEqual(parse_date_header("December 25, 2026", TODAY), TODAY)
        self.assertEqual(parse_date_header("25 Dec 2026", TODAY), TODAY)

    def test_unknown_returns_none(self):
        self.assertIsNone(parse_date_header("", TODAY))
        self.assertIsNone(parse_date_header("Tuần trước", TODAY))
        self.assertIsNone(parse_date_header("32 thg 13, 2026", TODAY))


class TimeTextTest(unittest.TestCase):
    def test_24h_with_detail_suffix(self):
        self.assertEqual(parse_time_text("12:48 · Chi tiết"), dtime(12, 48))

    def test_am_pm_and_vi_markers(self):
        self.assertEqual(parse_time_text("7:05 PM"), dtime(19, 5))
        self.assertEqual(parse_time_text("7:05 CH"), dtime(19, 5))
        self.assertEqual(parse_time_text("12:05 AM"), dtime(0, 5))
        self.assertEqual(parse_time_text("12:05 SA"), dtime(0, 5))

    def test_invalid(self):
        self.assertIsNone(parse_time_text(""))
        self.assertIsNone(parse_time_text("không có giờ"))
        self.assertIsNone(parse_time_text("25:99"))


class RowsFromRawTest(unittest.TestCase):
    RAW = [
        {  # watch row, Vietnamese UI (user screenshot shape)
            "href": "https://www.youtube.com/watch?v=videoAAA111",
            "title": "Đã xem Dòng Thời Gian - Nguyễn Hải Phong",
            "channel": "NHP Entertainment",
            "date_header": "Hôm nay",
            "time_text": "12:48",
        },
        {  # search row: must be filtered out by link shape
            "href": "https://www.youtube.com/results?search_query=dong+thoi+gian",
            "title": "Đã tìm kiếm dòng thời gian",
            "channel": "",
            "date_header": "Hôm nay",
            "time_text": "12:47",
        },
        {  # rewatch of the same clip at another time: separate row
            "href": "https://www.youtube.com/watch?v=videoAAA111",
            "title": "Đã xem Dòng Thời Gian - Nguyễn Hải Phong",
            "channel": "NHP Entertainment",
            "date_header": "Hôm qua",
            "time_text": "21:03",
        },
        {  # duplicate of first row (scroll re-read): deduped
            "href": "https://www.youtube.com/watch?v=videoAAA111",
            "title": "Đã xem Dòng Thời Gian - Nguyễn Hải Phong",
            "channel": "NHP Entertainment",
            "date_header": "Hôm nay",
            "time_text": "12:48",
        },
        {  # unparseable date: dropped, never guessed
            "href": "https://www.youtube.com/watch?v=videoBBB222",
            "title": "Watched Something",
            "channel": "Chan",
            "date_header": "Tuần trước",
            "time_text": "10:00",
        },
    ]

    def test_filter_dedupe_and_order(self):
        rows = rows_from_raw(self.RAW, TODAY)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].watched_at, datetime(2026, 12, 25, 12, 48))
        self.assertEqual(rows[0].title, "Dòng Thời Gian - Nguyễn Hải Phong")
        self.assertEqual(rows[0].channel, "NHP Entertainment")
        self.assertEqual(rows[1].watched_at, datetime(2026, 12, 24, 21, 3))

    def test_clean_title(self):
        self.assertEqual(clean_title("Đã xem  A  B "), "A B")
        self.assertEqual(clean_title("Watched A B"), "A B")
        self.assertEqual(clean_title("A B"), "A B")


class CutoffTest(unittest.TestCase):
    def setUp(self):
        self.rows = rows_from_raw(RowsFromRawTest.RAW, TODAY)
        self.cutoff = datetime(2026, 12, 24, 0, 0)  # start of yesterday

    def test_reached_cutoff(self):
        self.assertFalse(reached_cutoff(self.rows, self.cutoff))
        older = rows_from_raw(
            [{
                "href": "https://www.youtube.com/watch?v=videoCCC333",
                "title": "Đã xem Cũ",
                "channel": "",
                "date_header": "23 thg 12, 2026",
                "time_text": "22:00",
            }],
            TODAY,
        )
        self.assertTrue(reached_cutoff(self.rows + older, self.cutoff))

    def test_filter_since(self):
        kept = filter_since(self.rows, datetime(2026, 12, 25, 0, 0))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].watched_at, datetime(2026, 12, 25, 12, 48))


class ChallengeTest(unittest.TestCase):
    def test_accounts_redirect(self):
        self.assertTrue(detect_challenge(
            "https://accounts.google.com/signin/v2/identifier", "Sign in", {}))

    def test_password_or_captcha_flags(self):
        self.assertTrue(detect_challenge(
            "https://myactivity.google.com/product/youtube", "My Activity",
            {"has_password": True}))
        self.assertTrue(detect_challenge(
            "https://myactivity.google.com/product/youtube", "My Activity",
            {"has_captcha": True}))

    def test_normal_page(self):
        self.assertFalse(detect_challenge(
            "https://myactivity.google.com/product/youtube",
            "Hoạt động của tôi", {"has_password": False, "has_captcha": False}))


class CooldownTest(unittest.TestCase):
    def test_cooldown_window(self):
        cd = Cooldown(seconds=600)
        self.assertEqual(cd.check(now=1000.0), 0.0)
        cd.mark(now=1000.0)
        self.assertAlmostEqual(cd.check(now=1100.0), 500.0)
        self.assertEqual(cd.check(now=1600.0), 0.0)
        self.assertEqual(cd.check(now=9999.0), 0.0)


if __name__ == "__main__":
    unittest.main()
