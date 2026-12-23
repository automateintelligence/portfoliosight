# Gate change: A-PS-07 serves a fund for 10 trading days; a seed is never `pending`

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision PS-Div-Q2 of 2026-12-09, answer a, the plan's decision D3):
change the nine frozen checks that pin the old rules to the single-source rules, each in its own
commit with a one-page note. This note covers A-PS-07 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md`) changes two
rules that A-PS-07 pins:

- Section 7.1 and owner decision 7 of 2026-11-16: a late fund keeps being served, with its date,
  for 10 trading days. Before, it was 3.
- Section 6: `pending` is no longer given. A record with `source: seed` takes its status from its
  dates, like every other record.

Plan task P2.9 (`docs/plans/2026-11-17-single-price-source-plan.md`) makes the product change.
It was marked BLOCKED-D3 until this check changed.

## The change

| Gate file | Leg | Before | After |
|---|---|---|---|
| `tests/test_a_ps_07_served_means_current.py` | docstring claim and pinned `status_for` | `ok` within 3 XNYS sessions; `pending` for `source == "seed"` | `ok` within 10 XNYS sessions whatever the source, `seed` included; never `pending` |
| same, `test_status_rule_boundaries_on_the_xnys_calendar` | boundary grid | lags 0 to 6, boundary 3/4; two sources; seed is `pending` | lags 0 to 12, boundary 10/11; three sources (`tiingo`, `seed+tiingo`, `seed`) under the same rule; an old seed is `stale`, a current or D-10 seed is `ok` |
| same | trading days, not calendar days | Monday 2026-03-09, D-3 = 2026-03-04 (weekend) | 2026-12-02, D-10 = 2026-11-17 and D-11 = 2026-11-16 (Thanksgiving week); D-10 `ok`, D-11 `stale` |
| same, `test_statuses_and_catalog_over_a_sequence_of_days` | the days sequence | STL behind at 02-06, refreshed to 02-23 (`ok`), `stale` at 4 sessions behind; both seeds `pending` throughout until refreshed | STL behind at 02-04 (11 sessions, `stale`), refreshed to 02-11 (`ok`), still `ok` at D-10 (D_G 02-26), `stale` at D-11 (D_G 02-27), `ok` after one fetch. The seeds, stored `pending` as the old rule wrote them, take the date rule: the one with old adjustments is `stale` until its refresh, the current one is `ok` and listed |
| `manifest.yaml` | A-PS-07 claim | "D - 3 ... seeded symbols are pending until their first tail refresh" | "D - 10 ... a seed record follows the same date rule and is never pending" |
| `docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` | A-PS-07 claim, setup, observation | the same, in the assertions source | the same change, with a pointer to this note |

## Why the new form is not weaker

- The rule is still exact on both sides: `ok` at D-10 and `stale` at D-11, checked on 57 dates
  across 2026 for every pair of lags 0 to 12 and three sources (507 cases per date, was 98).
- A seed record is now checked under the date rule in both directions (old `stale`, current `ok`)
  instead of being exempt from it.
- Every other leg is unchanged and still asserted: `stale` recovers to `ok` after one fetch;
  `meta/symbols.json` is exactly the `ok` ids with their tiers; `unavailable` is requested only
  on the 1st of a month; no record is invented for a 404 symbol.

## Not changed

- The downloader's interface (`download.run`), including "after a successful tail refresh a
  seed's `source` becomes `seed+tiingo`". The Tiingo downloader retires in P5 under its own
  gate change.
- Every other frozen check. A-PS-59 changes in its own commit and note
  (`2026-12-09_gate-change_a-ps-59-ten-sessions.md`); A-PS-02, 03, 04, 06, 10, 14 and 30 are
  other agents' work.

Expected state: A-PS-07 fails on the product until P2.9 lands in the next commits
(`SERVED_WITHIN_SESSIONS = 10`, no `seed` branch in `status_for`).
