import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.cookies import cdp_cookies_to_netscape, count_cookie_lines

CDP_COOKIES = [
    {"name": "SID", "value": "abc", "domain": ".youtube.com", "path": "/",
     "expires": 1893456000, "secure": True, "httpOnly": True},
    {"name": "HSID", "value": "def", "domain": ".google.com", "path": "/",
     "expires": -1, "secure": True, "httpOnly": True},
    {"name": "VISITOR_INFO1_LIVE", "value": "xyz", "domain": ".youtube.com",
     "path": "/", "expires": 1893456000.7, "secure": True, "httpOnly": False},
    {"name": "tracker", "value": "no", "domain": ".example.com", "path": "/",
     "expires": 1893456000, "secure": False, "httpOnly": False},
    {"name": "", "value": "x", "domain": ".youtube.com", "path": "/"},
    {"value": "thiếu tên", "domain": ".youtube.com"},
]


class NetscapeTest(unittest.TestCase):
    def test_conversion(self):
        text = cdp_cookies_to_netscape(CDP_COOKIES)
        lines = [l for l in text.splitlines() if l and not l.startswith("# Netscape")
                 and not l.startswith("# Generated")]
        self.assertEqual(count_cookie_lines(text), 3)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1893456000\tSID\tabc"))
        # Session cookie expires -1 -> 0
        self.assertIn("\t0\tHSID\tdef", lines[1])
        # Non-HttpOnly has no prefix; float expiry truncated
        self.assertTrue(lines[2].startswith(".youtube.com\t"))
        self.assertIn("\t1893456000\tVISITOR_INFO1_LIVE\txyz", lines[2])
        self.assertNotIn("example.com", text)

    def test_empty(self):
        text = cdp_cookies_to_netscape([])
        self.assertEqual(count_cookie_lines(text), 0)
        self.assertTrue(text.startswith("# Netscape HTTP Cookie File"))



if __name__ == "__main__":
    unittest.main()
