import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.cookies import (cdp_cookies_to_netscape, count_cookie_lines,
                         parse_netscape_cookies)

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


class ParseNetscapeTest(unittest.TestCase):
    TEXT = "\n".join([
        "# Netscape HTTP Cookie File",
        "#HttpOnly_.google.com\tTRUE\t/\tTRUE\t1893456000\tSID\tSECRET1",
        ".youtube.com\tTRUE\t/\tTRUE\t0\tLOGIN_INFO\tSECRET2",
        "#HttpOnly_accounts.google.com\tFALSE\t/\tTRUE\t1893456000\t__Host-GAPS\tSECRET3",
        ".google.com\tTRUE\t/\tFALSE\t1893456000\t__Secure-3PSID\tSECRET4",
        ".google.com\tTRUE\t/\tTRUE\t1000000000\tOLD\tSECRET5",
        ".example.com\tTRUE\t/\tTRUE\t1893456000\ttracker\tSECRET6",
        "dòng hỏng không đủ cột",
        "",
    ]) + "\n"

    def test_parse_prefix_session_expired_and_skips(self):
        params, stats = parse_netscape_cookies(self.TEXT, now=1700000000)
        by_name = {p["name"]: p for p in params}
        self.assertEqual(stats, {"parsed": 4, "skipped": 2, "expired": 1})
        sid = by_name["SID"]
        self.assertTrue(sid["httpOnly"])
        self.assertEqual(sid["domain"], ".google.com")
        self.assertEqual(sid["url"], "https://google.com/")
        self.assertEqual(sid["expires"], 1893456000)
        # Session cookie: no expires key at all.
        self.assertNotIn("expires", by_name["LOGIN_INFO"])
        self.assertFalse(by_name["LOGIN_INFO"]["httpOnly"])
        # __Host-: secure, path /, no Domain attribute, host url.
        gaps = by_name["__Host-GAPS"]
        self.assertTrue(gaps["secure"])
        self.assertEqual(gaps["path"], "/")
        self.assertNotIn("domain", gaps)
        self.assertEqual(gaps["url"], "https://accounts.google.com/")
        # __Secure- forces secure even if file says FALSE.
        self.assertTrue(by_name["__Secure-3PSID"]["secure"])
        self.assertNotIn("OLD", by_name)
        self.assertNotIn("tracker", by_name)

    def test_roundtrip_export_then_parse(self):
        text = cdp_cookies_to_netscape(CDP_COOKIES)
        params, stats = parse_netscape_cookies(text, now=1700000000)
        self.assertEqual(stats["parsed"], 3)
        self.assertEqual({p["name"] for p in params},
                         {"SID", "HSID", "VISITOR_INFO1_LIVE"})


if __name__ == "__main__":
    unittest.main()
