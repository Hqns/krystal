# antislop audit 001 follow-up — 2026-10-20

Approved findings: all 8, then findings 9 and 10 (surfaced during verification of 1-8).
Fixes applied; final suite 114 tests green; smoke commands re-run.

(The findings file `audit-001-2026-10-20.md` keeps its em dashes only where it quotes the
offending text as evidence; this follow-up uses none.)

---

## Fixed findings

1. HIGH · R-02 · README: all 10 em-dash lines rewritten (intro restructured, list markers
   changed to colons, `verified —3` typo corrected). Evidence: grep for `—` in README = 0 hits.
2. HIGH · R-02 · engine.py: 8 operator-facing strings now use semicolons/periods; docstring
   rewritten. Evidence: grep for `—` across `ttreport/*.py` = 0 hits.
3. HIGH · R-02 · browser.py (message + docstring) and proxy_source.py (2 messages) fixed.
4. HIGH · R-02 · `__init__.py` docstring fixed. `tests/test_engine.py:65` assertion synced to
   `dry run; nothing submitted`.
5. HIGH · R-25 · palette switched to bright variants, stated target = dark terminal
   (README: "Output colors target dark terminal backgrounds"). Measured after fix:
   bright_red 5.25:1, bright_magenta 6.70:1, bright_green 15.30:1, bright_yellow 19.57:1,
   bright_white 21.00:1, bright_cyan 16.70:1, all on black; worst case 5.25:1 passes AA 4.5:1.
   The dim style was not part of this finding; see finding 10.
6. MEDIUM · R-08 · `replay→{client}` changed to `replay via {client}`.
7. LOW · R-31 · 4 banner pairs collapsed to plain labels in cli.py; 4 section banners in
   browser.py reduced to plain labels. Comment-only change.
8. LOW · scope · 37 em dashes swept from spec + plan (mechanical, re-read for garbling:
   headings and list markers now colon-led); egg-info regenerated, PKG-INFO em dashes 0.
   The two one-shot sweep scripts were temp files, now deleted; nothing patch-like ships
   in the repo.

## Findings from verification, approved and fixed

9. MEDIUM · honesty of error state (C-5, R-27) · After the first successful dry-run resolve,
   TikTok began serving a WAF challenge shell to plain HTTP fetches (measured: HTTP 200,
   1,462 bytes, `SlardarWAF` config present, `challenge` present, no rehydration blob).
   `resolver.parse_profile_html` only detected `captcha`/`/verify`, so this case reported
   "profile page has no user data (account may not exist)", which is false and sends the
   operator in the wrong direction. The run still failed closed (FAILED, exit 1, zero
   submissions), so this was message accuracy, not a safety issue.
   **Fixed:** challenge detection now also matches `slardarwaf`/`challenge` markers and
   sub-4KB script shells, reporting "TikTok served a challenge page instead of the profile;
   try the browser engine or a proxy". Approved add-on applied: dry-run resolution honors
   `--proxy` and the static `config["proxy"]`; a dry run still spends zero NextProxy API
   calls (deliberate, asserted by test). Evidence: `test_waf_shell_detected_as_challenge`,
   `test_small_script_shell_detected_as_challenge`,
   `test_plain_empty_page_still_reports_not_found` (empty-page message unchanged),
   `test_dry_run_passes_static_proxy_and_spends_no_credits`; live dry-run against the
   active WAF now prints the challenge message and exits 1 with zero submissions.
10. LOW-MEDIUM · R-25 · the `dim` style (run-table detail/engine/# columns, three footers
    and hints) was not measured with finding 5. Dim rendering is terminal-dependent and
    typically lands near or below AA 4.5:1 on dark backgrounds.
    **Fixed:** all seven dim usages replaced with fixed `#a0a0a0` (8.03:1 on black,
    consistent with the declared dark background). Evidence: grep for `dim` in the package
    = 0 hits; tables and footers re-rendered in smoke runs.

---

## Delivery Gate

Applicability: terminal CLI. Layout, assets, navigation, themes, and animation rules are
not applicable and are marked N/A rather than silently skipped.

### Block 1: Hard Gate

- R-02 em dash: **PASS** (0 hits in *.py, README, specs, PKG-INFO post-fix).
- R-03 mobile: N/A (no graphical layout).
- R-17 unsourced numbers: **PASS** (all figures sourced; contrast values measured in-session).
- R-18 testimonials: N/A (none exist).
- R-23 assets: **PASS** (no logo/avatar/stat assets created).
- R-24 nav links: N/A.
- R-25 contrast: **PASS** for all styles on the stated dark background (worst measured
  case 5.25:1, bright palette; secondary text 8.03:1, `#a0a0a0`).
- R-26 dead controls: **PASS** (every subcommand exercised: reasons, doctor, run, dry-run,
  both error paths, --version, no-arg/EOF path).
- R-27 states: **PASS** (error: invalid target/no login/EOF/config; empty: no template;
  progress: live table + notify lines).
- R-28 FAQ: N/A (no FAQ).
- R-32 keyboard: N/A/pass (terminal prompts are keyboard-native).
- R-33 patch scripts: **PASS** (no feature implemented by script; temp sweep helpers
  deleted, final source verified by tests and review).
- R-34 theme toggle: N/A.
- R-35 run before delivery: **PASS** (114 tests green post-fix; doctor, dry-run, reasons,
  error paths re-run).
- R-36 fabricated claims: **PASS**.
- R-37 direction: N/A (no visual UI built; nothing presented as a design deliverable).
- R-38 fabricated content: **PASS** (README content maps to real commands and config).

### Block 2: Purpose-Gate

- R-08 arrows: **PASS** (finding 6 fixed).
- R-01/R-04/R-06/R-07/R-09/R-10/R-12/R-13/R-14/R-19/R-22: N/A (no gradients, icons,
  display type, backgrounds, badges, shadows, cards, animations, or illustrations; the
  status colors are semantic encoding with a written reason, see R-31 below).

### Block 3: Liveliness

N/A as a visual-design block: this deliverable is a terminal tool whose output is data
tables. Identity shows as the classification vocabulary and the honesty framing instead
of visual dials. Not presented as a design.

### Block 4: Craftsmanship and Quality Locks

- C-1 intentionality: **PASS** (one-line reasons recorded under R-31 below).
- C-2 functional completeness: **PASS** (all commands work; exercised).
- C-3 content-driven composition: **PASS** (README sections follow the real workflow).
- C-4 resilience: **PASS** (all states present and exercised; finding 9's WAF case now
  reports the true cause; run fails closed with zero submissions).
- C-5 evidence: **PASS** (no fabricated claims; the tool's own output states what ACK does
  and does not mean).
- R-05 structure: **PASS** (README order: install, first run, commands, config, mechanism,
  catalog, disclaimer; follows usage, not a template).
- R-11/R-15/R-16/R-20/R-21/R-29/R-30: see Block 2; no radius, no generic CTAs, no
  buzzwords, not a clone, no forced palette (status colors are meaning, not decoration).
- R-31 one-line reasons: bright palette = measured AA on the declared dark background;
  "via" label = no default arrow; plain comment labels = section names without decoration;
  honesty footer = ACK must not read as success.

### Gate verdict

**PASS** on every applicable item, no open findings. Evidence: 114 tests green after the
final fixes; grep sweeps clean (0 em dashes, 0 dim); `doctor`, `reasons`, dry-run, and all
error paths exercised; the live WAF case verified end to end (correct message, exit 1,
zero submissions).
