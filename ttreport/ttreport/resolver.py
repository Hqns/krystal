"""Target resolution: @username -> numeric id / secUid.

Primary path runs through the logged-in browser session (browser.resolve);
this module provides the HTML parser both paths share plus a plain-HTTP
fallback for dry runs where no browser is open.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import requests

PROFILE_URL = "https://www.tiktok.com/@{username}"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_UNIVERSAL_RE = re.compile(
    r'<script[^>]*id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
    re.DOTALL,
)


class ResolveError(Exception):
    pass


@dataclass
class Target:
    username: str
    user_id: str = ""
    sec_uid: str = ""
    nickname: str = ""

    @property
    def resolved(self) -> bool:
        return bool(self.user_id or self.sec_uid)


def parse_profile_html(html: str, username: str) -> Target:
    """Extract identifiers from TikTok's rehydration JSON blob."""
    match = _UNIVERSAL_RE.search(html)
    if not match:
        low = html.lower()
        if "captcha" in low or "/verify" in low:
            raise ResolveError("profile fetch hit a TikTok challenge page")
        if "slardarwaf" in low or "challenge" in low or (
            len(html) < 4000 and "<script" in low
        ):
            raise ResolveError(
                "TikTok served a challenge page instead of the profile; "
                "try the browser engine or a proxy"
            )
        raise ResolveError("profile page has no user data (account may not exist)")

    try:
        payload = json.loads(match.group(1))
    except ValueError as exc:
        raise ResolveError(f"unreadable profile data: {exc}") from exc

    scope = payload.get("__DEFAULT_SCOPE__") or {}
    detail = scope.get("webapp.user-detail") or {}
    user = (detail.get("userInfo") or {}).get("user") or {}

    if not user.get("id") and not user.get("secUid"):
        status = detail.get("statusCode", detail.get("status_code", "?"))
        raise ResolveError(f"no identifiers in profile data (status {status})")

    return Target(
        username=str(user.get("uniqueId") or username),
        user_id=str(user.get("id") or ""),
        sec_uid=str(user.get("secUid") or ""),
        nickname=str(user.get("nickname") or ""),
    )


def resolve_http(
    username: str, timeout: int = 20, proxy: str = "", cookies: str = ""
) -> Target:
    """Plain fetch of the profile page; used when no browser is available."""
    proxies = {"http": proxy, "https": proxy} if proxy else None
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
    }
    if cookies:
        # a logged-in session gets the real profile page; anonymous fetches
        # from datacenter IPs are served a challenge page
        headers["Cookie"] = cookies
    try:
        response = requests.get(
            PROFILE_URL.format(username=username),
            headers=headers,
            timeout=timeout,
            proxies=proxies,
        )
    except requests.RequestException as exc:
        raise ResolveError(f"could not fetch profile: {exc}") from exc

    if response.status_code != 200:
        raise ResolveError(f"profile fetch returned HTTP {response.status_code}")
    return parse_profile_html(response.text, username)
