# Gate change: A-PS-25 measures engine coverage from the engine's own tests

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q8, answer a, relayed by the coordinator):
"A-PS-25 runs only engine-covering tests (coverage stays 100%), and A-PS-65's timeout goes to
1800 s. Two locked-check changes on his word, each with its note." This note covers A-PS-25; the
A-PS-65 note is `2026-12-09_gate-change_a-ps-65-timeout-1800.md`.

Why: A-PS-25 ran the whole Python suite (`pytest tests`) under coverage with a 1000 s limit.
The suite now takes longer than that on the devbox, so the check was red on time alone, with no
engine line uncovered.

## Every gate file changed

| Gate file | Assertion, leg | Before | After | Property it protects | Why the new form is not weaker |
|---|---|---|---|---|---|
| `tests/test_a_ps_25_engine_pure_covered.py` | A-PS-25, coverage leg | `pytest tests --cov=portfoliosight/engine` (the whole suite) | `pytest tests/engine --cov=portfoliosight/engine`: the tests named in `ENGINE_TESTS = ("tests/engine",)`; each path must exist under `tests/` or the check fails | Every engine line is run by a test | A subset of the suite can only run fewer engine lines than the whole suite, never more, so the unchanged bar (every engine module in the report, 100%, no missing line, no excluded line, empty coverage configuration, no `pragma: no cover`) is at least as hard to meet. A gap the subset leaves turns the check red. |
| same | A-PS-25, docstring | "the test suite under `tests/`" | "the engine tests under `tests/engine/`", plus a dated paragraph naming this decision | Pinned interface | Text. |
| `manifest.yaml` | A-PS-25 claim | `pytest --cov=portfoliosight/engine reports 100% ...` | `pytest tests/engine --cov=portfoliosight/engine (the engine's own tests) reports 100% ...` | Claim matches the test | Text only. |
| `INTERFACES.md` | Encoding decisions | (none) | A-PS-25 entry naming the selection | Pinned interface | Text only. |

`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` (the assertions source) carries
the same claim, and its Setup line already read "the engine test suite".

## Left as they are, on purpose

- The 100% line-coverage assertion, the "every engine module is in the report" check, the
  "at least six named modules with code" check, the excluded-lines check and the pragma ban:
  unchanged. No omit pattern, pragma or threshold was added or lowered.
- The purity leg (the AST scan for I/O imports and `open(`) and its control test: unchanged.
- The 1000 s limit on the coverage run and the manifest's 1200 s outer limit: unchanged.
- Coverage was and is line coverage; branch coverage was not measured before and is not now.
- Whether the whole suite passes is no longer part of A-PS-25. A-PS-65 still runs the whole
  suite under coverage and requires it to pass with 100% on `portfoliosight/engine/`.
- `.frozen`: not regenerated. On `main` the baseline already reports 24 unrelated changed
  entries (`CONDUCTOR_GATE_SLUG=2026-10-13-portfoliosight-demo-design conductor gate verify`);
  freezing here would also bless those. After this change it also reports A-PS-25's entry,
  its test file and the assertions source as changed. Re-freezing is the run leader's step.

## Evidence

Each run used `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1` and held one of the
devbox's shared full-suite slots. Load is the 1-minute load average on a 12-CPU devbox; other
sessions' suites may run in the second slot, so times are what this machine gave, not a bound.

| Run | Selection | Result | Time | Load at start, end |
|---|---|---|---|---|
| Before (clean `6d912b8`) | `tests`, whole suite | red: "the test suite did not finish within 1000 s"; purity legs passed (1 failed, 2 passed) | 1000 s (limit) | 7.7, 5.1; this branch's A-PS-65 run (whole suite under coverage) ran alongside it |
| After (this branch) | `tests/engine` | green, 3 passed | 421 s | 5.5, 4.1 |
| Exploration, `pytest tests/engine --cov=portfoliosight/engine` with an empty coverage config | `tests/engine` | 552 passed; 18 engine files, 1842 statements, 0 missing, 0 excluded, 100% | 478 s | busy (about 9 to 14) |
