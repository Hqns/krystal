"""Playwright session: login, profile resolution, report dialog, request sniffing.

The browser is the authority for submission: the page itself computes valid
signatures, and every report-shaped request seen on the network layer becomes
a replay template while its response feeds the classifier. Dialog automation
is best-effort with a manual-completion fallback, and the sniffer makes both
paths equivalent.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from ttreport.replay import Template
from ttreport.resolver import ResolveError, Target, parse_profile_html, PROFILE_URL

PROFILE_DIR = Path.home() / ".ttreport" / "browser-profile"
_NOTIFY = Callable[[str], None]


class BrowserError(Exception):
    pass


# UI phrasings that correspond to a catalog reason code; the catalog label
# itself is the last candidate.
_REASON_UI_CANDIDATES: dict[str, list[str]] = {
    "Bullying": ["bullying", "harassment"],
    "Hate": ["hate speech", "hate"],
    "Violence": ["violence", "violent"],
    "Sexual Content": ["sexual", "nudity"],
    "Porn": ["porn", "nudity", "sexual"],
    "Sexual Abuse": ["sexual", "abuse"],
    "Suicide or Self-Harm": ["suicide", "self-harm"],
    "Dangerous Content": ["dangerous"],
    "Drugs": ["drugs", "regulated goods"],
    "Firearms or Weapons": ["weapons", "firearms"],
    "Sharing Personal Info": ["personal information", "private information", "personal"],
    "Human Exploitation": ["exploitation", "trafficking"],
    "Under Age": ["under age", "age", "child"],
    "Animal Abuse": ["animal"],
    "Criminal Activities": ["criminal", "scam"],
}


def ui_candidates(reason_label: str) -> list[str]:
    return _REASON_UI_CANDIDATES.get(reason_label, []) + [reason_label.lower()]


class _Sniffer:
    """Records report-shaped requests and their response, anywhere in the context.

    TikTok web submits reports as a GET to /aweme/.../feedback/ carrying
    reason= in the query; older flows used /api/report/... or a JSON/form
    POST whose body carries reason fields, so matching covers all three. A
    POST always wins over a stray GET on the same URL. Every request seen is
    logged for diagnostics.
    """

    def __init__(self) -> None:
        self.request: dict | None = None
        self.response: tuple[int, str] | None = None
        self._response_url: str | None = None
        self.seen: list[str] = []

    def reset(self) -> None:
        self.request = None
        self.response = None
        self._response_url = None
        self.seen = []

    @staticmethod
    def _matches(url: str, method: str, post_data: str | None) -> bool:
        """Identify the one report submission among all page traffic.

        Submissions land on *.tiktok.com; telemetry lives on tiktokv/tiktokw
        hosts (mssdk, mcs, slardar) and routinely carries reason/user_id
        strings, so it is excluded by host. Three shapes qualify: the GET
        feedback submission (reason= in the query), /api/report or
        /node/report paths, or a body-carrying POST with reason fields.
        """
        host = urlsplit(url).netloc.lower()
        if not host.endswith("tiktok.com"):
            return False
        lowered = url.lower()
        if "/aweme/feedback" in lowered and "reason=" in lowered:
            return True
        if method == "POST" and (
            "/api/report" in lowered or "/node/report" in lowered
        ):
            return True
        if method == "POST" and post_data:
            body = post_data.lower()
            return "reason" in body and (
                "report" in body or "object_id" in body or "user_id" in body
            )
        return False

    def on_request(self, request: object) -> None:
        url = getattr(request, "url", "")
        method = getattr(request, "method", "GET")
        try:
            post_data = getattr(request, "post_data", None)
        except Exception:
            # Binary (non-UTF-8) bodies make Playwright's decoder raise;
            # latin-1 keeps bytes 1:1 so body matching still sees fields.
            try:
                buffer = getattr(request, "post_data_buffer", None)  # type: ignore[attr-defined]
                post_data = buffer.decode("latin-1") if buffer else None
            except Exception:
                post_data = None
        matched = self._matches(url, method, post_data)
        entry = f"{method} {url[:110]}"
        if not self.seen or self.seen[-1] != entry:
            self.seen.append(entry)
            if len(self.seen) > 40:
                self.seen.pop(0)
        if not matched:
            return
        if method == "POST" or self.request is None:
            try:
                # all_headers() includes Cookie (which replay auth needs);
                # the plain headers property omits it
                headers = dict(request.all_headers())  # type: ignore[attr-defined]
            except Exception:
                headers = dict(getattr(request, "headers", {}) or {})
            # service-worker flag can reorder request/response events; drop a
            # response captured for some earlier request, but keep one that
            # already belongs to this url
            if self._response_url is not None and self._response_url != url:
                self.response = None
                self._response_url = None
            self.request = {
                "url": url,
                "method": method,
                "headers": headers,
                "post_data": post_data,
            }

    def on_response(self, response: object) -> None:
        url = getattr(response, "url", "")
        if self.request is not None:
            if url != self.request["url"]:
                return
        elif "/report" not in url.lower() and "/aweme/feedback" not in url.lower():
            return
        try:
            body = response.text()  # type: ignore[attr-defined]
        except Exception:
            body = ""
        try:
            status = response.status  # type: ignore[attr-defined]
        except Exception:
            status = None
        self.response = (status, body)
        self._response_url = url


@dataclass
class ReportOutcome:
    status: int | None
    body: str
    template: Template | None
    mode: str  # "auto" | "manual" | "none"
    elapsed_ms: int
    detail: str = ""


class BrowserSession:
    def __init__(
        self,
        proxy: str = "",
        profile_dir: Path | None = None,
        timeout_ms: int = 30000,
        notify: _NOTIFY | None = None,
    ) -> None:
        self.proxy = proxy
        self.profile_dir = Path(profile_dir) if profile_dir else PROFILE_DIR
        self.timeout_ms = timeout_ms
        self.notify = notify or (lambda _message: None)
        self._sniffer = _Sniffer()
        self._pw = None
        self._context = None

    # lifecycle

    def start(self) -> "BrowserSession":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserError("playwright is not installed (pip install playwright)") from exc

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        # Service-worker-originated traffic only appears on context-level
        # events, and only when this flag is set before the driver starts.
        os.environ.setdefault("PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS", "1")
        self._pw = sync_playwright().start()
        launch_kwargs: dict = {
            "headless": False,
            "viewport": {"width": 1280, "height": 900},
            "locale": "en-US",
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if self.proxy:
            launch_kwargs["proxy"] = {"server": self.proxy}
        try:
            self._context = self._pw.chromium.launch_persistent_context(
                str(self.profile_dir), **launch_kwargs
            )
        except Exception as exc:
            self.close()
            raise BrowserError(f"could not launch browser: {exc}") from exc

        # Context-level listeners see every page, frame, popup, and (with the
        # flag above) service worker in the session.
        self._context.on("request", self._sniffer.on_request)  # type: ignore[union-attr]
        self._context.on("response", self._sniffer.on_response)  # type: ignore[union-attr]
        if not self._context.pages:
            self._context.new_page()
        return self

    @property
    def page(self) -> object:
        pages = getattr(self._context, "pages", []) if self._context else []
        if not pages:
            self._context.new_page()  # type: ignore[union-attr]
            pages = self._context.pages  # type: ignore[union-attr]
        return pages[0]

    def close(self) -> None:
        for closer in (getattr(self._context, "close", None), getattr(self._pw, "stop", None)):
            if closer is None:
                continue
            try:
                closer()
            except Exception:
                pass
        self._context = None
        self._pw = None

    def __enter__(self) -> "BrowserSession":
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # session state

    def cookies(self) -> list[dict]:
        if not self._context:
            return []
        try:
            return self._context.cookies()  # type: ignore[union-attr]
        except Exception:
            return []

    def is_logged_in(self) -> bool:
        return any(
            cookie.get("name") == "sessionid" and cookie.get("value")
            for cookie in self.cookies()
        )

    def login(self, wait_seconds: int = 300) -> bool:
        """Open TikTok and wait for the operator to complete login."""
        if self.is_logged_in():
            return True
        page = self.page
        page.goto("https://www.tiktok.com/?lang=en", wait_until="domcontentloaded",
                  timeout=self.timeout_ms)
        self.notify("Log into TikTok in the open browser window…")
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if self.is_logged_in():
                return True
            time.sleep(2)
        return False

    # reads

    def resolve(self, username: str) -> Target:
        """Fetch identifiers through the logged-in browser."""
        if self._context is None:
            raise BrowserError("session not started")
        page = self.page
        self._sniffer.reset()
        try:
            page.goto(
                PROFILE_URL.format(username=username),
                wait_until="domcontentloaded",
                timeout=self.timeout_ms,
            )
            # <script> tags are never "visible"; wait for attachment only
            page.wait_for_selector(
                "script#__UNIVERSAL_DATA_FOR_REHYDRATION__",
                state="attached",
                timeout=15000,
            )
            html = page.content()
        except Exception as exc:
            raise ResolveError(f"browser could not load profile: {exc}") from exc
        try:
            return parse_profile_html(html, username)
        except ResolveError as exc:
            if "captcha" in page.url.lower() or "verify" in page.url.lower():
                raise ResolveError("profile load hit a TikTok challenge page") from exc
            raise

    # submission

    def report(
        self,
        username: str,
        reason_label: str,
        wait_seconds: int = 45,
        manual_wait_seconds: int = 90,
    ) -> ReportOutcome:
        """Drive the report dialog; fall back to manual completion.

        Either way the sniffer captures the request (-> replay template) and
        the response (-> classification).
        """
        if self._context is None:
            raise BrowserError("session not started")
        page = self.page
        self._sniffer.reset()

        started = time.perf_counter()
        try:
            page.goto(
                PROFILE_URL.format(username=username),
                wait_until="domcontentloaded",
                timeout=self.timeout_ms,
            )
        except Exception as exc:
            return ReportOutcome(None, "", None, "none", 0, f"navigation failed: {exc}")

        self._sniffer.reset()
        completed = "none"
        if self._drive_dialog(page, reason_label):
            outcome = self._await_outcome(wait_seconds)
            if outcome is not None:
                completed = "auto"

        if completed == "none":
            self.notify(
                f"Could not finish the dialog automatically; please report @{username} "
                f"by hand in the open window (choosing a reason like “{reason_label}”). "
                "I am capturing the request and response."
            )
            outcome = self._await_outcome(manual_wait_seconds)
            if outcome is not None:
                completed = "manual"

        elapsed = int((time.perf_counter() - started) * 1000)
        if completed == "none" or outcome is None:
            return ReportOutcome(None, "", self._template(username), "none", elapsed,
                                 "no report request observed")
        status, body = outcome
        return ReportOutcome(status, body, self._template(username), completed, elapsed)

    def capture(self, username: str, wait_seconds: int = 180) -> Template:
        """Drive the report dialog automatically, then save the request.

        Falls back to waiting for a hand-made report when the dialog cannot
        be driven; either way the sniffer captures the signed request and its
        response.
        """
        if self._context is None:
            raise BrowserError("session not started")
        page = self.page
        self._sniffer.reset()
        page.goto(PROFILE_URL.format(username=username), wait_until="domcontentloaded",
                  timeout=self.timeout_ms)
        self._sniffer.reset()
        if self._drive_dialog(page, "Bullying"):
            self.notify(f"Dialog driven for @{username}; waiting for the submission…")
        else:
            self.notify(
                f"Could not drive the dialog; report @{username} by hand in the open "
                f"window. Waiting up to {wait_seconds}s to capture the request…"
            )
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if self._sniffer.request and self._sniffer.response is not None:
                template = self._template(username)
                if template is not None:
                    return template
            # wait_for_timeout (not sleep): the sync API dispatches request
            # and response events only while the main thread waits on Playwright
            page.wait_for_timeout(500)
        tail = ", ".join(self._sniffer.seen[-3:]) if self._sniffer.seen else "none"
        state = (
            f"request={'yes' if self._sniffer.request else 'no'}, "
            f"response={'yes' if self._sniffer.response else 'no'}"
        )
        try:
            pages = getattr(self._context, "pages", []) if self._context else []
            where = "; ".join(p.url for p in pages) or "no pages"
        except Exception:
            where = "unknown"
        raise BrowserError(
            f"no report request seen within {wait_seconds}s "
            f"({state}; last requests: {tail}; window at: {where})"
        )

    def _template(self, username: str) -> Template | None:
        captured = self._sniffer.request
        if not captured:
            return None
        return Template.from_network(
            url=captured["url"],
            method=captured["method"],
            headers=captured["headers"],
            post_data=captured["post_data"],
            source_target=username,
        )

    def _await_outcome(self, wait_seconds: int) -> tuple[int, str] | None:
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            # a submission needs both the matched request and its response;
            # an early "/report"-shaped response (reasons catalog) is not one
            if self._sniffer.request is not None and self._sniffer.response is not None:
                return self._sniffer.response
            # pumps Playwright events into the sniffer (see capture())
            try:
                self.page.wait_for_timeout(250)
            except Exception:
                time.sleep(0.25)
        return None

    def _drive_dialog(self, page: object, reason_label: str) -> bool:
        """Walk the report flow with selectors proven against the live dialog.

        Chain: Actions menu -> Report entry -> "Report account" scenario ->
        reason rows (the requested label when it appears, else the generic
        Something-else -> first-row walk) -> Submit. Returns True only if a
        submit click was performed; the network layer decides whether the
        submission actually happened.
        """
        # profile pages hydrate slowly, especially through a proxy
        try:
            page.wait_for_selector(
                "[aria-label='Actions'], [data-e2e='user-more']", timeout=25000
            )
        except Exception:
            pass
        menu_selectors = [
            "[role='button'][aria-label='Actions']",
            "[data-e2e='user-more']",
        ]
        entry_selectors = [
            '[data-e2e=\'user-report\'] >> text="Report"',
            "p:text-is('Report')",
        ]
        if not _click_first(page, menu_selectors, timeout=8000):
            self.notify("Could not open the more menu; finishing by hand.")
            return False
        # popover mounts asynchronously; a late menu renders no rows in time
        _settle(page, 600)
        if not _click_first(page, entry_selectors, timeout=6000):
            # the click may have toggled an already-open menu shut, or the
            # popover never opened; one more menu cycle is cheap
            _click_first(page, menu_selectors, timeout=4000)
            _settle(page, 700)
            if not _click_first(page, entry_selectors, timeout=6000):
                self.notify("Could not find the Report entry; finishing by hand.")
                return False
        _settle(page, 1200)

        submit_selectors = [
            "button:has-text('Submit')",
            "[data-e2e*='submit']",
            "button:has-text('Report')",
            "text=Send",
        ]
        # One round per dialog state: scenario -> reason levels -> submit page.
        for _ in range(6):
            if _click_first(page, submit_selectors, timeout=1200):
                return True
            row_clicked = False
            for candidate in ui_candidates(reason_label):
                if _click_first(
                    page,
                    [f"[data-e2e='report-card-reason'] >> text={candidate}"],
                    timeout=1500,
                ):
                    row_clicked = True
                    break
            if row_clicked:
                _settle(page, 700)
                continue
            if _click_first(page, ['text="Something else"'], timeout=1500):
                _settle(page, 700)
                continue
            if not _click_first(
                page, ["[data-e2e='report-card-reason']"], timeout=2500
            ):
                break
            _settle(page, 700)
        return False


def _settle(page: object, ms: int) -> None:
    """Wait in-page so Playwright keeps dispatching during the pause."""
    try:
        page.wait_for_timeout(ms)  # type: ignore[attr-defined]
    except Exception:
        time.sleep(ms / 1000)


def _click_first(page: object, selectors: list[str], timeout: int = 4000) -> bool:
    for selector in selectors:
        try:
            locator = page.locator(selector).first  # type: ignore[attr-defined]
            locator.wait_for(state="visible", timeout=timeout)
            locator.click(timeout=timeout)
            return True
        except Exception:
            continue
    return False
