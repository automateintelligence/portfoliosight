# Gate change: A-PS-04, from "the seed script converts the lake" to "the lake sync converts the lake"

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note. This note covers A-PS-04 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md` sections 1 and
9, P5; plan D3 table) retires the one-time seed script `scripts/seed_r2_from_lake.py`: the lake is
the source of every non-TSP history, kept current by the sync, not a one-time seed. The seed wrote
`status: pending` (`scripts/seed_r2_from_lake.py:177`), which the 10-session rule retired (#221,
A-PS-07: a seed is never `pending`). A-PS-04 pinned that script on every leg. The properties it
protected still apply to the sync: the faithful conversion `tr_index = adj_close / adj_close[0]`,
rows past the vouched date price-only, and QSE's files never written to.

## The change

| Leg | Before | After |
|---|---|---|
| Subject | `seed_r2_from_lake.py --lake DIR --adjusted-through DATE` | `sync_lake.run_sync(lake=, store=, now=, force=True)` over the same fixture lake in QSE's layout (`eod_history/`, `_adjusted_through.json`, `_corporate_actions_state.json`) |
| Conversion: `tr_index[0] == 1.0`, day ratios equal `adj_close` ratios within 1e-12, `close` unchanged, every lake row kept, `div_cash` and `split_factor` null, a control that the adjustment mattered | kept | kept, same tolerances, same three fixture symbols |
| Rows after the cut are price-only | after `--adjusted-through` | after each symbol's vouched date (VTI 2026-03-13, SGOV 03-12, AAPL 03-06; 6 price-only rows checked) |
| Entries | `source: seed`, `status: pending` | `source: lake`, `status: ok` by the date rule, `adjusted_through` the vouched date, first and last date; never `seed`, `seed+tiingo` or `pending` |
| Drifted lake (a post-cut row with `adj_close != close`) uploads nothing | pinned | retired: the cut was the owner's flag and the drift test stood in for a vouch. The sync takes the vouched date from QSE and keeps later rows price-only |
| 1,000-file floor, 999 files refused | pinned | retired with the seed (`--adjusted-through` and the floor were the seed's) |
| Missing path refused, message names the path, nothing written | exit non-zero | `LakeUnreadable` naming the path; the same for a lake with no vouch file and a garbled one; zero store keys, no lake file created |
| `--dry-run` writes nothing and prints each symbol's latest adjustment date | pinned | writes nothing (kept); the per-symbol adjustment report was the seed's output, retired |
| Lake files byte-identical, no new file under the lake | all runs | all runs, and the refused runs; the snapshot also holds directories, so an empty directory the sync creates fails it (Codex round 1) |

Test count: 4 inner tests before (clean lake, drifted lake, dry run, missing or small lake), 3 after (clean lake, dry run, unreadable lakes).
Checked that it bites: with `eod_to_record` using `close` instead of `adj_close`, or leaving rows
after the vouched date with an index, the clean-lake test fails.

Also changed with it: the claim in `manifest.yaml`, the index line and the A-PS-04 section of
`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md`, and the A-PS-04 `.frozen` entry
(only that entry, computed with conductor's own digest functions).

## Not changed

- `tests/fixtures/lake/*.parquet` (kept as data).
- The manifest timeout for A-PS-04 (900 s), the property kind, the tolerances.
- The sync's own tests (P2): the `source` labels, withheld list, archive and the take rule.

Result: run alone with the manifest's command, 3 passed on the product as it is, and it still will
after P5.1 (the check imports no module P5.1 removes).
