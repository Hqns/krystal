"""CLI entry point: argparse subcommands, rich tables, and the wizard."""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from urllib.parse import urlsplit

from rich.console import Console
from rich.live import Live
from rich.markup import escape
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from ttreport import __version__
from ttreport import reasons as reasons_mod
from ttreport.browser import BrowserError, BrowserSession
from ttreport.config import CONFIG_PATH, ConfigError, load as load_config
from ttreport.engine import RunOptions, RunSummary, resolve_proxy, run as engine_run
from ttreport.proxy_source import ProxySourceError, fetch_random
from ttreport.replay import Template, TemplateError, load_template
from ttreport.resolver import ResolveError
from ttreport.targets import parse_file, parse_lines, parse_token

console = Console()

_CLASS_STYLE = {
    "ACK": "bright_green",
    "REJECT": "bright_red",
    "CAPTCHA": "bright_magenta",
    "RATELIMIT": "bright_yellow",
    "UNKNOWN": "bright_white",
    "ERROR": "bright_red",
    "RESOLVED": "bright_green",
    "FAILED": "bright_red",
}


def _bullet(message: str) -> None:
    console.print(f"[bright_cyan]*[/bright_cyan] {escape(str(message))}")


# shared tables


def _reason_table() -> Table:
    table = Table(title="Reason codes (ttreport run --reason CODE)")
    table.add_column("Code", style="bright_cyan", justify="right")
    table.add_column("Reason")
    for code, label in reasons_mod.entries():
        table.add_row(str(code), label)
    return table


def _run_table() -> Table:
    table = Table(title="Attempts (classified responses)")
    table.add_column("#", justify="right", style="#a0a0a0")
    table.add_column("Target")
    table.add_column("Engine", style="#a0a0a0")
    table.add_column("Result")
    table.add_column("HTTP", justify="right")
    table.add_column("ms", justify="right")
    table.add_column("Detail", style="#a0a0a0", max_width=48)
    return table


def _summary_table(summary: RunSummary) -> Table:
    table = Table(title="Run summary")
    table.add_column("Metric")
    table.add_column("Value")
    table.add_row("Engine", summary.engine_used)
    for name in (
        "ACK", "REJECT", "CAPTCHA", "RATELIMIT", "UNKNOWN", "ERROR", "RESOLVED", "FAILED"
    ):
        value = summary.counts.get(name)
        if value:
            style = _CLASS_STYLE.get(name, "")
            cell = f"[{style}]{name}[/]" if style else name
            table.add_row(cell, str(value))
    if not summary.dry_run:
        table.add_row("Attempts", str(summary.attempts))
    if summary.pool_size:
        table.add_row("NextProxy pool", f"{summary.pool_size} nodes")
    if summary.credits_remaining:
        table.add_row("NextProxy credits", str(summary.credits_remaining))
    if not summary.dry_run and summary.audit_path:
        table.add_row("Audit log", escape(summary.audit_path))
    table.add_row("Outcome", escape(summary.stopped_reason))
    return table


# live view during a run


class RunView:
    """Renders rows as they arrive; falls back to plain lines when piped."""

    def __init__(self) -> None:
        self.table = _run_table()
        self.live = Live(
            self.table, console=console, refresh_per_second=4, vertical_overflow="visible"
        )
        self._live_on = False

    def start(self) -> None:
        if console.is_terminal:
            self.live.start()
            self._live_on = True

    def render(self, row: dict) -> None:
        style = _CLASS_STYLE.get(row["classification"], "")
        result = f"[{style}]{row['classification']}[/]" if style else row["classification"]
        status = str(row["status"]) if row["status"] is not None else "-"
        if self._live_on:
            self.table.add_row(
                str(row["n"]),
                escape(row["target"]),
                escape(row["engine"]),
                result,
                status,
                str(row["elapsed_ms"]),
                escape(row["detail"]),
            )
            self.live.update(self.table)
        else:
            console.print(
                f"{row['n']:>3}  {row['target']:<24.24} {escape(row['engine']):<18.18} "
                f"{result:<17} {status:>4} {row['elapsed_ms']:>6}ms  {escape(row['detail'])}"
            )

    def pause(self, message: str) -> None:
        was_on = self._live_on
        if was_on:
            self.live.stop()
        try:
            console.input(f"[bright_yellow]{escape(message)}[/bright_yellow] ")
        except EOFError:
            pass
        if was_on:
            self.live.start()

    def stop(self) -> None:
        if self._live_on:
            self.live.stop()
            self._live_on = False


# commands


def cmd_reasons(_args: argparse.Namespace) -> int:
    console.print(_reason_table())
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    rows: list[tuple[str, str, str]] = [
        ("ttreport", __version__, ""),
        ("python", sys.version.split()[0], ""),
    ]
    for module in ("rich", "playwright", "curl_cffi", "requests"):
        installed = importlib.util.find_spec(module) is not None
        rows.append(
            (f"dep {module}", "installed" if installed else "missing", "" if installed else "bright_red")
        )

    chromium = _chromium_status()
    rows.append(("chromium", chromium, "bright_yellow" if chromium.startswith(("missing", "playwright")) else ""))

    try:
        config = load_config()
    except ConfigError as exc:
        config = None
        rows.append(("config", f"error: {exc}", "bright_red"))
    if config is not None:
        rows.append(
            (
                "config",
                str(CONFIG_PATH) if CONFIG_PATH.is_file() else f"{CONFIG_PATH} (defaults)",
                "",
            )
        )
        if config["proxy"]:
            rows.append(("proxy source", f"static {config['proxy']}", ""))
        elif config["nextproxy"]["api_key"]:
            key = config["nextproxy"]["api_key"]
            masked = key[:14] + "..." if len(key) > 14 else "set"
            rows.append(
                (
                    "proxy source",
                    f"nextproxy ({config['nextproxy']['type']}, "
                    f"pool {config['nextproxy']['pool_size']}, key {masked})",
                    "",
                )
            )
        else:
            rows.append(("proxy source", "direct connection (no proxy configured)", "bright_yellow"))

    try:
        template = load_template()
    except TemplateError as exc:
        template = None
        rows.append(("replay template", f"error: {exc}", "bright_red"))
    if template is not None:
        parts = urlsplit(template.url)
        rows.append(
            (
                "replay template",
                f"{template.method} {parts.netloc}{parts.path} (from @{template.source_target})",
                "bright_green",
            )
        )
    elif config is not None:
        rows.append(("replay template", "not captured - browser engine will be used", "bright_yellow"))

    profile_dir = Path.home() / ".ttreport" / "browser-profile"
    if profile_dir.is_dir():
        rows.append(("browser profile", str(profile_dir), ""))
    else:
        rows.append(("browser profile", "absent - run `ttreport login`", "bright_yellow"))

    if args.live:
        if config is None or not config["nextproxy"]["api_key"]:
            rows.append(("nextproxy live check", "skipped (no api key configured)", "bright_yellow"))
        else:
            try:
                node = fetch_random(config["nextproxy"], timeout=config["timeout"])
                rows.append(("nextproxy live check", f"ok: {node} (1 API call spent)", "bright_green"))
            except ProxySourceError as exc:
                rows.append(("nextproxy live check", f"failed: {exc}", "bright_red"))

    table = Table(title="ttreport doctor")
    table.add_column("Check")
    table.add_column("Status")
    for label, value, style in rows:
        cell = f"[{style}]{escape(value)}[/]" if style else escape(value)
        table.add_row(label, cell)
    console.print(table)
    if not args.live:
        console.print("[#a0a0a0]Add --live to spend exactly one NextProxy call testing the proxy source.[/]")
    return 0


def _chromium_status() -> str:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return "playwright not installed"
    if sys.platform == "win32":
        root = Path.home() / "AppData" / "Local" / "ms-playwright"
    else:
        root = Path.home() / ".cache" / "ms-playwright"
    matches = sorted(root.glob("chromium-*")) if root.is_dir() else []
    if not matches:
        return "missing - run: playwright install chromium"
    return f"installed ({matches[-1].name})"


def cmd_login(args: argparse.Namespace) -> int:
    config = load_config()
    proxy, pool = resolve_proxy(config, args.proxy, _bullet)
    browser_proxy = proxy or (f"http://{pool.proxies[0]}" if pool else "")
    console.print(f"Browser egress: {escape(browser_proxy or 'direct connection')}")

    with BrowserSession(proxy=browser_proxy, notify=_bullet) as session:
        if session.is_logged_in():
            console.print("[bright_green]Already logged in.[/bright_green]")
            return 0
        if session.login(wait_seconds=args.wait):
            console.print("[bright_green]Login complete - session stored in the browser profile.[/bright_green]")
            return 0
    console.print("[bright_red]No login detected within the wait window.[/bright_red]")
    return 1


def cmd_capture(args: argparse.Namespace) -> int:
    config = load_config()
    token = args.target or Prompt.ask("Target (@username or profile URL)")
    username = parse_token(token)
    if not username:
        console.print(f"[bright_red]invalid target:[/bright_red] {escape(token)}")
        return 1

    proxy, pool = resolve_proxy(config, args.proxy, _bullet)
    browser_proxy = proxy or (f"http://{pool.proxies[0]}" if pool else "")

    with BrowserSession(proxy=browser_proxy, notify=_bullet) as session:
        if not session.is_logged_in():
            console.print("[bright_red]Not logged in - run `ttreport login` first.[/bright_red]")
            return 1
        template = session.capture(username, wait_seconds=args.wait)
        path = template.save()

    console.print(f"[bright_green]Template saved:[/bright_green] {escape(str(path))}")
    parts = urlsplit(template.url)
    console.print(f"  {template.method} {escape(parts.netloc + parts.path)}")
    has_cookie = any(name.lower() == "cookie" for name in template.headers)
    if has_cookie:
        console.print("  [bright_green]session cookie captured[/bright_green]")
    else:
        console.print("  [bright_yellow]no cookie header captured - replay may be rejected[/bright_yellow]")
    try:
        _, _, _, changed = template.mutate(username, next(iter(reasons_mod.CATALOG)))
        console.print(f"  replay will rewrite: {escape(', '.join(changed))}")
    except TemplateError as exc:
        console.print(f"[bright_yellow]warning:[/bright_yellow] {escape(str(exc))}")
    return 0


def _parse_targets(raw: str) -> list[str]:
    looks_like_path = (
        Path(raw).is_file()
        or ("/" in raw or "\\" in raw)
        or (raw.lower().endswith((".txt", ".lst", ".csv")) and not raw.startswith("@"))
    )
    parsed = parse_file(raw) if looks_like_path else parse_lines(raw)
    for bad in parsed.invalid:
        console.print(f"[bright_yellow]skipping invalid target:[/bright_yellow] {escape(bad)}")
    if not parsed.valid:
        raise ValueError(f"no valid targets found in {raw!r}")
    return parsed.valid


def _build_options(args: argparse.Namespace) -> RunOptions:
    targets = _parse_targets(args.targets)

    if args.reason:
        code = reasons_mod.parse(args.reason)
    elif sys.stdin.isatty():
        console.print(_reason_table())
        code = reasons_mod.parse(str(IntPrompt.ask("Reason code")))
    else:
        raise ValueError("--reason is required when running non-interactively")

    if args.count is not None and args.count < 1:
        raise ValueError("--count must be at least 1")

    delay: tuple[int, int] | None = None
    if args.delay:
        low, high = args.delay
        if low < 1 or high < low:
            raise ValueError("--delay MIN MAX requires 1 <= MIN <= MAX")
        delay = (low, high)

    return RunOptions(
        targets=targets,
        reason_code=code,
        engine=args.engine,
        dry_run=args.dry_run,
        count=args.count,
        delay_range=delay,
        proxy=args.proxy,
        audit_path=args.audit,
    )


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config()
    options = _build_options(args)

    view = RunView()
    view.start()
    try:
        summary = engine_run(
            options,
            config,
            notify=_bullet,
            render=view.render,
            pause=view.pause,
        )
    finally:
        view.stop()

    console.print(_summary_table(summary))
    console.print(
        "[#a0a0a0]ACK means TikTok accepted the report request - it does not mean "
        "the target was actioned.[/]"
    )

    if summary.dry_run:
        return 0 if summary.counts.get("RESOLVED") else 1
    return 0 if summary.attempts else 1


def cmd_wizard(_args: argparse.Namespace) -> int:
    config = load_config()
    console.print("[bold]ttreport[/bold] - TikTok profile reporter")
    console.print(
        "[#a0a0a0]Every attempt is verified against TikTok's response. No ban is guaranteed.[/]"
    )

    profile_dir = Path.home() / ".ttreport" / "browser-profile"
    if not profile_dir.is_dir() and Confirm.ask(
        "No browser login yet - open the browser to log in now?", default=True
    ):
        if cmd_login(argparse.Namespace(proxy="", wait=300)) != 0:
            console.print("[bright_yellow]Continuing without a confirmed login.[/bright_yellow]")

    try:
        template = load_template()
    except TemplateError:
        template = None
    if template is None and Confirm.ask(
        "No replay template yet. Capture one now? (report a single target by hand)",
        default=True,
    ):
        token = Prompt.ask("Target to report once by hand (@username)")
        if cmd_capture(argparse.Namespace(target=token, proxy="", wait=180)) != 0:
            console.print(
                "[bright_yellow]Capture incomplete - the browser engine will be used instead.[/bright_yellow]"
            )

    console.print(_reason_table())

    raw_targets = Prompt.ask("\n[bold]Targets[/bold] (@user, comma list, or file path)")
    code = reasons_mod.parse(str(IntPrompt.ask("Reason code")))
    count = IntPrompt.ask("Max reports this run", default=config["session_cap"])
    engine = Prompt.ask("Engine", choices=["auto", "browser", "replay"], default="auto")
    dry = Confirm.ask("Dry run first? (resolves targets, submits nothing)", default=True)
    if not Confirm.ask(
        f"Start with {len(raw_targets.split(','))} target token(s), reason {code}?", default=True
    ):
        console.print("Cancelled.")
        return 0

    args = argparse.Namespace(
        targets=raw_targets,
        reason=str(code),
        engine=engine,
        count=count,
        delay=None,
        dry_run=dry,
        proxy="",
        audit=None,
    )
    return cmd_run(args)


# entry point


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ttreport",
        description=(
            "TikTok profile reporter with hybrid browser/replay engines and "
            "per-response verification."
        ),
    )
    parser.add_argument("--version", action="version", version=f"ttreport {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("wizard", help="interactive step-by-step run (default)")
    sub.add_parser("reasons", help="list reason codes")

    doctor = sub.add_parser("doctor", help="check environment, config, template, proxy source")
    doctor.add_argument(
        "--live", action="store_true", help="spend exactly one API call testing the proxy source"
    )

    login = sub.add_parser("login", help="open the browser and wait for TikTok login")
    login.add_argument("--proxy", default="", help="proxy override, http://ip:port")
    login.add_argument("--wait", type=int, default=300, help="seconds to wait for login")

    capture = sub.add_parser(
        "capture", help="sniff one signed report request for the replay engine"
    )
    capture.add_argument("target", nargs="?", default="", help="@username or profile URL")
    capture.add_argument("--proxy", default="", help="proxy override, http://ip:port")
    capture.add_argument("--wait", type=int, default=180, help="seconds to wait for the request")

    run_p = sub.add_parser("run", help="report a list of profile targets")
    run_p.add_argument(
        "--targets", required=True, help="@usernames, comma list, or a file path"
    )
    run_p.add_argument("--reason", help="reason code from `ttreport reasons` (prompted if omitted)")
    run_p.add_argument("--engine", choices=("auto", "browser", "replay"), default="auto")
    run_p.add_argument("--count", type=int, help="max reports this run (default: session_cap)")
    run_p.add_argument(
        "--delay", nargs=2, type=int, metavar=("MIN", "MAX"), help="seconds between reports"
    )
    run_p.add_argument(
        "--dry-run", action="store_true", help="resolve targets only; submit nothing"
    )
    run_p.add_argument("--proxy", default="", help="proxy override, http://ip:port")
    run_p.add_argument(
        "--audit", type=Path, default=None, help="audit JSONL path (default ./results.jsonl)"
    )
    return parser


_HANDLERS = {
    "wizard": cmd_wizard,
    "reasons": cmd_reasons,
    "doctor": cmd_doctor,
    "login": cmd_login,
    "capture": cmd_capture,
    "run": cmd_run,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    command = args.command
    if command is None:
        if sys.stdin.isatty():
            command = "wizard"
        else:
            parser.print_help()
            return 0

    try:
        return _HANDLERS[command](args)
    except ConfigError as exc:
        console.print(f"[bright_red]config error[/bright_red] {escape(str(exc))}")
    except (ProxySourceError, TemplateError, BrowserError, ResolveError) as exc:
        console.print(f"[bright_red]error[/bright_red] {escape(str(exc))}")
    except FileNotFoundError as exc:
        console.print(f"[bright_red]error[/bright_red] {escape(str(exc))}")
    except ValueError as exc:
        console.print(f"[bright_red]error[/bright_red] {escape(str(exc))}")
    except EOFError:
        console.print(
            "\n[bright_yellow]no interactive input available - run the wizard inside a terminal[/bright_yellow]"
        )
        return 1
    except KeyboardInterrupt:
        console.print("\n[bright_yellow]interrupted[/bright_yellow]")
        return 130
    return 1
