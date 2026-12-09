# Gate change: A-PS-03, from "a tail splices without a seam" to "the lake's record replaces the old one whole"

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note. This note covers A-PS-03 only.

## Why

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md`, section 6
"Whole record or nothing", section 9 P5; plan D3 table) retires the tail splice
(`returns.splice_tail`), the downloader that called it and its refresh planner
(`download.plan_refresh`). "The only code that joins a new tail onto an old record is the Tiingo
downloader, and it retires." Both legs of A-PS-03 ran that code. The property it protected, no
invented one-day return where two pieces of history meet, still applies to the lake path: the
sync replaces a fund's record with the lake's whole history, and a later lake run that re-bases
history must rewrite it whole.

## The change

| Leg | Before | After |
|---|---|---|
| Subject | `download.run("refresh")` with a fake Tiingo provider splices a tail onto a seed-style VTI record | `sync_lake.run_sync` (forced) over a lake built from the same recorded VTI rows replaces an old-source record (index scaled by 1.07 up to the cut, price-only after it) |
| Index against the reference, every day from 2026-01-02, tolerance 1e-5, seam day checked | against the all-provider index and the section 4.1 formula | against the lake's adjusted ratio and the section 4.1 formula, same tolerance, seam day still checked |
| Seam-day return must equal the true return within 1e-5 | kept | kept |
| Index up to the cut is kept (the tail is anchored on it) | pre-cut index unchanged within 1e-5 | reversed on purpose (spec 6): every row equals the lake's own index within 1e-12, so a surviving old row (7% off) fails |
| Rows after `adjusted_through` absent; `adjusted_through` and `last_date` advance | to the tail's last date | entry `source: lake`, `status: ok`, `adjusted_through = last_date =` the vouched date; no price-only row left |
| Request starts at `adjusted_through - 7 days` | pinned | retired: no tail is fetched |
| Planner skips a symbol only when prices and adjustments both reach `D_G` (40 trials, four states) | pinned on `plan_refresh` | retired with the planner. The live rules are A-PS-07 (`status_for`, 10 sessions) and the sync's take rule (P2.9), checked there |
| New: re-based history | none | a second run whose lake has a 0.5 percent dividend on the 20th row from the end and two more sessions: every row equals the new lake's index within 1e-12 (rows before the dividend are rewritten), the step across the dividend equals the lake's within 1e-5, and the control shows an append-only record would differ by more than 1e-3 |

Also changed with it: the claim in `manifest.yaml`, the index line and the A-PS-03 section of
`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md`, and the A-PS-03 `.frozen`
entry (only that entry, computed with conductor's own digest functions).

## Not changed

- The recorded VTI fixture (`tests/fixtures/provider/VTI.json`), the 1e-5 tolerance and the
  section 4.1 reference formula.
- P2's own tests of the move (archive before replace, migration report), which are not part of
  this check. A-PS-03 does not assert the archive.
- `INTERFACES.md`: its `plan_refresh` and `download.run` pins are removed when the last check that
  uses them (A-PS-07) changes, in this PR.

Result: run alone with the manifest's command, 2 passed on the product as it is, and it still will
after P5.1 (the check imports no module P5.1 removes).
