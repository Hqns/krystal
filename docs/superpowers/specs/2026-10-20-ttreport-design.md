# ttreport: Design Spec

**Date:** 2026-10-20 · **Status:** Approved by operator · **Location:** `D:\MAJANGA\ttreport`

## Context

Successor to `gladiatorber/Tiktok-Report-Ban-Tool` (the78-line tool proven inert: TikTok's gateway rejects its unsigned requests with `status_msg: "url doesn't match"` while the tool prints green success on HTTP 200). Six reference repos were analyzed:

- `JoyNath1337/TikTok-Mass-Reporter`: only real source: `tls_client` TLS impersonation,15 reason codes, success string `Thanks for your feedback`; flawed by status-200-as-success, `except: pass`, infinite loop.
- `qPro420/TikTok-Report-Tool`: closed `.exe`; method is capture-and-replay of a signed Request URL from DevTools.
- `LytexWZ/TikTok-Unbanner`: theater (source admits fake), `whi3per/TikTok-Ban-Bot`: two-line website redirect, `janitha00/tiktok-mass-report-bot`: no source, `L?ader.zip` **quarantined by Windows Defender as malware** (never extract).

**Convergent finding:** the only method that ever lands reports is capture-and-replay of a genuine signed report request from a real logged-in browser session. No reference verifies results honestly: that is this project's differentiator.

## Goal and success criteria

Reports that actually register, verified per-response, never inferred from HTTP status alone. Every attempt classified honestly and written to an audit log. **No ban guarantees**: action on a report is TikTok's moderation decision; the README says so plainly.

Success criteria:

1. A run against a real target produces `ACK` classifications only when the response body contains the platform's acknowledgment or a verified-ok JSON result.
2. Rejected/challenged requests are labeled `REJECT`/`CAPTCHA`: never shown as success.
3. `--dry-run` submits nothing.
4. Automated tests pass without network access.

## Scope (approved)

- **Targets:** user profiles only (videos/comments out of scope).
- **Engine:** hybrid: HTTP for cheap reads and replay; Playwright browser for login, dialog-driven submission, and request capture.
- **Resources:** one logged-in TikTok account, operator-supplied proxies (`https://console.nextproxy.site/`).
- **Interface:** zero-arg guided wizard for first-time users; subcommands (`login`, `capture`, `run`, `reasons`, `doctor`) for scripting, with a rich live results table either way.
- **Quality pass:** antislop review after implementation completes.

## Architecture

```
operator ──> CLI (argparse + rich)
             ├── wizard            zero-arg guided flow
             ├── login             headed Chromium, persistent profile, session saved
             ├── capture           sniff the genuine /api/report/ request → replay template
             ├── run               resolve targets → submit → classify → audit
             ├── reasons           print reason catalog
             └── doctor            environment / dependency / proxy checks

ttreport/
  config.py      JSON config, defaults, validation
  reasons.py    15-entry reason-code catalog
  targets.py     target list parsing (@name or profile URL, dedupe, file/args)
  resolver.py    @username → uid/secUid (browser primary, HTTP-JSON fallback)
  browser.py     persistent context, login detection, report-dialog drive, request sniffing
  replay.py      template mutation + impersonated HTTP session (curl_cffi → requests fallback)
  results.py     response classifier, JSONL audit writer, live table
  engine.py      run loop: engine selection, pacing, stop conditions, captcha pause
  cli.py         argparse entry, wizard, console output
```

### Engines

1. **Browser engine**: persistent Chromium profile (`~/.ttreport/browser-profile`) so login survives runs. Opens the target profile, drives the report dialog (reason selection, submit) with resilient multi-strategy locators; simultaneously sniffs `*/api/report/*` requests and responses on the page: the response feeds the classifier, the request feeds the replay template. If a captcha challenge appears, the run pauses with the visible window for the operator to solve, then resumes. If dialog automation cannot find a control, it falls back to instructing manual completion while still sniffing the network layer.
2. **Replay engine**: takes the captured template (URL + headers + body), mutates `object_id` (target) and `reason` (catalog code), and sends through a Chrome-impersonation HTTP session bound to the configured proxy. Mutation may invalidate the signature: validated at runtime: 3 consecutive `REJECT`s disable replay for the run and engine selection falls back to browser mode.

Engine selection per run: replay template exists → try replay first (fast), browser fallback; otherwise browser.

### Result classification (core differentiator)

Priority order, first match wins:

| Class | Rule |
|---|---|
| `CAPTCHA` | body/URL indicates captcha, verify, or challenge |
| `RATELIMIT` | HTTP 429 or rate-limit wording |
| `REJECT` | known rejection strings (`doesn't match`, `permission`, `login`, `verifyFp` failure) or JSON `status_code != 0` with error message |
| `ACK` | acknowledgment string (`thank`/`thanks for your feedback`, case-insensitive) or JSON `status_code == 0` **and** no error message |
| `UNKNOWN` | anything else: **not** counted as success |
| `ERROR` | transport failure: timeout, DNS, proxy failure |

Probe evidence that drives this design: `{"status_code":0,"status_msg":"url doesn't match"}`: an HTTP 200 with `status_code: 0` that is nonetheless a rejection.

### Pacing and stop conditions

- Jittered delay between submissions, default8–20s (config `delay_range`).
- Session cap, default 50 (config `session_cap`).
- Stop after3 consecutive `REJECT`s (config `stop_after_rejects`).
- Every request has a timeout (default 30s); no unbounded waits.

### Configuration: `~/.ttreport/config.json`

```json
{
  "proxy": "",
  "nextproxy": {
    "api_key": "",
    "type": "https",
    "country": "",
    "pool_size": 10
  },
  "delay_range": [8, 20],
  "session_cap": 50,
  "stop_after_rejects": 3,
  "timeout": 30
}
```

Proxy resolution order: `--proxy` flag > `proxy` config > NextProxy pool > direct connection. Proxy applies to both engines (Playwright `--proxy-server`, replay session proxy). Empty result = direct connection (warned, since it exposes the operator IP).

**NextProxy integration** (`nextproxy.site`, amendment 2026-10-20): the `nextproxy` block fetches nodes from the operator's own NextProxy account. Key facts established by live probe: auth via `X-API-Key` header; **one pool fetch per run** using `GET /api/proxies?format=json&limit=N` (parsed defensively: sliced to `pool_size` even if the server over-returns); `format=txt` was measured to ignore `limit` and stream the entire ~64k-node pool, so txt mode is reserved for `/api/random?format=txt` as the single-node fallback. The replay engine rotates the pool round-robin per request; the browser engine takes the first node for the whole session. Fetch failures (402 credits, timeout) degrade to direct connection with a warning instead of failing the run. `doctor` reports the active source with the key masked; `doctor --live` spends exactly one API call. Unit tests mock the HTTP layer entirely: zero credits during test runs.

### Audit trail: `results.jsonl`

One line per attempt: `ts, target, engine, reason_code, reason_label, classification, http_status, elapsed_ms, body_snippet, template_source`. The live table shows the same classifications in real time.

## Error handling

- All network calls carry explicit timeouts.
- Classification never collapses to "success on200".
- Captcha pause: browser run stops auto-submitting, window stays open, operator solves, `Enter` resumes.
- Proxy/auth failure → `ERROR` with clear message; run stops with summary rather than spinning.
- Config validation errors fail fast at startup with the offending field named.

## Testing

- **Unit (no network):** classifier table (ack, `url doesn't match`, captcha page, 429, ambiguous JSON → `UNKNOWN`), reason catalog integrity (15 unique codes), config defaults/validation, target parsing (handles `@name`, full profile URL, file input, dedupe, rejects malformed), template mutation (object_id/reason replaced, everything else preserved).
- **Integration:** `--dry-run` against a target list with the browser engine disabled: proves no submission path exists.
- **Live smoke (operator present):** one target, one report, engine logs classification + raw body to `results.jsonl`; operator confirms in TikTok UI.

## Dependencies

`playwright` (Chromium, abi3 wheels), `rich`, `curl_cffi` (Chrome TLS impersonation; graceful fallback to `requests` with weaker fingerprint and an honest warning). Python ≥3.10, stdlib elsewhere (argparse, json, unittest).

## Explicit non-goals

Video/comment reporting, multi-account pools, auto-captcha solving, ban-outcome guarantees, threading at scale. Each was ruled out by approved scope or by reliability reality.
