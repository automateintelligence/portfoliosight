# Gate change: A-PS-30, the nightly fetches no prices and publishes only behind the lake gate

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision PS-Div-Q2 of 2026-12-09, answer a, the plan's decision D3):
change the frozen checks that pin the old rules to the single-source rules, each in its own
commit with a one-page note. This note covers A-PS-30 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md`) moves every
price fetch to the laptop (owner decision 1: "KS-001 fetches no prices") and lets the 02:00 build
publish only when the lake's prices are as new as its date (decision 6, section 3.1: "if the
evening run did not happen, it publishes nothing and the site keeps the last generation").
A-PS-30 pinned the opposite on four points (plan D3 table, `test_a_ps_30_...py:10-16`,
`676-702` before this change):

- the nightly takes price providers (`run(*, store, now, providers, build_fn=None)`);
- it asks the TSP provider for the funds one session behind;
- one failed tsp.gov fetch marks TSP `stale` and the run still publishes;
- it publishes from a store that has no lake record.

Plan PR P4 (`docs/plans/2026-11-17-single-price-source-plan.md`, tasks P4.1 and P4.2) makes the
product change. It was marked BLOCKED-D3 until this check changed.

## The change

| Gate file | Leg | Before | After |
|---|---|---|---|
| `tests/test_a_ps_30_generation_publish_atomic.py` | docstring claim and pinned interface | `run(*, store, now, providers, build_fn=None)`; fake Tiingo and TSP providers; the provider budget | `run(*, store, now, build_fn=None)`; no provider; `socket.socket` replaced by a class that fails the test on any internet socket (AF_INET, AF_INET6), in every leg (a process pool's local AF_UNIX pairs pass); the lake record `meta/lake.json` and the gate rule pinned |
| same, setup of every leg | store | records and catalog only | the same, plus a lake record (every non-TSP entry; `started_at` 2026-10-08 01:05 UTC, after the 20:00 UTC close of `D_G` = 2026-10-07; `vouched_through`, the latest date that run vouches) |
| same, `test_tsp_fetch_failure_marks_stale_and_still_publishes` | TSP failure | replaced | `test_the_lake_gate_decides_publication_and_nothing_is_fetched`: with no lake record, a run started at 19:50 UTC and saved after the close, a record without `started_at`, and a latest vouched date of the session before `D_G`, the run builds nothing, writes no key under `tensors/{G}/` or `meta/{G}/`, leaves the bytes of `meta/current.json` as they were (the previous generation) and records a `publish` error in `meta/status.json`; with both conditions met the same store publishes G whole |
| `manifest.yaml` | A-PS-30 claim | "... and marks TSP stale (not failed) when the tsp.gov fetch breaks" | "... fetches no prices (no provider, no network), and publishes only when the lake record allows it ..." |
| `INTERFACES.md` | API and nightly | `run(*, store, now, providers, build_fn=None)` | `run(*, store, now, build_fn=None)`, no provider, no network, behind the lake gate |
| `docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` | A-PS-30 claim, setup, observation (6), kind | the TSP failure leg | the lake gate leg, with a pointer to this note |
| `.frozen` | A-PS-30 entry | `96f9b4ee...`, file `037f9987...` | recomputed with conductor's own digest functions; only the A-PS-30 entry moved |

## Why the new form is not weaker

- Every orchestration leg is unchanged and still asserted: generation.json written once, five
  tensors then an interrupt, the rerun builds exactly the 13 missing, the pointer switches only
  after the 18th key and presets.json, nothing under `meta/{G}/` is rewritten, a published
  generation is not rebuilt, the oldest generation is pruned and the previous kept, and every
  tensor ends on `D_G` with no row after it used (store A against store B, real builds).
- "Never fetches" was a claim on the providers given; it is now checked on the process: any
  internet socket the run opens fails the leg.
- A publication now needs a lake record that proves its prices; four refusals are pinned with
  exact times either side of the close, and the publish after them shows the gate is the only
  thing that held them back.

## Not changed

- The TSP rule moves to the laptop sync (plan P2.7, `portfoliosight/data/tsp_sync.py`), whose
  own tests cover a failed tsp.gov download. A-PS-30 no longer says anything about TSP fetches.
- A-PS-31 calls the same nightly with providers over a store with no lake record (its setup is
  "A-PS-30's result"). It is not in the plan's D3 table and is not changed here. It fails once
  P4 lands; its own gate change needs the owner's word.
- Every other frozen check. A-PS-07 and 59 changed in #221; A-PS-02, 03, 04, 06, 10, 14 belong
  to P5.
- The earlier drift of the A-PS-30 entry (PR #198 changed lines 728-730 after the 2026-11-11
  freeze; `conductor gate verify` listed it, see `2026-12-09_gate-change_a-ps-10-fred-host.md`)
  is taken into the new entry with this change, since the entry is recomputed from the file.

Expected state: A-PS-30 fails on the product until P4.2 lands in the next commits (the nightly
still requires `providers`).
