# Gate change: A-PS-65 gives the whole-suite coverage run 4500 s

Date: 2026-12-22. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q23, answer a, relayed by Marshal 2026-12-22 22:1x
PST): raise A-PS-65 to 4500 s, "but investigate anything in the test suite that is unnecessarily
inefficient that is taking much too long with no benefit." The profiling and any speed-ups go in a
separate PR. Follows `2026-12-22_gate-change_a-ps-65-timeout-3000.md`.

Measurement behind it: on head a640167, 2026-12-22 20:36 to 21:29 PST (12 cores, load average 3.5
at start, 8.6 at end), the pytest leg hit its limit at 3000.16 s; ruff and pyright took 156 s, npm
53 s, and the other seven tests passed. The same suite without coverage took 2375 s that afternoon
at load 12.

## Every gate file changed

| Gate file | Part | Before | After | Why the new form is not weaker |
|---|---|---|---|---|
| `tests/test_a_ps_65_quality_gates_docs.py:148` | pytest leg (`--cov=portfoliosight`) | `timeout=3000` | `timeout=4500` | Only the time allowed changes. Command, empty coverage configuration, thresholds, engine-row, excluded-lines and pragma checks unchanged. |
| `manifest.yaml`, A-PS-65 `timeout` | outer limit for the whole check | `3600` | `5100` | Keeps the 600 s the other legs had inside the old limit. Nothing else in the entry changes. |

No claim text states either limit, so no claim text changes.

## Fingerprint

A-PS-65 is re-frozen in this PR (approved by PS-Div-Q23 a).

## Result

Recorded in the PR after the run.
