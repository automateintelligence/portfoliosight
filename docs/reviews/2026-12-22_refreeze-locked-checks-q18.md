# Re-freeze of the remaining drifted locked checks (PS-Div-Q18 a)

Date: 2026-12-22. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q18, answer a, 2026-12-22 12:08 PST): approve the
four past edits listed in `docs/reviews/2026-12-09_refreeze-locked-checks.md`, so their
fingerprints can be refreshed:

1. The "menu" to "portfolio" wording sweep, `b00cc86` and `60c66f3` (2026-11-11).
2. #194 (2026-11-11): the third preset, 12 to 18 tensors.
3. #198 (2026-11-14): A-PS-30 checks `last_close_date`.
4. #188 (2026-11-07): A-PS-48 wording "Your starting mix".

## Rule applied

The 2026-12-09 rule: a check is frozen only if every change to its test file or manifest entry
since it was last frozen has an approval that can be pointed to. With these four approved, every
change in the 2026-12-09 table has one. The only change to these files since then is #223
(`a120229`, 2026-12-21), approved as PS-Div-Q7 a, with gate-change notes for A-PS-36 and A-PS-51
and the matching assertions-source edit.

| Check | Approvals for every change since its last freeze |
|---|---|
| A-PS-30 | Q18 items 2 and 3; `docs/reviews/2026-10-16_gate-change_engine-garch.md` |
| A-PS-31 | Q18 item 2 |
| A-PS-35 | Q18 item 1 |
| A-PS-36 | PS-Div-Q7 a (#223) |
| A-PS-47 | Q18 item 1; PR #201 (owner direction 2026-11-11) |
| A-PS-48 | Q18 items 1 and 4; PR #201 |
| A-PS-51 | PS-Div-Q7 a (#223) |
| A-PS-53 | Q18 item 1 |
| A-PS-56 | Q18 item 2; `docs/reviews/2026-10-16_gate-change_engine-garch.md` |
| A-PS-57 | Q18 item 2 |
| A-PS-62 | Q18 item 1 |
| Assertions source | Q18 items 1 and 2; the 2026-10-16 garch note; PS-Div-Q7 a (#223) |

Not included: pending check changes on open PRs (#221 A-PS-59, #224 A-PS-30 and A-PS-31, #228,
#225). Each re-freezes its own entries when it merges.

## Commands run

From `.worktrees/refreeze-q18` (main at `c3f66b5` or later), with
`CONDUCTOR_GATE_SLUG=2026-10-13-portfoliosight-demo-design` and conductor 0.10.0:

1. `conductor gate verify` (before): the eleven checks above and the assertions source drifted.
2. `git log 7c52be62..HEAD` over their test files, the manifest and the assertions source: only `a120229` (#223).
3. A script outside the repo (conductor's `freeze.gate_state` and `_assertions_source`, round-trip
   checked so the rest of `.frozen` is byte-identical) rewrote the eleven entries and the source.
   `conductor gate freeze` was not used.
4. `conductor gate verify` (after): `done-gate baseline intact`. `conductor gate lint`: ok.

No test suite was run: this change touches only `.frozen` and this note.
