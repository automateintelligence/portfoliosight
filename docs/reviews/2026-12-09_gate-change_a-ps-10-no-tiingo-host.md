# Gate change: A-PS-10 no longer allows `api.tiingo.com`, and its log leg watches the alert sender

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note. This note covers A-PS-10 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md` section 9, PR
P5; plan D3 table) removes the Tiingo adapter, so no code under the scoped directories may name
`api.tiingo.com`. A-PS-10 allowed it, required the scan to find at least one hit for it ("the scan
saw no adapter") and ran its log leg against `TiingoProvider`.

This PR carries #222's A-PS-10 commit (FRED's host) and #226's `tests/test_hygiene.py` commit as
cherry-picks: main has both, this stack's base does not, and this change edits the same lines. A
later merge of main sees the same patches.

## The change

Allowed hosts of the static leg:

- Before: `api.tiingo.com`, `www.tsp.gov`, `api.mailchannels.net`, any
  `<name>.r2.cloudflarestorage.com`, and `fred.stlouisfed.org` (since #222).
- After: `www.tsp.gov`, `api.mailchannels.net`, any `<name>.r2.cloudflarestorage.com`, and
  `fred.stlouisfed.org`. Exact host match as before: no wildcard, no pattern.

| Gate file | Leg | Before | After |
|---|---|---|---|
| `tests/test_a_ps_10_allowed_hosts_and_redaction.py` | `ALLOWED_HOSTS`, docstring and claim | five hosts with Tiingo | four; the claim names no Tiingo |
| same | `test_host_parser_examples` | the Tiingo prices URL parses to `api.tiingo.com`, and `api.tiingo.com.evil.example` is refused | both kept (the parser still extracts the host; the look-alike is still refused), and the Tiingo prices URL itself is now a refused example |
| same | `test_static_scan_of_scoped_modules`, control hits | at least one `api.tiingo.com` hit and `providers/tiingo.py` among the scanned files | at least one `www.tsp.gov` hit (kept) and `providers/tsp.py` among the scanned files; the Tiingo control is gone with the adapter. `yfinance`, `qse.env` and every other forbidden host are unchanged |
| same | `test_tiingo_adapter_logs_never_carry_the_key` | the adapter, key from `TIINGO_API_KEY`, replayed 200, 404 and 429; no key and no `Token ` value in any log line; a log line each for the 404 and the 429 | `test_alert_sender_logs_never_carry_a_secret`: the alert sender (`portfoliosight/data/alerts.py`, the code that holds secrets now), given `PS_SYNC_HC_URL`, `PUSHOVER_TOKEN`, `PUSHOVER_USER`, `PS_PUSHOVER_URL` carrying sentinel markers; a `post` that raises an error whose text carries the address and the keys, one that answers 500, one that answers 200; no value and no sentinel fragment in any log, stdout or stderr line; no `Token ` value that is not a redaction marker; a log line for the 500 and one for the failed request. `send_alert` never raises. Checked that it bites: logging the exception text in `alerts.py` fails it |
| `manifest.yaml` | A-PS-10 claim | names `api.tiingo.com`; "the Tiingo adapter" | names the four hosts; "the alert sender" |
| `INTERFACES.md` | A-PS-10 bullet | "one of the five allowed hosts" | four, a Tiingo URL refused |
| `docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` | A-PS-10 index line, heading, claim, setup, observation | Tiingo, the adapter and its key | as above |
| `.frozen` | A-PS-10 entry | `11fd01b7...` (#222) | recomputed with conductor's own digest functions; only the A-PS-10 entry moved |

## Not changed

- The scope (the five directories, the two excluded files), the `yfinance` rule, the `qse.env`
  rule, the exact-host rule. Any other host in scope still fails.
- `tests/test_hygiene.py` gets the same host list in the P5.1 commit (it is a product test, not a
  gate file).
- Every other check.

## Expected state

Before P5.1 lands in this PR, the static leg fails on `portfoliosight/data/providers/tiingo.py:30`
(the one remaining `api.tiingo.com` literal): the product still has the adapter. After P5.1 the
whole file passes. The log leg and the parser examples pass now.
