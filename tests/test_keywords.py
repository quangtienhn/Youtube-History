import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo

    SAIGON = ZoneInfo("Asia/Saigon")
except Exception:
    SAIGON = timezone(timedelta(hours=7))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.history import Clip, parse_oembed_channel
from app.keywords import (
    DEFAULT_EXCLUDE_KEYWORDS,
    DEFAULT_SENSITIVE_KEYWORDS,
    match_keyword,
    normalize,
)
from app.store import Store


class NormalizeTest(unittest.TestCase):
    def test_strips_diacritics_and_d(self):
        self.assertEqual(normalize("Nhạy Cảm Đêm"), "nhay cam dem")
        self.assertEqual(normalize("ĐÁNH NHAU"), "danh nhau")
        self.assertEqual(normalize("  Kinh   dị!! "), "kinh di")

    def test_keeps_plus_for_18_plus(self):
        self.assertEqual(normalize("Phim 18+ hay"), "phim 18+ hay")
        self.assertEqual(normalize("Phim 18 + hay"), "phim 18+ hay")


class MatchTest(unittest.TestCase):
    def match(self, title, channel=""):
        return match_keyword(
            title, channel, DEFAULT_SENSITIVE_KEYWORDS, DEFAULT_EXCLUDE_KEYWORDS
        )

    def test_diacritics_both_ways(self):
        self.assertEqual(self.match("Phim kinh di hay nhat"), "kinh dị")
        self.assertEqual(self.match("PHIM KINH DỊ"), "kinh dị")
        self.assertEqual(self.match("Cảnh đánh nhau ngoài phố"), "đánh nhau")
        self.assertEqual(self.match("canh danh nhau"), "đánh nhau")

    def test_channel_name_matches(self):
        self.assertEqual(self.match("Clip mới nhất", "Kênh Cờ Bạc Online"), "cờ bạc")

    def test_18_plus_not_bare_18(self):
        self.assertEqual(self.match("Phim 18+ không che"), "18+")
        self.assertIsNone(self.match("18 bài hát thiếu nhi hay nhất"))
        self.assertIsNone(self.match("Lớp 18 học sinh giỏi"))

    def test_exclude_overrides(self):
        self.assertIsNone(self.match("Trò chơi ma sói cùng bạn bè"))
        self.assertIsNone(self.match("Súng nước mùa hè cho bé"))
        self.assertIsNone(self.match("Đánh nhau giả trong phim hài"))
        # Exclude present but a different sensitive phrase also present:
        # exclude still wins (documented behaviour).
        self.assertIsNone(self.match("Ma sói và ma quỷ"))

    def test_phrase_boundaries(self):
        # "ma túy" must not match inside unrelated words.
        self.assertIsNone(self.match("Mama tuyet voi"))
        self.assertEqual(self.match("Tin tức ma túy đá"), "ma túy")

    def test_clean_kids_title_no_match(self):
        self.assertIsNone(self.match("Bài hát thiếu nhi: Con cò bé bé", "Nhạc Thiếu Nhi"))
        self.assertIsNone(self.match("Học đếm số cùng Doraemon"))

    def test_custom_keyword_list(self):
        self.assertEqual(
            match_keyword("Xem bói toán đầu năm", "", ["bói toán"], []),
            "bói toán",
        )
        self.assertIsNone(match_keyword("Xem bói toán", "", [], []))


class OembedChannelTest(unittest.TestCase):
    def test_author_name(self):
        # Shape of a real YouTube oEmbed response (verified 2026-12-25).
        self.assertEqual(
            parse_oembed_channel(
                '{"author_name":"HOÀI NIỆM - KÍNH HỒNG | TRUYỆN XƯA BTV",'
                '"author_url":"https://www.youtube.com/@example","type":"video"}'
            ),
            "HOÀI NIỆM - KÍNH HỒNG | TRUYỆN XƯA BTV",
        )
        self.assertEqual(parse_oembed_channel({"author_name": " Kênh B "}), "Kênh B")

    def test_missing_or_garbage(self):
        self.assertEqual(parse_oembed_channel({"title": "x"}), "")
        self.assertEqual(parse_oembed_channel("not json"), "")
        self.assertEqual(parse_oembed_channel("[1,2]"), "")
        self.assertEqual(parse_oembed_channel({"author_name": None}), "")


class StoreBackfillTest(unittest.TestCase):
    def test_missing_channel_and_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store = Store(tmp / "stats.db", tmp / "snapshots")
            now = datetime(2026, 12, 25, 21, 30, tzinfo=SAIGON)
            store.record_events(
                [
                    Clip("a", "Clip A", "", "https://www.youtube.com/watch?v=a"),
                    Clip("b", "Clip B", "Kênh B", "https://www.youtube.com/watch?v=b"),
                ],
                now,
            )
            missing = store.events_missing_channel()
            self.assertEqual([r["video_id"] for r in missing], ["a"])
            self.assertEqual(store.update_channel("a", "Kênh A"), 1)
            self.assertEqual(store.events_missing_channel(), [])
            rows = store.clips_for_date("2026-12-25")
            self.assertEqual(rows[0]["channel"], "Kênh A")
            # Updating again does not overwrite a filled channel.
            self.assertEqual(store.update_channel("a", "Kênh Khác"), 0)


if __name__ == "__main__":
    unittest.main()
