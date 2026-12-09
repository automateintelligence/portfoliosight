# Gate change: A-PS-07, the day sequence is driven by the lake sync, not by the Tiingo downloader

Date: 2026-12-09. For the owner and the coordinator.

This is the second change to A-PS-07 today. The first is #221's
(`2026-12-09_gate-change_a-ps-07-ten-sessions.md`: 3 sessions became 10, a seed is never
`pending`). Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09, relayed
by the coordinator): change the frozen checks that pin the old rules to the single-source rules,
each in its own commit with a one-page note. A-PS-07 is not in the plan's D3 table row for P5, but
one of its legs runs code P5 removes.

## Why

`test_statuses_and_catalog_over_a_sequence_of_days` called
`download.run("refresh", providers={"tiingo": fake})`, the Tiingo walk that P5.1 removes
(single price source spec 2026-11-16, section 9 P5). The status rule itself (`status_for`, ten
sessions, never `pending`) stays, and so does its boundary test, which is not changed here.
Fresh data now arrives through the lake sync (`scripts/sync_lake.py`, P2), and the nightly
recomputes every status against `D_G` before a build (P4). The sequence follows that path.

## The sequence, old and new, leg by leg

Old symbols OKA, STL, SEED, SEED2, GONE with a fake Tiingo provider; new symbols VTI, SGOV, AAPL,
SEED2, GONE, MSFT with the fixture lake (QSE layout, one lake run per day), `run_sync` (forced) and then
the nightly's recompute (`manifest.restatus` and `write_catalog`). Same dates, same `D_G`s.

| Day (`D_G`) | Old leg (every status asserted) | New leg (same statuses, exact values) |
|---|---|---|
| Mon 02-23 (02-20) | refresh of OKA, GONE, STL: OKA `ok`, STL `stale`, SEED `stale` (adjustments 01-30), SEED2 `ok`, GONE `unavailable`; SEED prices current | lake: VTI to 02-20, SGOV to 02-04: VTI `ok`, SGOV `stale` (last date 02-04), AAPL `stale` (adjustments 01-30, prices current), SEED2 `ok`, GONE `unavailable`. The seeds were stored `pending`; none is `pending` after |
| Tue 02-24 (02-23) | all refreshed; OKA, STL (last date 02-11), SEED, SEED2 `ok`; SEED becomes `seed+tiingo` with adjusted-through 02-23; SEED2 stays `seed`, 02-20 | lake: VTI and AAPL to 02-23, SGOV to 02-11: all `ok` (SGOV stale to ok, last date 02-11; AAPL stale to ok); AAPL becomes `lake` with adjusted-through 02-23; SEED2 stays `seed`, 02-20 |
| Fri 02-27 (02-26) | STL stays at 02-11 = D-10: `ok`, last date = adjusted-through = 02-11 | SGOV stays at 02-11 = D-10: `ok`, last date = adjusted-through = 02-11 |
| Sat 02-28 (02-27) | STL 11 sessions behind: `ok` to `stale`; others `ok` | SGOV 11 sessions behind: `ok` to `stale` (last date 02-11); others `ok` |
| Sun 03-01 (02-27), the 1st | one successful fetch restores STL: `ok`, last date 02-27; GONE requested (the monthly retry), still `unavailable` with a reason | the lake vouches SGOV to 02-27: `stale` to `ok`, last date 02-27; GONE untouched: `unavailable`, same reason, entry unchanged, no record |
| Mon 03-02 (02-27) | not the 1st: GONE not requested; no record invented | no lake run, the recompute alone: nothing moves; no record invented for GONE or MSFT |
| Tue 03-03 (03-02), new | none | the lake vouches MSFT, `unavailable` since the start: it becomes `ok`, `source: lake`, tier 1, no reason, with a record and a catalog row; GONE (nobody vouches it) stays `unavailable`. Added after Codex round 1 so the claim "until the lake vouches it" is tested |
| after every step | `meta/symbols.json` lists exactly the `ok` ids, `tiers_served` = their tiers, rows equal their entries | unchanged: the same `_check_catalog` |

Checked that the sequence bites on both sides of the boundary: with the served window set to 9
sessions the 02-27 step fails (SGOV `stale`, expected `ok`); set to 11, the 02-23 step fails.

## What retires

- The request counts ("the stale symbol was visited", "GONE requested 0 times except on the 1st",
  "the seeds were not requested"): there is no request.
- The rule "an unavailable symbol is re-requested on the 1st of a month" and "a provider's empty
  frame makes a symbol unavailable": both were the Tiingo walk's. The kept rule is the observable
  half: an unavailable symbol is left as it is on every day (including the 1st), keeps its reason
  and gets no record, and is served only when the lake vouches it (P2). The claim text says so.
- `SymbolMeta` and `download.run` pins in the docstring and `INTERFACES.md`.

## Not changed

- The status boundary test (57 dates, lags 0 to 12, three sources, Thanksgiving week).
- The ten-session rule, `status_for`, the claim's first two clauses.
- `.frozen`: only the A-PS-07 entry is recomputed (conductor's digest functions). It had drifted
  after #221's change as well; the recompute takes both in.

To restore A-PS-07 as #221 left it, revert this commit; then P5.1's removal of
`portfoliosight/data/download.py` makes its sequence leg fail (`cannot import ...download`).

Result: A-PS-07 alone with the manifest's command: 2 passed, before and after P5.1.
