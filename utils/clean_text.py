import html
import re

# HN's formatting tags are removed before decoding escaped code/comparisons.
# Requiring a known tag avoids treating `a < b > c` as HTML.
_TAG = re.compile(r"</?(?:a|p|i|b|em|strong|pre|code|blockquote|br|div|span|ul|ol|li|hr)"
                  r"(?:\s+[^<>]*?)?\s*/?>", re.IGNORECASE)


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    s = _TAG.sub(" ", s)
    s = html.unescape(s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^\)]+)\)", r"\1", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s
