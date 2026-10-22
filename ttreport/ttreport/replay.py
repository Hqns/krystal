"""Replay engine: mutate a captured signed report request and resend it.

The template comes from `ttreport capture`, which sniffs one genuine signed
request out of a real logged-in browser session. Signature-bearing params are
left untouched; only the target params and the reason code are rewritten.
If mutation turns out to invalidate the signature, the engine sees REJECT and
falls back to the browser path.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

TEMPLATE_PATH = Path.home() / ".ttreport" / "template.json"

_TARGET_QUERY_PARAMS = (
    "object_id",
    "nickname",
    "user_id",
    "uid",
    # the web feedback-submission query carries the target three more times
    "owner_id",
    "target",
    "uniqueId",
    "secUid",
)
_TARGET_BODY_KEYS = ("object_id", "nickname", "user_id", "uid", "sec_uid")
_HOP_BY_HOP_HEADERS = (
    "host",
    "content-length",
    "connection",
    "keep-alive",
    "transfer-encoding",
    "upgrade",
    "accept-encoding",
    "content-encoding",
)


class TemplateError(Exception):
    pass


@dataclass
class Template:
    method: str
    url: str
    headers: dict[str, str]
    body: str | None
    captured_at: str
    source_target: str

    def mutate(
        self,
        username: str,
        reason: int,
        user_id: str | None = None,
        sec_uid: str | None = None,
    ) -> tuple[str, dict[str, str], str | None, list[str]]:
        """Rewrite target params and reason. Returns (url, headers, body, changed)."""
        changed: list[str] = []

        parts = urlsplit(self.url)
        # Work on the raw query text: signature params (X-Dynosaur, msToken,
        # X-Gnarly...) must stay byte-identical, and a parse/encode round trip
        # re-encodes them ('/' -> '%2F'), which invalidates the signature.
        raw_pairs = parts.query.split("&") if parts.query else []
        new_pairs: list[str] = []
        for pair in raw_pairs:
            key, _, raw_value = pair.partition("=")
            if key in _TARGET_QUERY_PARAMS:
                replacement = _target_value(key, username, user_id, sec_uid)
                if raw_value != replacement:
                    changed.append(f"url:{key}")
                new_pairs.append(f"{key}={quote(replacement, safe='')}")
            elif key == "reason" and str(reason) != raw_value:
                new_pairs.append(f"{key}={quote(str(reason), safe='')}")
                changed.append("url:reason")
            else:
                new_pairs.append(pair)
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, "&".join(new_pairs), parts.fragment)
        )

        body = self.body
        if body:
            body, body_changed = _mutate_body(body, username, reason, user_id, sec_uid)
            changed.extend(body_changed)

        if not _has_target_param(url, body):
            raise TemplateError(
                "template carries no target parameter (object_id/nickname/user_id); "
                "capture a fresh template from a profile report"
            )

        return url, dict(self.headers), body, changed

    def save(self, path: Path | str | None = None) -> Path:
        target = Path(path) if path else TEMPLATE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        return target

    @classmethod
    def from_network(
        cls,
        url: str,
        method: str,
        headers: dict[str, str],
        post_data: str | None,
        source_target: str,
    ) -> "Template":
        return cls(
            method=method.upper(),
            url=url,
            headers={str(k): str(v) for k, v in headers.items()},
            body=post_data,
            captured_at=str(int(time.time())),
            source_target=source_target,
        )


def _target_value(
    key: str, username: str, user_id: str | None, sec_uid: str | None
) -> str:
    if key in ("user_id", "uid", "object_id", "owner_id", "target") and user_id:
        return user_id
    if key in ("sec_uid", "secUid"):
        # an empty secUid was accepted at capture time; never leak the
        # previous target's sec_uid when the resolver produced none
        return sec_uid or ""
    return username


def _mutate_body(
    body: str, username: str, reason: int, user_id: str | None, sec_uid: str | None
) -> tuple[str, list[str]]:
    changed: list[str] = []
    stripped = body.lstrip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(body)
        except ValueError:
            return body, []
        if not isinstance(payload, dict):
            return body, []
        mutated = False
        for key in list(payload):
            if key in _TARGET_BODY_KEYS:
                replacement = _target_value(key, username, user_id, sec_uid)
                if payload[key] != replacement:
                    payload[key] = replacement
                    changed.append(f"body:{key}")
                mutated = True
            elif key == "reason" and str(payload[key]) != str(reason):
                payload[key] = reason
                changed.append("body:reason")
                mutated = True
        if not mutated:
            return body, []
        return json.dumps(payload, ensure_ascii=False), changed

    pairs = parse_qsl(body, keep_blank_values=True)
    # form body: same raw-preservation rule as the query (see mutate)
    if not pairs:
        return body, []
    raw_pairs = body.split("&")
    new_pairs: list[str] = []
    for pair in raw_pairs:
        key, _, raw_value = pair.partition("=")
        if key in _TARGET_BODY_KEYS:
            replacement = _target_value(key, username, user_id, sec_uid)
            if raw_value != replacement:
                changed.append(f"body:{key}")
            new_pairs.append(f"{key}={quote(replacement, safe='')}")
        elif key == "reason" and str(reason) != raw_value:
            new_pairs.append(f"{key}={quote(str(reason), safe='')}")
            changed.append("body:reason")
        else:
            new_pairs.append(pair)
    if not changed:
        return body, []
    return "&".join(new_pairs), changed


def _has_target_param(url: str, body: str | None) -> bool:
    query_keys = {key for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)}
    if query_keys & set(_TARGET_QUERY_PARAMS):
        return True
    if body and body.lstrip().startswith("{"):
        try:
            payload = json.loads(body)
        except ValueError:
            return False
        return isinstance(payload, dict) and bool(set(payload) & set(_TARGET_BODY_KEYS))
    if body:
        body_keys = {key for key, _ in parse_qsl(body, keep_blank_values=True)}
        return bool(body_keys & set(_TARGET_QUERY_PARAMS))
    return False


def strip_headers(headers: dict[str, str]) -> dict[str, str]:
    """Drop transport headers; the HTTP client recomputes them."""
    return {k: v for k, v in headers.items() if k.lower() not in _HOP_BY_HOP_HEADERS}


def _disable_env_proxies(session: object) -> None:
    """Honour empty proxy config as a true direct connection."""
    try:
        session.trust_env = False  # type: ignore[attr-defined]
    except AttributeError:
        pass


def save_template(template: Template, path: Path | str | None = None) -> Path:
    return template.save(path)


def load_template(path: Path | str | None = None) -> Template | None:
    target = Path(path) if path else TEMPLATE_PATH
    if not target.is_file():
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        return Template(**payload)
    except (ValueError, TypeError) as exc:
        raise TemplateError(f"unreadable template at {target}: {exc}") from exc


@dataclass
class ReplayResult:
    status: int | None
    body: str
    error: str | None
    elapsed_ms: int
    client: str


def send(
    template: Template,
    username: str,
    reason: int,
    user_id: str | None = None,
    sec_uid: str | None = None,
    proxy: str = "",
    timeout: int = 30,
) -> ReplayResult:
    """Send one mutated replay. Transport failures return error, never raise."""
    url, headers, body, _changed = template.mutate(username, reason, user_id, sec_uid)
    headers = strip_headers(headers)
    proxies = {"http": proxy, "https": proxy} if proxy else None

    started = time.perf_counter()
    try:
        try:
            from curl_cffi import requests as impersonated  # type: ignore

            client_name = "curl_cffi"
            with impersonated.Session(impersonate="chrome") as session:
                if not proxy:
                    _disable_env_proxies(session)
                response = session.request(
                    template.method,
                    url,
                    headers=headers,
                    data=body,
                    proxies=proxies,
                    timeout=timeout,
                )
        except ImportError:
            import requests

            client_name = "requests"
            with requests.Session() as session:
                if proxy:
                    session.proxies.update({"http": proxy, "https": proxy})
                else:
                    _disable_env_proxies(session)
                response = session.request(
                    template.method,
                    url,
                    headers=headers,
                    data=body,
                    timeout=timeout,
                )
        elapsed = int((time.perf_counter() - started) * 1000)
        return ReplayResult(
            status=response.status_code,
            body=response.text,
            error=None,
            elapsed_ms=elapsed,
            client=client_name,
        )
    except Exception as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return ReplayResult(
            status=None, body="", error=f"{type(exc).__name__}: {exc}", elapsed_ms=elapsed, client="error"
        )
