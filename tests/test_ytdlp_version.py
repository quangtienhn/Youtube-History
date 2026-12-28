import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "youtube_history"))

from app.ytdlp_version import (  # noqa: E402
    YTDLP_STALE_DAYS,
    parse_ytdlp_version,
    ytdlp_health,
)


class TestYtdlpVersion(unittest.TestCase):
    def test_parse_date_versions(self):
        self.assertEqual(parse_ytdlp_version("2026.12.12"), date(2026, 12, 12))
        self.assertEqual(parse_ytdlp_version("2026.12.12.1\n"), date(2026, 12, 12))
        self.assertEqual(parse_ytdlp_version("2026.1.5"), date(2026, 1, 5))

    def test_parse_rejects_garbage(self):
        for bad in (None, "", "unknown", "2026.13.40", "v1.2.3"):
            self.assertIsNone(parse_ytdlp_version(bad), bad)

    def test_fresh_version_not_stale(self):
        h = ytdlp_health("2026.12.12", date(2026, 12, 28))
        self.assertEqual(h["ytdlp_version"], "2026.12.12")
        self.assertEqual(h["ytdlp_age_days"], 16)
        self.assertFalse(h["ytdlp_stale"])

    def test_stale_past_threshold(self):
        h = ytdlp_health("2026.09.01", date(2026, 12, 28))
        self.assertGreater(h["ytdlp_age_days"], YTDLP_STALE_DAYS)
        self.assertTrue(h["ytdlp_stale"])

    def test_exactly_threshold_not_stale(self):
        # 2026-09-29 + 90 days = 2026-12-28
        h = ytdlp_health("2026.09.29", date(2026, 12, 28))
        self.assertEqual(h["ytdlp_age_days"], YTDLP_STALE_DAYS)
        self.assertFalse(h["ytdlp_stale"])

    def test_unknown_version(self):
        h = ytdlp_health(None, date(2026, 12, 28))
        self.assertIsNone(h["ytdlp_version"])
        self.assertIsNone(h["ytdlp_age_days"])
        self.assertFalse(h["ytdlp_stale"])


if __name__ == "__main__":
    unittest.main()
