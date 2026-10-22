# ttreport

Unlike the tools this replaces, ttreport verifies every attempt against TikTok's actual response. It runs a hybrid engine: a real browser for login and dialog-driven submission, and an impersonated HTTP session for fast replay of captured report requests.

## What it does

Reports **user profiles** only. Each attempt is classified from the actual response body (`ACK`, `REJECT`, `CAPTCHA`, `RATELIMIT`, `UNKNOWN`, `ERROR`), written to `results.jsonl` and shown live. HTTP 200 alone is never treated as success (TikTok answers rejected requests with HTTP 200 and `status_msg: "url doesn't match"`). Output colors target dark terminal backgrounds.

What it cannot do: force a ban. Whether a report results in action is TikTok's moderation decision, not the tool's.

## Install

```bash
cd ttreport
pip install -e .            # or: pip install -e ".[fast]" for Chrome TLS impersonation
playwright install chromium
ttreport doctor             # verify environment
```

## First run

```bash
ttreport            # guided wizard: login, targets, reason, go
```

## Commands

| Command | Purpose |
|---|---|
| `ttreport` | Guided wizard (no arguments) |
| `ttreport login` | Open headed Chromium, log in once; session persists in `~/.ttreport/browser-profile` |
| `ttreport capture` | Report a target once by hand; the genuine signed request is saved as a replay template |
| `ttreport run --targets file.txt --reason 9007` | Report targets from a file (or `--targets @user1,@user2`) |
| `ttreport run --dry-run --targets file.txt` | Resolve targets, submit nothing |
| `ttreport reasons` | Print the reason-code catalog |
| `ttreport doctor` | Check dependencies, Chromium, config, proxy (`--live` spends one API call) |

### `run` options

```
--targets FILE_OR_LIST   file with one @username/profile-URL per line, or comma list
--reason CODE            reason code from `ttreport reasons` (wizard picks interactively)
--proxy URL              override configured proxy (http://user:pass@host:port)
--delay MIN MAX          seconds between submissions (default: config 8-20)
--count N                session cap for this run (default: config 50)
--engine {auto,browser,replay}
--dry-run                resolve only, zero submissions
--audit PATH             audit JSONL path (default ./results.jsonl)
```

## Configuration: `~/.ttreport/config.json`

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

Proxy resolution order: `--proxy` flag > `proxy` config > NextProxy pool > direct connection.

- **`proxy`**: your own rotating endpoint, e.g. `http://user:pass@host:port`. Empty string means a true direct connection (the tool warns before running).
- **`nextproxy`**: fetches from [nextproxy.site](https://nextproxy.site). The API key goes in the `X-API-Key` header. The pool is fetched **once per run** (`/api/proxies?format=json&limit=N`), then rotated locally per request, never one API call per report. `country` is a 2-letter ISO filter or empty; `type` is `https`, `socks4`, `socks5`, or `all`.

```bash
ttreport doctor         # shows which proxy source is active (key is masked)
ttreport doctor --live  # spends exactly one API call testing the proxy source
```

## How it works

1. **`login`**: persistent Chromium profile; waits until the `sessionid` cookie exists.
2. **`capture`** (optional, one-time): you press Report once by hand; the tool sniffs the genuine signed `POST /api/report/` request from the network layer and stores it as a template. No DevTools copy-paste.
3. **`run`**: resolves each `@username` to its numeric ID through the logged-in session, then submits: replay engine if a template exists (fast, verified: 3 consecutive rejections disable it for the run and fall back), browser engine otherwise (drives the real report dialog, sniffs the response for classification). Captcha pauses with the window open for you to solve.

## Reason codes

Sourced from the public `TikTok-Mass-Reporter` catalog (15 codes: violence, bullying, hate, self-harm, sexual content, scams/personal info, etc.). Listed by `ttreport reasons`. Runtime responses are the authority: the tool logs what TikTok actually returned for each code.

## Disclaimer

For use on accounts you have legitimate reason to report. Automated reporting violates TikTok's Terms of Service; the operator is responsible for how this is used. Outcomes are never guaranteed.
