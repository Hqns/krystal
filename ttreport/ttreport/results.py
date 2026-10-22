"""Response classification and the JSONL audit trail.

TikTok answers rejected report requests with HTTP 200 (e.g. {"status_code":0,
"status_msg":"url doesn't match"}), so HTTP status alone proves nothing: every
attempt is classified from the body, and only explicit acknowledgements count
as ACK.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


class Classification(str, Enum):
    ACK = "ACK"
    REJECT = "REJECT"
    CAPTCHA = "CAPTCHA"
    RATELIMIT = "RATELIMIT"
    UNKNOWN = "UNKNOWN"
    ERROR = "ERROR"


_CAPTCHA_PATTERNS = re.compile(
    r"captcha|/verify[/?]|verify-request|verify_now|challenge[_\- ]?url|slide\.captcha",
    re.IGNORECASE,
)
_RATELIMIT_PATTERNS = re.compile(
    r"rate[\s_-]?limit|too\s+many\s+request|request\s+frequenc|429",
    re.IGNORECASE,
)
_REJECT_PATTERNS = re.compile(
    r"doesn'?t\s+match|does\s+not\s+match|login\s+required|please\s+log\s*in|"
    r"unauthorized|permission\s+denied|not\s+allowed|invalid\s+request",
    re.IGNORECASE,
)
_ACK_PATTERNS = re.compile(r"thank\s+you|thanks\s+for\s+your\s+feedback", re.IGNORECASE)

_OK_MESSAGES = {"", "success", "ok", "submitted"}
_REJECT_MESSAGE_HINTS = (
    "match",
    "login",
    "verify",
    "permission",
    "unauthorized",
    "freq",
    "deny",
    "invalid",
    "token",
)


@dataclass
class Attempt:
    ts: str
    target: str
    engine: str
    reason_code: int
    reason_label: str
    classification: str
    http_status: int | None
    elapsed_ms: int
    body_snippet: str
    detail: str = ""


def classify(status: int | None, body: str | None, error: str | None = None) -> tuple[Classification, str]:
    """Return (classification, detail) for one response.

    Priority: transport error > TikTok JSON status_code > captcha > rate
    limit > reject > ack > unknown. Falls through to UNKNOWN rather than
    guessing. JSON is checked first because `need_captcha: false` is part of
    a normal ACK body.
    """
    if error:
        return Classification.ERROR, error
    if status is None:
        return Classification.ERROR, "no response received"

    text = body or ""
    low = text.lower()

    payload = _as_json(text)
    if isinstance(payload, dict) and "status_code" in payload:
        return _classify_json(status, payload)

    if _CAPTCHA_PATTERNS.search(low):
        return Classification.CAPTCHA, "challenge detected in body"
    if status == 429 or _RATELIMIT_PATTERNS.search(low):
        return Classification.RATELIMIT, f"HTTP {status}"
    if _REJECT_PATTERNS.search(low):
        return Classification.REJECT, _extract_message(text) or "rejection pattern in body"

    if _ACK_PATTERNS.search(low):
        return Classification.ACK, "acknowledgement string present"
    if 400 <= status < 500:
        return Classification.REJECT, f"HTTP {status}"
    if status >= 500:
        return Classification.ERROR, f"HTTP {status}"
    if not text.strip():
        return Classification.UNKNOWN, f"HTTP {status}, empty body"
    return Classification.UNKNOWN, f"HTTP {status}, unrecognised body"


def _classify_json(status: int, payload: dict[str, Any]) -> tuple[Classification, str]:
    data = payload.get("data")
    if payload.get("need_captcha") is True or (
        isinstance(data, dict) and data.get("need_captcha") is True
    ):
        return Classification.CAPTCHA, "need_captcha true"
    code = payload.get("status_code")
    message = str(payload.get("status_msg") or "")
    low_message = message.lower()

    if code == 0:
        if low_message in _OK_MESSAGES:
            return Classification.ACK, "status_code 0"
        if any(hint in low_message for hint in _REJECT_MESSAGE_HINTS):
            return Classification.REJECT, message
        return Classification.UNKNOWN, f"status_code 0 with unexpected message: {message!r}"
    return Classification.REJECT, message or f"status_code {code}"


def _as_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _extract_message(text: str) -> str:
    payload = _as_json(text)
    if isinstance(payload, dict):
        return str(payload.get("status_msg") or "")
    return ""


def snippet(body: str | None, limit: int = 500) -> str:
    text = (body or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


class AuditLog:
    """Append-only JSONL file, one line per attempt."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def write(self, attempt: Attempt) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(asdict(attempt), ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    @staticmethod
    def now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
