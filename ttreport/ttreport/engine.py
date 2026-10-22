"""Run loop: engine selection, pacing, stop conditions, audit.

Engine rules: replay template exists -> try replay first (fast, proxy-rotated);
otherwise browser (dialog-driven, sniffer-verified). Three consecutive REJECTs
disable the run's engine, because a mutation that invalidates the captured
signature surfaces exactly that way, and CAPTCHA stops replay outright,
because a challenge can only be solved where a window exists.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ttreport.browser import BrowserError, BrowserSession
from ttreport.proxy_source import ProxyPool, ProxySourceError, fetch_pool
from ttreport.reasons import get as reason_label
from ttreport.replay import Template, TemplateError, load_template, send as replay_send
from ttreport.resolver import ResolveError, Target, resolve_http
from ttreport.results import Attempt, AuditLog, Classification, classify, snippet

DEFAULT_AUDIT = Path.cwd() / "results.jsonl"

Notify = Callable[[str], None]
Render = Callable[[dict], None]
Pause = Callable[[str], None]


@dataclass
class RunOptions:
    targets: list[str]
    reason_code: int
    engine: str = "auto"  # auto | browser | replay
    dry_run: bool = False
    count: int | None = None
    delay_range: tuple[int, int] | None = None
    proxy: str = ""
    audit_path: Path | None = None


@dataclass
class RunSummary:
    counts: dict[str, int] = field(default_factory=dict)
    attempts: int = 0
    engine_used: str = ""
    stopped_reason: str = "all targets processed"
    dry_run: bool = False
    audit_path: str = ""
    credits_remaining: str = ""
    pool_size: int = 0

    @property
    def acks(self) -> int:
        return self.counts.get("ACK", 0)


def resolve_proxy(config: dict, override: str, notify: Notify) -> tuple[str, ProxyPool | None]:
    """Static proxy wins; 'direct' forces no proxy; else one pool fetch; else direct."""
    if override.strip().lower() == "direct" or str(config["proxy"]).strip().lower() == "direct":
        notify("Proxy disabled by operator; traffic uses your own IP.")
        return "", None
    if override:
        return override, None
    if config["proxy"]:
        return config["proxy"], None
    cfg = config["nextproxy"]
    if cfg.get("api_key"):
        try:
            pool = fetch_pool(cfg, timeout=config["timeout"])
            notify(
                f"NextProxy pool: {len(pool)} nodes fetched"
                + (f" (credits: {pool.credits_remaining})" if pool.credits_remaining else "")
            )
            return "", pool
        except ProxySourceError as exc:
            notify(f"NextProxy unavailable ({exc}); continuing with direct connection")
    else:
        notify("No proxy configured; traffic uses your own IP (set proxy or nextproxy.api_key).")
    return "", None


def run(
    options: RunOptions,
    config: dict,
    notify: Notify = print,
    render: Render = lambda _row: None,
    pause: Pause = lambda message: input(message),
) -> RunSummary:
    summary = RunSummary(dry_run=options.dry_run)
    audit = AuditLog(options.audit_path or DEFAULT_AUDIT)
    summary.audit_path = str(audit.path)
    label = reason_label(options.reason_code)

    if options.dry_run:
        return _dry_run(options, config, summary, notify, render)

    proxy, pool = resolve_proxy(config, options.proxy, notify)
    if pool:
        summary.pool_size = len(pool)
        summary.credits_remaining = pool.credits_remaining
    browser_proxy = proxy or (f"http://{pool.proxies[0]}" if pool else "")

    template = None
    try:
        template = load_template()
    except TemplateError as exc:
        notify(f"template unusable ({exc}); using browser engine")

    engine = options.engine
    if engine == "replay" and template is None:
        notify("No replay template captured yet; falling back to browser engine.")
        engine = "browser"
    elif engine == "auto":
        engine = "replay" if template is not None else "browser"
    summary.engine_used = engine

    session = None
    if engine == "browser":
        try:
            session = BrowserSession(proxy=browser_proxy, notify=notify).start()
        except BrowserError as exc:
            summary.stopped_reason = f"browser unavailable: {exc}"
            return summary
        if not session.is_logged_in():
            session.close()
            summary.stopped_reason = "not logged in; run `ttreport login` first"
            return summary

    cap = options.count or config["session_cap"]
    delay_min, delay_max = options.delay_range or tuple(config["delay_range"])
    stop_after = config["stop_after_rejects"]
    consecutive_rejects = 0
    unknown_streak = 0
    rate_limit_hits = 0
    captcha_pauses = 0
    cache: dict[str, Target] = {}

    try:
        for index, username in enumerate(options.targets):
            if summary.attempts >= cap:
                summary.stopped_reason = f"session cap reached ({cap})"
                break
            if index:
                time.sleep(random.uniform(delay_min, delay_max))

            target = cache.get(username.lower())
            if target is None:
                try:
                    target = _resolve(
                        username, engine, session, browser_proxy, config, template
                    )
                    cache[username.lower()] = target
                except ResolveError as exc:
                    render(_row(index + 1, username, "resolve", "ERROR", None, 0, str(exc)))
                    audit.write(_attempt(username, "resolve", options.reason_code, label,
                                         "ERROR", None, 0, str(exc), str(exc)))
                    summary.counts["ERROR"] = summary.counts.get("ERROR", 0) + 1
                    continue

            row, classification, detail, elapsed, status, body = _submit(
                index + 1, engine, session, template, target, options, config, proxy, pool, label
            )
            render(row)
            audit.write(_attempt(username, engine, options.reason_code, label,
                                 classification.value, status, elapsed, snippet(body), detail))
            summary.attempts += 1
            summary.counts[classification.value] = summary.counts.get(classification.value, 0) + 1

            if classification is Classification.REJECT:
                consecutive_rejects += 1
                if consecutive_rejects >= stop_after:
                    summary.stopped_reason = (
                        f"{stop_after} consecutive rejections; engine disabled for this run "
                        "(captured signature likely invalid for mutated targets)"
                    )
                    break
            elif classification is Classification.UNKNOWN:
                consecutive_rejects = 0
                unknown_streak += 1
                if unknown_streak >= 5:
                    summary.stopped_reason = "5 unrecognised responses in a row; stopping"
                    break
            else:
                consecutive_rejects = 0
                unknown_streak = 0

            if classification is Classification.RATELIMIT:
                rate_limit_hits += 1
                if rate_limit_hits >= 2:
                    summary.stopped_reason = "rate limited twice; stopping"
                    break
                notify("Rate limited; waiting 45s before continuing…")
                time.sleep(45)
            elif classification is Classification.CAPTCHA:
                if engine == "replay":
                    summary.stopped_reason = (
                        "captcha in replay engine; rerun with --engine browser to solve it"
                    )
                    break
                captcha_pauses += 1
                if captcha_pauses >= 2:
                    summary.stopped_reason = "captcha appeared twice; stopping"
                    break
                pause("Solve the captcha in the browser window, then press Enter to continue…")
    except KeyboardInterrupt:
        summary.stopped_reason = "interrupted by operator"
    finally:
        if session is not None:
            session.close()

    return summary


def _resolve(username: str, engine: str, session: BrowserSession | None,
             browser_proxy: str, config: dict,
             template: Template | None = None) -> Target:
    if engine == "browser" and session is not None:
        return session.resolve(username)
    cookie = ""
    if template is not None:
        for name, value in template.headers.items():
            if name.lower() == "cookie":
                cookie = value
                break
    return resolve_http(
        username, timeout=config["timeout"], proxy=browser_proxy, cookies=cookie
    )


def _submit(index, engine, session, template, target, options, config, proxy, pool, label):
    if engine == "replay" and template is not None:
        node = pool.next() if pool else proxy
        result = replay_send(
            template, target.username, options.reason_code,
            user_id=target.user_id or None, sec_uid=target.sec_uid or None,
            proxy=node, timeout=config["timeout"],
        )
        classification, detail = classify(result.status, result.body, result.error)
        row = _row(index, target.username, f"replay via {result.client}", classification.value,
                   result.status, result.elapsed_ms, detail)
        return row, classification, detail, result.elapsed_ms, result.status, result.body

    outcome = session.report(target.username, label)
    if outcome.status is None and outcome.body == "":
        classification, detail = classify(None, "", outcome.detail or "no submission observed")
    else:
        classification, detail = classify(outcome.status, outcome.body)
    row = _row(index, target.username, f"browser:{outcome.mode}", classification.value,
               outcome.status, outcome.elapsed_ms, detail)
    return row, classification, detail, outcome.elapsed_ms, outcome.status, outcome.body


def _dry_run(options: RunOptions, config: dict, summary: RunSummary, notify: Notify,
             render: Render) -> RunSummary:
    summary.engine_used = "dry-run"
    # Static proxy and --proxy only; a dry run never spends a NextProxy API call.
    proxy = options.proxy or config["proxy"]
    if proxy:
        notify("Resolving through the configured proxy.")
    for index, username in enumerate(options.targets, start=1):
        try:
            target = resolve_http(username, timeout=15, proxy=proxy)
        except ResolveError as exc:
            render(_row(index, username, "resolve", "FAILED", None, 0, str(exc)))
            summary.counts["FAILED"] = summary.counts.get("FAILED", 0) + 1
            continue
        detail = f"id={target.user_id or '?'} sec={target.sec_uid[:16] or '?'}… nick={target.nickname!r}"
        render(_row(index, username, "resolve", "RESOLVED", None, 0, detail))
        summary.counts["RESOLVED"] = summary.counts.get("RESOLVED", 0) + 1
    summary.stopped_reason = "dry run; nothing submitted"
    notify("Dry run complete: targets resolved, zero submissions made.")
    return summary


def _row(index: int, target: str, engine: str, classification: str,
         status: int | None, elapsed_ms: int, detail: str) -> dict:
    return {
        "n": index,
        "target": target,
        "engine": engine,
        "classification": classification,
        "status": status,
        "elapsed_ms": elapsed_ms,
        "detail": detail[:80],
    }


def _attempt(target: str, engine: str, reason_code: int, label: str,
             classification: str, status: int | None, elapsed_ms: int,
             body: str, detail: str) -> Attempt:
    return Attempt(
        ts=AuditLog.now(),
        target=target,
        engine=engine,
        reason_code=reason_code,
        reason_label=label,
        classification=classification,
        http_status=status,
        elapsed_ms=elapsed_ms,
        body_snippet=body,
        detail=detail,
    )
