"""Tests for the experimental My Activity extraction spike."""
import asyncio
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, time as dtime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.myactivity import (  # noqa: E402
    MYACTIVITY_URL,
    WARMUP_URL,
    Cooldown,
    MyActivityExtractor,
    cookie_domain_counts,
    analyze_raw,
    build_debug,
    classify_warmup_signin,
    clean_title,
    cookie_names_by_domain,
    key_cookie_presence,
    sanitize_link,
    detect_challenge,
    detect_welcome_shell,
    filter_since,
    find_date_in_text,
    parse_date_header,
    parse_time_text,
    reached_cutoff,
    rows_from_raw,
    sanitize_url,
    should_load_more,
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

    def test_host_variants_and_live(self):
        for url in (
            "https://youtube.com/watch?v=abcDEF123_-",
            "https://m.youtube.com/watch?v=abcDEF123_-",
            "https://music.youtube.com/watch?v=abcDEF123_-",
            "https://www.youtube.com/live/abcDEF123_-",
            "https://www.youtube.com/shorts/abcDEF123_-?feature=share",
        ):
            self.assertEqual(video_id_from_url(url), "abcDEF123_-", url)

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

    def test_duration_before_watch_time_is_skipped(self):
        # Thumbnail duration "5:03" appears before the watch time.
        self.assertEqual(
            parse_time_text("5:03 Đã xem Clip 12:48 · Chi tiết"),
            dtime(12, 48),
        )


class DateInTextTest(unittest.TestCase):
    def test_finds_date_inside_ancestor_text(self):
        self.assertEqual(
            find_date_in_text("Hoạt động Hôm nay Đã xem Clip", TODAY), TODAY)
        self.assertEqual(
            find_date_in_text("x 24 thg 12, 2026 y", TODAY), date(2026, 12, 24))
        self.assertEqual(
            find_date_in_text("Dec 23, 2026 something", TODAY), date(2026, 12, 23))

    def test_no_date_returns_none(self):
        self.assertIsNone(find_date_in_text("không có ngày", TODAY))
        self.assertIsNone(find_date_in_text("", TODAY))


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


class AnalyzeRawDebugTest(unittest.TestCase):
    def test_dropped_reasons_counted(self):
        raw = [
            {"href": "https://www.youtube.com/results?search_query=x",
             "title": "tìm", "date_header": "Hôm nay", "time_text": "10:00"},
            {"href": "https://www.youtube.com/watch?v=videoAAA111",
             "title": "Đã xem A", "date_header": "", "date_text": "",
             "time_text": "10:00"},
            {"href": "https://www.youtube.com/watch?v=videoBBB222",
             "title": "Đã xem B", "date_header": "Tuần trước", "date_text": "",
             "time_text": "10:00"},
            {"href": "https://www.youtube.com/watch?v=videoCCC333",
             "title": "Đã xem C", "date_header": "Hôm nay", "time_text": ""},
            {"href": "https://www.youtube.com/watch?v=videoDDD444",
             "title": "Đã xem D", "date_header": "20 thg 12, 2026",
             "time_text": "10:00"},
            {"href": "https://www.youtube.com/watch?v=videoEEE555",
             "title": "Đã xem E", "date_header": "Hôm nay",
             "time_text": "11:00"},
            {"href": "https://www.youtube.com/watch?v=videoEEE555",
             "title": "Đã xem E", "date_header": "Hôm nay",
             "time_text": "11:00"},
        ]
        rows, dropped = analyze_raw(raw, TODAY, datetime(2026, 12, 24))
        self.assertEqual(len(rows), 2)  # D (older, kept pre-filter) + E
        self.assertEqual(dropped, {
            "not_watch_link": 1, "no_date_header": 1,
            "unparseable_date": 1, "no_time": 1,
            "older_than_cutoff": 1, "duplicate": 1,
        })

    def test_date_text_fallback_rescues_row(self):
        raw = [{
            "href": "https://www.youtube.com/watch?v=videoAAA111",
            "title": "Đã xem A", "date_header": "",
            "date_text": "Hôm qua", "time_text": "21:03",
        }]
        rows, dropped = analyze_raw(raw, TODAY)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].watched_at, datetime(2026, 12, 24, 21, 3))
        self.assertEqual(dropped["no_date_header"], 0)

    def test_build_debug_sanitizes_url(self):
        debug = build_debug(
            {
                "url": "https://myactivity.google.com/product/youtube?token=SECRET",
                "title": "Hoạt động của tôi",
                "total_anchors": 42, "watch_links": 7,
                "heading_count": 2, "headings": ["Hôm nay", "Hôm qua"],
                "body_text_length": 1234, "consent_present": True,
            },
            {"no_time": 3},
        )
        self.assertEqual(
            debug["url"], "https://myactivity.google.com/product/youtube")
        self.assertNotIn("SECRET", str(debug))
        self.assertEqual(debug["watch_links"], 7)
        self.assertEqual(debug["dropped"]["no_time"], 3)
        self.assertEqual(debug["dropped"]["duplicate"], 0)
        self.assertTrue(debug["consent_present"])

    def test_sanitize_url(self):
        self.assertEqual(sanitize_url(""), "")
        self.assertEqual(
            sanitize_url("https://accounts.google.com/signin?x=1"),
            "https://accounts.google.com/signin",
        )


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


class YearlessDateHeaderTest(unittest.TestCase):
    """Verified real headers carry no year: "9 tháng 12"."""

    def test_vi_yearless(self):
        self.assertEqual(parse_date_header("9 tháng 12", TODAY), date(2026, 12, 9))
        self.assertEqual(parse_date_header("10 tháng 11", TODAY), date(2026, 11, 10))
        self.assertEqual(parse_date_header("24 thg 12", TODAY), date(2026, 12, 24))

    def test_en_yearless(self):
        self.assertEqual(parse_date_header("Dec 9", TODAY), date(2026, 12, 9))
        self.assertEqual(parse_date_header("December 9", TODAY), date(2026, 12, 9))
        self.assertEqual(parse_date_header("9 Dec", TODAY), date(2026, 12, 9))

    def test_year_rollover(self):
        jan = date(2027, 1, 5)
        self.assertEqual(parse_date_header("10 tháng 11", jan), date(2026, 11, 10))
        self.assertEqual(parse_date_header("Dec 9", jan), date(2026, 12, 9))
        self.assertEqual(parse_date_header("3 tháng 1", jan), date(2027, 1, 3))

    def test_invalid_yearless(self):
        self.assertIsNone(parse_date_header("32 tháng 13", TODAY))
        self.assertIsNone(parse_date_header("Foo 9", TODAY))


class RealCardShapeTest(unittest.TestCase):
    def test_title_play_anchor_dedupe_and_suffix(self):
        raw = [
            {"href": "https://www.youtube.com/watch?v=videoAAA111",
             "title": "Dòng Thời Gian (Mở trong thẻ mới)",
             "channel": "NHP Entertainment", "date_header": "Hôm nay",
             "time_text": "12:48 •", "card_text": "Đã xem Dòng Thời Gian"},
            {  # thumbnail/play anchor of the same card, if it slips through
             "href": "https://www.youtube.com/watch?v=videoAAA111",
             "title": "Phát video Dòng Thời Gian 5:03",
             "channel": "", "date_header": "Hôm nay",
             "time_text": "12:48 •", "card_text": ""},
        ]
        rows, dropped = analyze_raw(raw, TODAY, datetime(2026, 12, 24))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].title, "Dòng Thời Gian")
        self.assertEqual(dropped["duplicate"], 1)

    def test_doubled_title_cleaned(self):
        self.assertEqual(
            clean_title("Bài Hát Hay Bài Hát Hay (Mở trong thẻ mới)"),
            "Bài Hát Hay")
        self.assertEqual(clean_title("Song (Opens in new tab)"), "Song")
        self.assertEqual(clean_title("Đã xem Song Song"), "Song Song")

    def test_ad_row_time_selection(self):
        # Ad-like card: extra "Đã xem lúc 15:37" line, card time 22:37.
        self.assertEqual(
            parse_time_text("Đã xem Quảng cáo Đã xem lúc 15:37 22:37 • Chi tiết"),
            dtime(22, 37))
        self.assertEqual(
            parse_time_text("Watched Ad Watched at 3:37 PM 10:37 PM • Details"),
            dtime(22, 37))
        raw = [{
            "href": "https://www.youtube.com/watch?v=videoAD1234",
            "title": "Quảng cáo", "channel": "", "date_header": "9 tháng 12",
            "time_text": "",  # JS bullet match missed; card text fallback
            "card_text": "Đã xem Quảng cáo Đã xem lúc 15:37 22:37 • Chi tiết",
        }]
        rows, _ = analyze_raw(raw, TODAY, datetime(2026, 12, 1))
        self.assertEqual(rows[0].watched_at, datetime(2026, 12, 9, 22, 37))

    def test_search_row_excluded_by_href(self):
        raw = [{
            "href": "https://www.youtube.com/results?search_query=nhac",
            "title": "nhac", "channel": "", "date_header": "Hôm nay",
            "time_text": "12:47 •", "card_text": "Đã tìm kiếm nhac",
        }]
        rows, dropped = analyze_raw(raw, TODAY, datetime(2026, 12, 24))
        self.assertEqual(rows, [])
        self.assertEqual(dropped["not_watch_link"], 1)


class WelcomeShellTest(unittest.TestCase):
    def test_verified_shell(self):
        self.assertTrue(detect_welcome_shell(
            "https://myactivity.google.com/", "Welcome to My Activity",
            {"listitem_count": 0, "watch_links": 0, "total_anchors": 8,
             "body_text_length": 270}))

    def test_root_path_without_list(self):
        self.assertTrue(detect_welcome_shell(
            "https://myactivity.google.com", "My Activity",
            {"listitem_count": 0, "watch_links": 0}))

    def test_real_page_is_not_shell(self):
        self.assertFalse(detect_welcome_shell(
            "https://myactivity.google.com/product/youtube",
            "Nhật ký hoạt động trên YouTube",
            {"listitem_count": 100, "watch_links": 193}))
        self.assertFalse(detect_welcome_shell(
            "https://myactivity.google.com/product/youtube",
            "Nhật ký hoạt động trên YouTube",
            {"listitem_count": 0, "watch_links": 0}))


class LoadMoreLogicTest(unittest.TestCase):
    CUTOFF = datetime(2026, 12, 24, 0, 0)

    def test_clicks_while_oldest_within_cutoff(self):
        self.assertTrue(should_load_more(
            datetime(2026, 12, 25, 8, 0), self.CUTOFF, 0, True, 90))

    def test_stops_when_oldest_before_cutoff(self):
        self.assertFalse(should_load_more(
            datetime(2026, 12, 23, 23, 0), self.CUTOFF, 0, True, 90))

    def test_stops_at_click_cap_and_without_button(self):
        self.assertFalse(should_load_more(
            datetime(2026, 12, 25, 8, 0), self.CUTOFF, 3, True, 90))
        self.assertFalse(should_load_more(
            datetime(2026, 12, 25, 8, 0), self.CUTOFF, 0, False, 90))

    def test_no_rows_or_row_cap(self):
        self.assertFalse(should_load_more(None, self.CUTOFF, 0, True, 0))
        self.assertFalse(should_load_more(
            datetime(2026, 12, 25, 8, 0), self.CUTOFF, 0, True, 500))


class CookieCountsTest(unittest.TestCase):
    def test_counts_by_suffix_and_never_values(self):
        cookies = [
            {"name": "SID", "domain": ".google.com", "value": "SECRET1"},
            {"name": "HSID", "domain": "accounts.google.com", "value": "SECRET2"},
            {"name": "VISITOR", "domain": ".youtube.com", "value": "SECRET3"},
            {"name": "x", "domain": ".doubleclick.net", "value": "SECRET4"},
            "junk",
        ]
        counts = cookie_domain_counts(cookies)
        self.assertEqual(counts, {"google.com": 2, "youtube.com": 1,
                                  "other": 1, "total": 4})
        self.assertNotIn("SECRET", json.dumps(counts))


class DebugExtrasTest(unittest.TestCase):
    def test_warmup_cookies_ua_and_snippet_on_shell(self):
        payload = {
            "url": "https://myactivity.google.com/",
            "title": "Welcome to My Activity",
            "listitem_count": 0, "watch_links": 0,
            "user_agent": "Mozilla/5.0 HeadlessChrome/120",
            "webdriver": True,
            "text_snippet": "Welcome to My Activity Sign in " + "x" * 300,
        }
        extra = {
            "warmup": {"url": "https://www.youtube.com/feed/history?x=tok",
                       "title": "Lịch sử xem"},
            "cookie_counts": {"google.com": 5, "youtube.com": 9,
                              "other": 1, "total": 15},
        }
        debug = build_debug(payload, {}, 0, extra)
        self.assertEqual(debug["warmup_url"],
                         "https://www.youtube.com/feed/history")
        self.assertEqual(debug["cookie_counts"]["youtube.com"], 9)
        self.assertIn("HeadlessChrome", debug["user_agent"])
        self.assertTrue(debug["webdriver"])
        self.assertLessEqual(len(debug["text_snippet"]), 200)

    def test_snippet_suppressed_when_rows_rendered(self):
        payload = {
            "url": "https://myactivity.google.com/product/youtube",
            "title": "Nhật ký", "listitem_count": 100, "watch_links": 193,
            "text_snippet": "Đã xem clip riêng tư",
        }
        self.assertEqual(build_debug(payload, {})["text_snippet"], "")


class _FakeCall:
    """CDP call stub: warmup probe, cookies, then welcome probe."""

    def __init__(self, warmup_url, warmup_title):
        self.navigated = []
        self.warmup_url = warmup_url
        self.warmup_title = warmup_title
        self.evaluates = 0

    async def __call__(self, method, params=None):
        params = params or {}
        if method == "Page.navigate":
            self.navigated.append(params["url"])
            return {}
        if method == "Network.enable":
            return {}
        if method == "Network.getAllCookies":
            return {"cookies": [
                {"name": "SID", "domain": ".google.com", "value": "SECRET"},
                {"name": "V", "domain": ".youtube.com", "value": "SECRET"},
            ]}
        if method == "Runtime.evaluate":
            self.evaluates += 1
            if self.evaluates == 1:  # warmup probe
                payload = {"url": self.warmup_url, "title": self.warmup_title,
                           "listitem_count": 0, "watch_links": 0,
                           "has_password": "accounts.google.com" in self.warmup_url,
                           "has_captcha": False}
            else:  # My Activity probe: welcome shell
                payload = {"url": "https://myactivity.google.com/",
                           "title": "Welcome to My Activity",
                           "listitem_count": 0, "watch_links": 0,
                           "has_password": False, "has_captcha": False,
                           "text_snippet": "Welcome to My Activity"}
            return {"result": {"value": json.dumps(payload)}}
        return {}


def _run_extract(call):
    extractor = MyActivityExtractor(browser=None, now_fn=None)
    orig_sleep = asyncio.sleep

    async def fast_sleep(_seconds):
        await orig_sleep(0)

    asyncio.sleep = fast_sleep
    try:
        return asyncio.run(extractor._extract(
            call, TODAY, datetime(2026, 12, 24)))
    finally:
        asyncio.sleep = orig_sleep


class NavigationSequenceTest(unittest.TestCase):
    def test_youtube_first_then_myactivity(self):
        self.assertEqual(WARMUP_URL, "https://www.youtube.com/feed/history")
        call = _FakeCall(WARMUP_URL, "Lịch sử xem - YouTube")
        result = _run_extract(call)
        self.assertEqual(call.navigated, [MYACTIVITY_URL])
        self.assertEqual(result["status"], "not_signed_in")
        debug = result["debug"]
        self.assertEqual(debug["warmup_url"], WARMUP_URL)
        self.assertEqual(debug["cookie_counts"]["google.com"], 1)
        self.assertNotIn("SECRET", json.dumps(result))

    def test_dead_session_aborts_before_myactivity(self):
        call = _FakeCall(
            "https://accounts.google.com/v3/signin/identifier",
            "Đăng nhập - Tài khoản Google")
        result = _run_extract(call)
        self.assertEqual(result["status"], "session_dead")
        self.assertEqual(call.navigated, [])  # My Activity never opened
        self.assertIn("accounts.google.com", result["debug"]["warmup_url"])


class _FakeBrowser:
    def __init__(self, cookies_file):
        self.cookies_file = cookies_file


class CookieInjectionTest(unittest.TestCase):
    COOKIES_TXT = (
        "# Netscape HTTP Cookie File\n"
        "#HttpOnly_.google.com\tTRUE\t/\tTRUE\t1893456000\tSID\tSECRET1\n"
        ".youtube.com\tTRUE\t/\tTRUE\t0\tLOGIN_INFO\tSECRET2\n"
    )

    def _extractor(self, text):
        tmp = tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8")
        if text is not None:
            tmp.write(text)
        tmp.close()
        path = Path(tmp.name)
        if text is None:
            path.unlink()
        return MyActivityExtractor(
            browser=_FakeBrowser(path), now_fn=None)

    def test_batch_injection_counts_no_values_in_info(self):
        extractor = self._extractor(self.COOKIES_TXT)
        calls = []

        async def call(method, params=None):
            calls.append((method, params or {}))
            return {}

        info = {}
        asyncio.run(extractor._inject_cookies(call, info))
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["injected"], 2)
        self.assertEqual(info["failed"], 0)
        methods = [m for m, _ in calls]
        self.assertEqual(methods, ["Network.enable", "Network.setCookies"])
        self.assertEqual(len(calls[1][1]["cookies"]), 2)
        self.assertNotIn("SECRET", json.dumps(info))

    def test_batch_failure_falls_back_per_cookie(self):
        extractor = self._extractor(self.COOKIES_TXT)
        seen = []

        async def call(method, params=None):
            if method == "Network.setCookies":
                raise RuntimeError("batch rejected")
            if method == "Network.setCookie":
                seen.append(params["name"])
                if params["name"] == "LOGIN_INFO":
                    raise RuntimeError("rejected")
            return {}

        info = {}
        asyncio.run(extractor._inject_cookies(call, info))
        self.assertEqual(seen, ["SID", "LOGIN_INFO"])
        self.assertEqual(info["injected"], 1)
        self.assertEqual(info["failed"], 1)
        self.assertEqual(info["status"], "ok")
        self.assertNotIn("SECRET", json.dumps(info))

    def test_missing_file_continues_with_status(self):
        extractor = self._extractor(None)
        calls = []

        async def call(method, params=None):  # pragma: no cover
            calls.append(method)
            return {}

        info = {}
        asyncio.run(extractor._inject_cookies(call, info))
        self.assertEqual(info["status"], "missing")
        self.assertEqual(info["injected"], 0)
        self.assertEqual(calls, [])

    def test_debug_carries_injection_counts_only(self):
        debug = build_debug(
            {"url": "https://myactivity.google.com/",
             "title": "Welcome to My Activity"},
            {}, 0,
            {"cookie_injection": {"status": "ok", "injected": 23,
                                  "failed": 1, "skipped": 2,
                                  "expired": 3, "value": "SECRET"}})
        self.assertEqual(debug["cookie_injection"],
                         {"status": "ok", "injected": 23, "failed": 1,
                          "skipped": 2, "expired": 3})
        self.assertNotIn("SECRET", json.dumps(debug))


class SessionDebugTest(unittest.TestCase):
    COOKIES = [
        {"name": "SID", "domain": ".google.com", "value": "SECRET1"},
        {"name": "__Secure-3PSID", "domain": ".google.com",
         "value": "SECRET2"},
        {"name": "SID", "domain": ".google.com", "value": "SECRET3"},
        {"name": "LOGIN_INFO", "domain": ".youtube.com",
         "value": "SECRET4"},
        {"name": "bad name!", "domain": ".google.com", "value": "SECRET5"},
        {"name": "X", "domain": ".doubleclick.net", "value": "SECRET6"},
        "junk",
    ]

    def test_cookie_names_grouped_deduped_no_values(self):
        names = cookie_names_by_domain(self.COOKIES)
        self.assertEqual(names["google.com"], ["SID", "__Secure-3PSID"])
        self.assertEqual(names["youtube.com"], ["LOGIN_INFO"])
        self.assertNotIn("SECRET", json.dumps(names))

    def test_key_cookie_presence(self):
        presence = key_cookie_presence(self.COOKIES)
        self.assertTrue(presence["SID"])
        self.assertTrue(presence["__Secure-3PSID"])
        self.assertTrue(presence["LOGIN_INFO"])
        self.assertFalse(presence["HSID"])
        self.assertFalse(presence["__Secure-1PSID"])
        self.assertNotIn("SECRET", json.dumps(presence))

    def test_classify_warmup_signin(self):
        self.assertEqual(classify_warmup_signin(
            {"has_avatar": True, "has_sign_in": False}), "signed_in")
        self.assertEqual(classify_warmup_signin(
            {"has_avatar": False, "has_sign_in": True}), "signed_out")
        self.assertEqual(classify_warmup_signin(
            {"has_avatar": True, "has_sign_in": True}), "unknown")
        self.assertEqual(classify_warmup_signin({}), "unknown")
        self.assertEqual(classify_warmup_signin(None), "unknown")

    def test_sanitize_link_strips_tokens_keeps_service(self):
        link = sanitize_link({
            "text": "Sign in",
            "href": "https://accounts.google.com/ServiceLogin"
                    "?service=myactivity&token=SECRET"
                    "&continue=https://myactivity.google.com"
                    "/product/youtube?pli=1",
        })
        self.assertEqual(link["text"], "Sign in")
        self.assertIn("service=myactivity", link["href"])
        self.assertIn(
            "continue=https://myactivity.google.com/product/youtube",
            link["href"])
        self.assertNotIn("SECRET", json.dumps(link))
        self.assertNotIn("pli", link["href"])

    def test_build_debug_session_fields_and_link_suppression(self):
        payload = {
            "url": "https://myactivity.google.com/",
            "title": "Welcome to My Activity",
            "listitem_count": 0, "watch_links": 0,
            "links": [{"text": "Sign in",
                       "href": "https://accounts.google.com"
                               "/ServiceLogin?service=myactivity"
                               "&token=SECRET"}],
        }
        extra = {
            "warmup": {"url": WARMUP_URL, "title": "YouTube",
                       "has_avatar": False, "has_sign_in": True,
                       "watch_links": 0,
                       "text_snippet": "Sign in to see history"},
            "cookie_names": cookie_names_by_domain(self.COOKIES),
            "key_cookies": key_cookie_presence(self.COOKIES),
        }
        debug = build_debug(payload, {}, 0, extra)
        self.assertEqual(debug["warmup_signin"], "signed_out")
        self.assertEqual(debug["cookie_names"]["google.com"],
                         ["SID", "__Secure-3PSID"])
        self.assertTrue(debug["key_cookies"]["SID"])
        self.assertEqual(len(debug["page_links"]), 1)
        self.assertNotIn("SECRET", json.dumps(debug))
        # Links suppressed once a real list renders.
        payload["listitem_count"] = 100
        payload["watch_links"] = 193
        self.assertEqual(build_debug(payload, {}, 0, extra)["page_links"],
                         [])


if __name__ == "__main__":
    unittest.main()


class LiveSessionExtractTest(unittest.TestCase):
    def test_live_navigation_myactivity_then_back_to_history(self):
        call = _FakeCall(WARMUP_URL, "Lịch sử xem - YouTube")
        extractor = MyActivityExtractor(browser=None, now_fn=None)
        orig_sleep = asyncio.sleep

        async def fast_sleep(_seconds):
            await orig_sleep(0)

        asyncio.sleep = fast_sleep
        try:
            result = asyncio.run(extractor._extract_live(
                call, TODAY, datetime(2026, 12, 24)))
        finally:
            asyncio.sleep = orig_sleep
        self.assertEqual(call.navigated, [MYACTIVITY_URL, WARMUP_URL])
        self.assertEqual(
            result["debug"]["cookie_injection"]["status"], "live-session")
        self.assertNotIn("SECRET", json.dumps(result))

    def test_run_live_refuses_when_login_not_running(self):
        from app.browser import BrowserBusy

        class _BusyBrowser:
            cookies_file = None

            async def with_live_login_page(self, handler):
                raise BrowserBusy(
                    "The login browser is not running.")

        extractor = MyActivityExtractor(
            browser=_BusyBrowser(),
            now_fn=lambda: datetime(2026, 12, 25, 15, 0))
        result = asyncio.run(extractor.run_live())
        self.assertEqual(result["status"], "busy")
        self.assertIn("not running", result["detail"])
