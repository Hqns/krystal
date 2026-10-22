"""Reason-code catalog for TikTok profile reports."""

from __future__ import annotations

CATALOG: dict[int, str] = {
    90013: "Violence",
    90014: "Sexual Abuse",
    90016: "Animal Abuse",
    90017: "Criminal Activities",
    9020: "Hate",
    9007: "Bullying",
    90061: "Suicide or Self-Harm",
    90064: "Dangerous Content",
    90084: "Sexual Content",
    90085: "Porn",
    90037: "Drugs",
    90038: "Firearms or Weapons",
    9018: "Sharing Personal Info",
    90015: "Human Exploitation",
    91015: "Under Age",
}


def codes() -> list[int]:
    return list(CATALOG)


def entries() -> list[tuple[int, str]]:
    return list(CATALOG.items())


def get(code: int) -> str:
    return CATALOG.get(code, "Unknown reason")


def parse(value: str) -> int:
    """Convert user input to a catalog reason code, rejecting unknown codes."""
    try:
        code = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"Reason must be a number, got {value!r}. See `ttreport reasons`."
        ) from None
    if code not in CATALOG:
        valid = ", ".join(str(c) for c in CATALOG)
        raise ValueError(f"Unknown reason code {code}. Valid codes: {valid}")
    return code
