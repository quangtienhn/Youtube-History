import asyncio
import unittest
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "youtube_history"))

from app.autologin import classify_login_page, totp_code
from app.myactivity import MyActivityExtractor



class AutoLoginTest(unittest.TestCase):
    def test_totp_rfc6238_vectors(self):
        # RFC 6238 SHA-1 test secret "12345678901234567890" base32.
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        assert totp_code(secret, at=59, digits=8) == "94287082"
        assert totp_code(secret, at=1111111109, digits=8) == "07081804"
        assert totp_code(secret.lower(), at=59) == "287082"


    def test_totp_invalid_secret_does_not_echo(self):
        try:
            totp_code("not!base32!")
            raise AssertionError("expected ValueError")
        except ValueError as exc:
            assert "not!base32" not in str(exc)


    def test_classify_login_states(self):
        base = "https://accounts.google.com/signin"
        assert classify_login_page(base, "", "", {"has_email_input": True}) == "email"
        assert classify_login_page(base, "", "", {"has_password_input": True}) == "password"
        assert classify_login_page(base, "", "", {"has_totp_input": True}) == "totp"
        assert classify_login_page(base, "", "Wrong password. Try again",
                                   {"has_password_input": True}) == "wrong_password"
        assert classify_login_page(base, "", "Mật khẩu không đúng",
                                   {"has_password_input": True}) == "wrong_password"
        assert classify_login_page(base, "", "", {"has_captcha": True}) == "captcha"
        assert classify_login_page(base, "", "Check your phone Tap Yes", {}) == "phone_confirm"
        assert classify_login_page(base, "", "Choose an account",
                                   {"account_chooser": True}) == "account_chooser"
        assert classify_login_page(
            "https://myactivity.google.com/product/youtube?pli=1", "", "", {}) == "signed_in"
        assert classify_login_page(base, "", "x" * 100, {}) == "challenge"
        assert classify_login_page(base, "", "", {}) == "loading"


    def test_autologin_refuses_empty_credentials(self):
        extractor = MyActivityExtractor(browser=None, now_fn=None)
        result = asyncio.run(extractor.run_autologin("", ""))
        assert result["status"] == "not_configured"
        result = asyncio.run(extractor.run_autologin("a@b.c", ""))
        assert result["status"] == "not_configured"


    def test_option_schema_password_fields(self):
        text = (pathlib.Path(__file__).parent.parent
                / "youtube_history" / "config.yaml").read_text(encoding="utf-8")
        assert "google_email: str" in text
        assert "google_password: password" in text
        assert "google_totp_secret: password" in text
        assert 'version: "0.6.1"' in text


    def test_secrets_not_in_panel_or_server_responses(self):
        root = pathlib.Path(__file__).parent.parent / "youtube_history" / "app"
        panel = (root / "static" / "index.html").read_text(encoding="utf-8")
        assert "google_password" not in panel
        assert "google_totp_secret" not in panel
        server = (root / "server.py").read_text(encoding="utf-8")
        # credentials passed to extractor only, never into a response dict
        assert '"google_password"' not in server
