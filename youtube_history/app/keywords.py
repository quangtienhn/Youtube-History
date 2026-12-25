"""Sensitive-clip keyword matching for Vietnamese titles/channels.

Matching is diacritics-insensitive: both the clip text and the keywords
are normalised (lowercase, Vietnamese diacritics stripped, đ -> d), so
"nhạy cảm", "nhay cam" and "NHẠY CẢM" all match each other. Keywords are
phrase-based to limit false positives; an exclude keyword that matches
anywhere in title/channel suppresses the alert.
"""
from __future__ import annotations

import re
import unicodedata

# Preset for children under 10. Users can edit/extend this list in the
# add-on Configuration UI (options sensitive_keywords / exclude_keywords).
DEFAULT_SENSITIVE_KEYWORDS: list[str] = [
    "18+",
    "người lớn",
    "khỏa thân",
    "nội y",
    "gợi cảm",
    "khiêu dâm",
    "tình dục",
    "hôn môi",
    "mang thai",
    "cờ bạc",
    "cá cược",
    "nổ hũ",
    "tài xỉu",
    "xóc đĩa",
    "ma túy",
    "cần sa",
    "thuốc lá",
    "rượu bia",
    "say rượu",
    "tự tử",
    "tự hại",
    "kinh dị",
    "máu me",
    "chém giết",
    "giết người",
    "bạo lực",
    "đánh nhau",
    "ma quỷ",
    "quỷ dữ",
    "chế tạo bom",
    "thuốc nổ",
    "súng thật",
    "dao kiếm thật",
    "bắt cóc",
    "lừa đảo",
    "hack tài khoản",
    "nạp thẻ lậu",
    "game bài",
    "chửi thề",
    "nói tục",
]

DEFAULT_EXCLUDE_KEYWORDS: list[str] = [
    "súng nước",
    "kiếm gỗ",
    "đánh nhau giả",
    "ma sói",
    "kinh dị hài",
]

_NON_WORD_RE = re.compile(r"[^a-z0-9+]+")
_SPACE_BEFORE_PLUS_RE = re.compile(r"\s+\+")


def normalize(text: str) -> str:
    """Lowercase, strip Vietnamese diacritics, đ->d, tidy punctuation.

    Keeps "+" so the keyword "18+" stays distinct from a bare "18".
    """
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D").lower()
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    stripped = _NON_WORD_RE.sub(" ", stripped)
    stripped = _SPACE_BEFORE_PLUS_RE.sub("+", stripped)
    return " ".join(stripped.split())


def _contains(haystack: str, needle: str) -> bool:
    if not needle:
        return False
    pattern = r"(?<![a-z0-9+])" + re.escape(needle) + r"(?![a-z0-9+])"
    return re.search(pattern, haystack) is not None


def match_keyword(
    title: str,
    channel: str,
    keywords: list[str],
    exclude_keywords: list[str] | None = None,
) -> str | None:
    """Return the first sensitive keyword matching title/channel, or None.

    If any exclude keyword matches, returns None regardless of sensitive
    matches. The returned keyword is the original (un-normalised) form
    from the configured list, for display in the alert.
    """
    haystack = normalize(f"{title} {channel}")
    if not haystack:
        return None
    for exclude in exclude_keywords or []:
        if _contains(haystack, normalize(exclude)):
            return None
    for keyword in keywords or []:
        if _contains(haystack, normalize(keyword)):
            return keyword
    return None
