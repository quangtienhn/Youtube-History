"""Manual-trigger Google auto-login helpers (dedicated account only).

Pure helpers: TOTP generation (stdlib) and login-page classification.
Secrets are only ever passed into the local Chromium sign-in form via
CDP; they are never logged or returned. One attempt, no retries:
wrong password / captcha / phone confirmation stop immediately so
the account lockout budget is never burned by automation.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time

SIGNIN_URL = (
    "https://accounts.google.com/ServiceLogin"
    "?continue=https%3A%2F%2Fmyactivity.google.com%2Fproduct%2Fyoutube%3Fpli%3D1"
)


def totp_code(secret: str, at: float | None = None, digits: int = 6,
              period: int = 30) -> str:
    """RFC 6238 TOTP (SHA-1) from a base32 secret. Raises ValueError
    on an unparseable secret; the secret itself is never echoed."""
    cleaned = "".join(str(secret or "").split()).replace("-", "").upper()
    if not cleaned:
        raise ValueError("empty TOTP secret")
    cleaned += "=" * (-len(cleaned) % 8)
    try:
        key = base64.b32decode(cleaned)
    except Exception as exc:  # noqa: BLE001 - do not echo the secret
        raise ValueError("invalid TOTP secret") from exc
    counter = int((time.time() if at is None else at) // period)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


_WRONG_PASSWORD = (
    "wrong password", "incorrect password", "mật khẩu không đúng",
    "mật khẩu không chính xác", "couldn't sign you in",
    "không thể đăng nhập",
)
_PHONE_CONFIRM = (
    "check your phone", "tap yes", "kiểm tra điện thoại",
    "nhấn có", "get a verification code", "lấy mã xác minh",
    "verify it's you", "xác minh danh tính của bạn",
    "confirm it's you", "xác nhận đó là bạn",
)


def classify_login_page(url: str, title: str, text: str,
                        flags: dict | None) -> str:
    """Classify a Google sign-in page state from probe data.

    Returns one of: signed_in, account_chooser, email, password,
    totp, wrong_password, captcha, phone_confirm, challenge,
    loading. Order matters: terminal stop states first.
    """
    url_l = (url or "").lower()
    text_l = (text or "").lower()
    flags = flags or {}
    if "myactivity.google.com" in url_l and "accounts.google.com" not in url_l:
        return "signed_in"
    if flags.get("has_captcha") or "captcha" in text_l and "type the text" in text_l:
        return "captcha"
    if any(p in text_l for p in _WRONG_PASSWORD):
        return "wrong_password"
    if flags.get("has_totp_input"):
        return "totp"
    if flags.get("has_password_input"):
        return "password"
    if flags.get("has_email_input"):
        return "email"
    if flags.get("account_chooser"):
        return "account_chooser"
    if any(p in text_l for p in _PHONE_CONFIRM):
        return "phone_confirm"
    if "accounts.google.com" in url_l:
        # On a Google account page with no form we recognise:
        # treat as a challenge once text has rendered.
        return "challenge" if len(text_l) > 40 else "loading"
    return "loading"


STOP_STATES = {"wrong_password", "captcha", "phone_confirm", "challenge"}

STOP_MESSAGES = {
    "wrong_password": (
        "Sai mật khẩu (hoặc Google từ chối đăng nhập). Đã dừng ngay, "
        "không thử lại để tránh khoá tài khoản. Kiểm tra lại mật "
        "khẩu trong Configuration. / Wrong password (or Google "
        "refused sign-in). Stopped immediately without retrying to "
        "avoid account lockout. Check the password in Configuration."),
    "captcha": (
        "Google đòi captcha. Đã dừng ngay, không thử lại. Đăng nhập "
        "tay qua màn hình đăng nhập. / Google demands a captcha. "
        "Stopped immediately without retrying. Sign in manually via "
        "the login screen."),
    "phone_confirm": (
        "Google đòi xác nhận trên điện thoại / xác minh thêm. Đã "
        "dừng, không tự động hoá bước này. Đăng nhập tay qua màn "
        "hình đăng nhập. / Google demands phone confirmation or "
        "extra verification. Stopped; this step is not automated. "
        "Sign in manually via the login screen."),
    "challenge": (
        "Google hiện trang thách thức không nhận diện được. Đã dừng "
        "ngay, không thử lại. Đăng nhập tay qua màn hình đăng nhập. "
        "/ Google shows an unrecognised challenge page. Stopped "
        "immediately without retrying. Sign in manually via the "
        "login screen."),
    "totp_missing": (
        "Tài khoản đòi mã xác thực 2 bước nhưng chưa cấu hình "
        "google_totp_secret. Đã dừng. / The account demands a "
        "2-step code but google_totp_secret is not configured. "
        "Stopped."),
    "totp_rejected": (
        "Mã TOTP bị từ chối. Đã dừng ngay, không thử lại. Kiểm tra "
        "khoá TOTP và giờ hệ thống. / The TOTP code was rejected. "
        "Stopped immediately without retrying. Check the TOTP "
        "secret and system time."),
}
