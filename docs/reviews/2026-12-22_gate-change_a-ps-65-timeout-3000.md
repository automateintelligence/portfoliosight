# Gate change: A-PS-65 gives the whole-suite coverage run 3000 s

Date: 2026-12-22. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q15, answer a, 2026-12-22 12:07 PST): "3000 s,
and trim README.md to 60 lines in the same PR." Follows
`2026-12-09_gate-change_a-ps-65-timeout-1800.md`, whose measurement (the pytest leg's own command
took 2296 s) showed 1800 s was not enough.

## Every gate file changed

| Gate file | Part | Before | After | Why the new form is not weaker |
|---|---|---|---|---|
| `tests/test_a_ps_65_quality_gates_docs.py:148` | pytest leg (`--cov=portfoliosight`) | `timeout=1800` | `timeout=3000` | Only the time allowed changes. Command, empty coverage configuration, thresholds, engine-row, excluded-lines and pragma checks unchanged. |
| `manifest.yaml`, A-PS-65 `timeout` | outer limit for the whole check | `2400` | `3600` | Needed so the 3000 s leg fits: the other legs keep the 600 s they had inside the old limit (ruff, format, pyright 600 s each at most; about 145 s measured together). Nothing else in the entry changes. |

No claim text states either limit (manifest claim, assertions source, `INTERFACES.md`), so no
claim text changes.

## The README half

`README.md` goes from 64 to 60 lines in its own commit (not a gate file): two comment lines in
Commands and the Deployment bullets are joined into fewer lines; the screenshot stays. The WSL lake and `/mnt/d` backup lines that
A-PS-65 requires are untouched.

## Fingerprint

A-PS-65 and A-PS-25 (PS-Div-Q8 a, `2026-12-09_gate-change_a-ps-25-engine-tests-only.md`) and the
assertions source are re-frozen in this PR, since every change to them is now approved.

## Result

Recorded in the PR after the run.
