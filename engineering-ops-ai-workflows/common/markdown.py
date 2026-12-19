"""Put text from GitHub (PR and issue titles) into Markdown without breaking it."""
from __future__ import annotations

import re

# Characters that start Markdown formatting, links, HTML or table cells
_SPECIAL = re.compile(r"([\\`*_\[\]<>|])")


def md_text(value: object) -> str:
    """
    Escape text for a Markdown paragraph, list item, link text or table cell.

    A title with "|" would split a table row, "[" or "]" would break a link, and
    "*", "_" or "<" would turn part of it into formatting or HTML. Line breaks are
    joined into spaces so one title stays on one line.
    """
    return _SPECIAL.sub(r"\\\1", " ".join(str(value).split()))
