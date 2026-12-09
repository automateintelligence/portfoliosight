# Gate change: A-PS-59 allows a served symbol to be 10 trading days old

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision PS-Div-Q2 of 2026-12-09, answer a, the plan's decision D3):
change the nine frozen checks that pin the old rules to the single-source rules, each in its own
commit with a one-page note. This note covers A-PS-59 only.

## Why

A-PS-59 is the live check of the served catalog: it reads `portfoliosight.ai` and the manifest in
R2. It pins the 3-session served rule. The single price source spec
(`docs/specs/2026-11-16-single-price-source-design.md`, section 7.1, owner decision 7 of
2026-11-16) serves a late fund, with its date, for 10 trading days. Once plan task P2.9
(`SERVED_WITHIN_SESSIONS = 10`) is live, a fund 4 to 10 sessions late is correctly `ok` and
listed, and the old check would call that a failure.

## The change

| Gate file | Leg | Before | After |
|---|---|---|---|
| `tests/test_a_ps_59_served_symbols_current.py` | docstring claim | dates within 3 XNYS trading days of `D_G` | within 10 |
| same | `MAX_TRADING_DAYS_BEHIND` | `3` | `10` |
| same | `_oldest_allowed` docstring | "session 3 trading days before D_G" | "session 10 trading days before D_G" |
| same | test name | `..._within_three_trading_days` | `..._within_ten_trading_days` |
| same | failure message | "(D_G - 3 sessions)" | "(D_G - {MAX_TRADING_DAYS_BEHIND} sessions)" |
| `manifest.yaml` | A-PS-59 claim | "within 3 trading days of D_G" | "within 10 trading days of D_G" |
| `docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` | A-PS-59 claim and observation | `D_G − 3` | `D_G − 10`, with a pointer to this note |

## What the new form keeps

- The date bound is looser on purpose: that is the owner's decision, not a test convenience. It
  is still an exact bound on both `adjusted_through` and `last_date`, counted in XNYS sessions
  with the test's own `exchange_calendars` (the 21-day lookup range always holds more than 10
  sessions, and the test asserts it).
- Every other leg is unchanged: `/api/symbols` equals the manifest's `ok` set in both directions;
  no `pending`, `stale` or `unavailable` symbol is listed; all 16 TSP ids are listed and dated;
  the tiers agree; the runbook's dated personal-use decision.

## Not changed

- The check stays live: it needs `PS_GATE_SECRET` and the R2 keys, and reads production.
- No new leg is added (for example "no manifest entry is `pending`"): the live manifest may still
  hold `pending` entries written under the old rule until the lake takes those funds.
- A-PS-07 changes in its own commit and note (`2026-12-09_gate-change_a-ps-07-ten-sessions.md`);
  A-PS-02, 03, 04, 06, 10, 14 and 30 are other agents' work.
