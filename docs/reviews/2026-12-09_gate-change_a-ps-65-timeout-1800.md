# Gate change: A-PS-65 gives the whole-suite coverage run 1800 s

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q8, answer a, relayed by the coordinator):
"A-PS-25 runs only engine-covering tests (coverage stays 100%), and A-PS-65's timeout goes to
1800 s. Two locked-check changes on his word, each with its note." This note covers A-PS-65; the
A-PS-25 note is `2026-12-09_gate-change_a-ps-25-engine-tests-only.md`.

Why: A-PS-65 runs the whole Python suite under coverage with a 1200 s limit, and the suite has
grown past that on the devbox.

## Every gate file changed

| Gate file | Assertion, leg | Before | After | Property it protects | Why the new form is not weaker |
|---|---|---|---|---|---|
| `tests/test_a_ps_65_quality_gates_docs.py:148` | A-PS-65, `test_pytest_passes_with_coverage_thresholds` | `timeout=1200` | `timeout=1800` | The whole suite passes with at least 80% total line coverage and 100% on `portfoliosight/engine/` | Only the time allowed changes. The command, the empty coverage configuration, the thresholds, the engine-row checks, the excluded-lines check and the pragma ban are unchanged. |

No claim text states this limit (the manifest claim, the assertions source and `INTERFACES.md`
do not mention it), so no claim text changed.

## Left as they are, on purpose

- Every other leg of A-PS-65: ruff, ruff format and pyright (600 s each), npm lint and
  typecheck (400 s each) and npm test (900 s), the smoke-title, skip-marker, README and ROADMAP
  checks.
- The manifest's outer limit for A-PS-65, `timeout: 2400`. With the pytest leg at 1800 s, the
  other legs have 600 s left inside it; on this branch they took about 145 s together.
- `.frozen`: not regenerated, for the reason given in the A-PS-25 note. After this change
  `conductor gate verify` also reports A-PS-65's test file as changed.

## Evidence

Each run used `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` and held one of the
devbox's shared full-suite slots. Load is the 1-minute load average on a 12-CPU devbox; other
sessions' suites ran in the other slots.

| Run | Result | Time | Load at start, end |
|---|---|---|---|
| Before (clean `6d912b8`), the check as it was | red on two legs: the pytest leg "did not finish within 1200 s"; README.md has 64 lines, more than 60. The other legs passed (2 failed, 8 passed) | 1364 s (pytest leg 1200 s, ruff and pyright 119 s, npm 45 s) | 11.4, 11.9 |
| After (this branch), the check | red on two legs: the pytest leg "did not finish within 1800 s"; README.md has 64 lines, more than 60. ruff/pyright, npm and the other legs passed (2 failed, 8 passed) | 1944 s (pytest leg 1800 s, ruff and pyright 107 s, npm 36 s) | 5.7, 6.6; this branch's baseline A-PS-25 run (whole suite under coverage) ran alongside it for its last 16 minutes |
| The pytest leg's exact command, no time limit (this branch) | 2290 passed, 5 skipped; total line coverage 94.17%; all 18 engine files 100% | 2296 s | 4.3, 9.3 |
| Full suite without coverage (the repo's command) | not run: the devbox's shared full-suite slots were held for other sessions; pending | | |

## Open for the owner

1. **1800 s is not enough on this measurement.** The pytest leg's own command took 2296 s on
   the devbox under moderate load, so A-PS-65 stays red on time with this change. The handoff's
   1380 to 1590 s figures were for the suite without coverage; coverage adds the rest. This PR
   keeps the owner's 1800 s and does not pick another number.
2. **README.md is 64 lines.** A-PS-65 requires at most 60. This is red on `main` too (since
   #218); it is a separate fix, not part of this change.
