# Gate change: A-PS-65 runs the whole suite with one BLAS thread

Date: 2026-12-29. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q28, answer a, relayed by Marshal): A-PS-65 sets the
three single-thread settings itself.

Why: `portfoliosight/research/experiment.py:327` refuses to run unless `OPENBLAS_NUM_THREADS`,
`OMP_NUM_THREADS` and `MKL_NUM_THREADS` are each "1". The check passed only when its caller had set
them, and was red from a plain shell.

## Every gate file changed

| Gate file | Part | Before | After | Why the new form is not weaker |
|---|---|---|---|---|
| `tests/test_a_ps_65_quality_gates_docs.py:145-147` | pytest leg (`--cov=portfoliosight`) | the three settings come from the caller | the check sets each to "1" for its pytest process | Only the environment of that process changes. Command, time limit, empty coverage configuration, thresholds, engine-row, excluded-lines and pragma checks unchanged. |

`manifest.yaml` and the claim text do not change.

## Fingerprint

The fingerprint of A-PS-65's test file is replaced in `.frozen`; its manifest entry's is unchanged.
`conductor gate verify`: intact before, A-PS-65 alone reported after the edit, intact after the
refreeze. `conductor gate lint`: ok.

## Result

`tests/research/test_experiment.py`, run from a shell without the settings, in the environment the
check gives its pytest leg (2026-12-29, devbox):

| Check | Result |
|---|---|
| before | 14 failed, 12 errors, 16 passed |
| after | 42 passed |

The whole of A-PS-65 was not run for this change.
