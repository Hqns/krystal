"""Target list parsing: @usernames and profile URLs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._]{2,24})",
    re.IGNORECASE,
)
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{2,24}$")


@dataclass
class ParsedTargets:
    valid: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)


def parse_token(token: str) -> str | None:
    """Extract a username from one token; None when the token is malformed."""
    cleaned = token.strip().lstrip("@").rstrip("/")
    if not cleaned:
        return None
    url_match = _URL_RE.search(cleaned)
    if url_match:
        return url_match.group(1)
    if _USERNAME_RE.match(cleaned):
        return cleaned
    return None


def parse_lines(text: str) -> ParsedTargets:
    """Parse a multi-line blob (file contents or comma list), deduping case-insensitively."""
    result = ParsedTargets()
    seen: set[str] = set()
    for chunk in re.split(r"[\n,]+", text):
        if not chunk.strip():
            continue
        username = parse_token(chunk)
        if username is None:
            result.invalid.append(chunk.strip())
            continue
        key = username.lower()
        if key in seen:
            continue
        seen.add(key)
        result.valid.append(username)
    return result


def parse_file(path: Path | str) -> ParsedTargets:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Target file not found: {file_path}")
    return parse_lines(file_path.read_text(encoding="utf-8"))
