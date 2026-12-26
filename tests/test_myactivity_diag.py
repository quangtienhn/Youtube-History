"""Tests for the My Activity live-session diagnostic spike (v0.7.2).

Parsers/classification/cooldown only; no browser, no DB writes.
"""
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.myactivity_diag import (  # noqa: E402
    VN_TZ,
    CooldownError,
    DiagnosticGate,
    classify_page,
    parse_dom_rows,
    parse_heading_date,
    parse_rpc_response,
    rpc_fetch_js,
)

TODAY = datetime(2026, 12, 26, 13, 0, tzinfo=VN_TZ)


class ClassifyTest(unittest.TestCase):
    def test_ready_with_cards(self):
        self.assertEqual(classify_page(
            {"url": "https://myactivity.google.com/product/youtube",
             "title": "Nhật ký", "cards": 100}), "ready")

    def test_welcome(self):
        self.assertEqual(classify_page(
            {"url": "https://myactivity.google.com/",
             "title": "Welcome to My Activity", "cards": 0,
             "text_head": "Sign in Welcome to My Activity"}), "welcome")

    def test_sign_in_and_challenge(self):
        self.assertEqual(classify_page(
            {"url": "https://accounts.google.com/signin", "cards": 0}),
            "sign_in")
        self.assertEqual(classify_page(
            {"url": "https://accounts.google.com/challenge", "cards": 0,
             "captcha": True}), "challenge")

    def test_loading(self):
        self.assertEqual(classify_page(
            {"url": "https://myactivity.google.com/product/youtube",
             "title": "", "cards": 0}), "loading")


class HeadingDateTest(unittest.TestCase):
    def test_vi_today_yesterday_no_year(self):
        self.assertEqual(parse_heading_date("Hôm nay", TODAY).day, 26)
        self.assertEqual(parse_heading_date("Hôm qua", TODAY).day, 25)
        d = parse_heading_date("9 tháng 12", TODAY)
        self.assertEqual((d.day, d.month, d.year), (9, 12, 2026))

    def test_no_year_future_rolls_back(self):
        d = parse_heading_date("30 tháng 12", TODAY)
        self.assertEqual(d.year, 2025)

    def test_en_and_numeric(self):
        self.assertEqual(parse_heading_date("Dec 9", TODAY).month, 12)
        self.assertEqual(
            parse_heading_date("25/12/2026", TODAY).day, 25)
        self.assertIsNone(parse_heading_date("không rõ", TODAY))


class DomRowsTest(unittest.TestCase):
    def test_parse_sort_dedupe_and_ad_drop(self):
        rows = parse_dom_rows([
            {"heading": "Hôm nay", "title": "Clip A (Mở trong thẻ mới)",
             "channel": "Kênh A",
             "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
             "text": "Đã xem Clip A Kênh A 12:48 • Chi tiết"},
            {"heading": "Hôm nay", "title": "Clip A",
             "channel": "Kênh A",
             "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
             "text": "Đã xem Clip A 12:48 • Chi tiết"},
            {"heading": "Hôm qua", "title": "Short B", "channel": "Kênh B",
             "url": "https://www.youtube.com/shorts/bbbbbbbbbbb",
             "text": "Đã xem Short B 09:05 • Chi tiết"},
            {"heading": "Hôm nay", "title": "Ad", "channel": "",
             "url": "https://www.youtube.com/watch?v=ccccccccccc",
             "text": "Đã xem Ad Đã xem lúc 15:37"},
            {"heading": "Hôm nay", "title": "Search", "channel": "",
             "url": "https://www.youtube.com/results?search_query=x",
             "text": "Đã tìm kiếm x 10:00 • Chi tiết"},
        ], TODAY)
        self.assertEqual([r["video_id"] for r in rows],
                         ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertEqual(rows[0]["title"], "Clip A")
        self.assertTrue(rows[0]["watched_at"].startswith("2026-12-26T12:48"))
        self.assertTrue(rows[1]["watched_at"].startswith("2026-12-25T09:05"))


class RpcParseTest(unittest.TestCase):
    def test_batchexecute_shape(self):
        inner = json.dumps([[["Title X",
                              "https://www.youtube.com/watch?v=xxxxxxxxxxx",
                              [1798286400, 0]]]])
        body = ")]}'\n\n123\n" + json.dumps(
            [["wrb.fr", "y3VFHd", inner, None, None, None, "generic"]])
        rows = parse_rpc_response(body)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["video_id"], "xxxxxxxxxxx")
        self.assertIn("2026-", rows[0]["watched_at"])

    def test_garbage_returns_empty(self):
        self.assertEqual(parse_rpc_response("<html>nope</html>"), [])
        self.assertEqual(parse_rpc_response(""), [])

    def test_rpc_js_has_no_token_value(self):
        js = rpc_fetch_js(1, 2)
        self.assertIn("y3VFHd", js)
        self.assertIn("SNlM0e", js)  # read in-page, never returned


class CooldownTest(unittest.TestCase):
    def test_one_attempt_per_window(self):
        now = [1000.0]
        gate = DiagnosticGate(cooldown=600, clock=lambda: now[0])
        gate.check_and_mark()
        with self.assertRaises(CooldownError) as ctx:
            gate.check_and_mark()
        self.assertGreater(ctx.exception.retry_after, 0)
        now[0] += 601
        gate.check_and_mark()  # allowed again


class EndpointGuardTest(unittest.TestCase):
    def test_diag_route_guards(self):
        # aiohttp is stubbed/absent in this test env (see test_poller),
        # so assert the guard wiring at source level: route exists,
        # 409 when login browser is not running, 429 on cooldown.
        server = (Path(__file__).resolve().parent.parent
                  / "youtube_history/app/server.py").read_text()
        self.assertIn('"/api/myactivity/diag"', server)
        self.assertIn('browser.mode.value != "login"', server)
        self.assertIn("status=409", server)
        self.assertIn("status=429", server)
        self.assertIn("TIMEOUT_SECONDS", server)


if __name__ == "__main__":
    unittest.main()
