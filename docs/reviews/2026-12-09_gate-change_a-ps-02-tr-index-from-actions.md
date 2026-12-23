# Gate change: A-PS-02 builds its frame from the recorded rows, not through the Tiingo adapter

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note. This note covers A-PS-02 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md` section 9, PR
P5; plan `docs/plans/2026-11-17-single-price-source-plan.md`, D3 table) removes the Tiingo
adapter (`portfoliosight/data/providers/tiingo.py`). A-PS-02 reached the total-return math only
through that adapter: it replayed HTTP with `responses` into `TiingoProvider.fetch_daily` and fed
the returned frame to `returns.build_tr_index`. `build_tr_index` stays (the TSP fetch uses it
through `provider_rows_to_record`, `portfoliosight/data/returns.py:62`), so its legs still
describe live behavior.

## The change

| Leg | Before | After |
|---|---|---|
| Frame source | `TiingoProvider().fetch_daily(...)` over `responses` replaying the fixture | built in the test from the recorded raw rows (`_provider_frame`): tz-naive `DatetimeIndex` named `date`, float columns `close, adj_close, div_cash, split_factor` |
| Adapter request leg | at least one request to the prices URL; frame shape and values equal the fixture | retired with the adapter (nothing left to check; the frame is now the fixture) |
| tr_index reproduces the adjClose ratio each day, within 1e-5 | kept | kept, same tolerance, same five fixtures |
| action days: the raw close ratio differs from the tr ratio; a split is not shown as a jump | kept | kept |
| tr_index independent of adj_close (column dropped; column scrambled; control that the scramble differs) | kept | kept |
| fixtures hold the named splits and dividends | kept | kept |

Test count: 11 before, 11 after. Checked that it still bites: with dividends removed from
`build_tr_index`, 4 of the 11 fail.

Also changed with it: the claim in `manifest.yaml`, the claim and setup in
`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md`, and the A-PS-02 `.frozen` entry
(only that entry, computed with conductor's own digest functions, as #222 did for A-PS-10).

## Not changed

- The recorded fixtures under `tests/fixtures/provider/` (data, kept).
- Every tolerance and every other leg. No leg that still applies was loosened.
- The `INTERFACES.md` Providers bullet, which also describes the adapter; it changes with the
  A-PS-14 commit of this PR, the last check to pin the adapter.

Result: before and after, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q --noconftest
-p no:cacheprovider assertions/.../test_a_ps_02_tr_index_from_actions.py`: 11 passed.
