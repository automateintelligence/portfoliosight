# Gate change: A-PS-31, setup only: the published generation comes from a lake record

Date: 2026-12-21. For the owner and the coordinator.

Instruction (the owner, decision PS-Div-Q14 of 2026-12-21, answer a): A-PS-31 may change its
setup only. It builds its test data from a made-up price-data record that passes the gate, and
calls the nightly without providers. The claim stays word for word, in its own commit.

## Why

A-PS-31 reads `/v1/presets` and `/v1/health` from a generation that the product's own nightly
publishes in the test. Its setup called `nightly.run(*, store, now, providers, build_fn)` with
fake Tiingo and TSP providers. Plan PR P4 (#224, A-PS-30's gate change of 2026-12-09) removes
the price fetch from the nightly: `run(*, store, now, build_fn=None)`, publishing only behind
the lake gate. On #224 before this change A-PS-31 failed with
`TypeError: run() got an unexpected keyword argument 'providers'` (both tests).

## The change

| Gate file | Part | Before | After |
|---|---|---|---|
| `tests/test_a_ps_31_presets_health_bodies.py` | pinned interface (docstring) | `run(*, store, now, providers, build_fn=None)` over 28 records | `run(*, store, now, build_fn=None)` over the same 28 records plus a made-up `meta/lake.json` that passes the gate |
| same | setup | `_FakeProvider`, `_providers`, Tiingo key and provider budget in the environment, `meta/provider_limits.json` | `_lake_record` (the A-PS-30 helper: every non-TSP catalog entry as `source: lake`, vouched through its last date, `started_at` 2026-10-08 01:05 UTC, after D_G's 20:00 UTC close); provider settings removed from the environment |
| same | `_run_nightly` | passed `providers=` | no provider argument |

Unchanged: the docstring claim, every assertion of `test_presets_body` and `test_health_body`,
the check that the nightly published G and wrote exactly the 18 expected tensor keys,
`manifest.yaml`, `INTERFACES.md` and the spec's A-PS-31 entry (its setup already reads "a
published generation whose 18 tensors exist (A-PS-30's result)").

## Why the new form is not weaker

The claim is about the presets and health bodies, and every assertion on them is kept. The
setup still makes the product's own nightly publish G; it now does it the way the product
works after P4. A nightly that refuses to publish fails the existing
`current.json == G` assertion.

## Fingerprint

`.frozen` is not changed here. A-PS-31's entry already differs from its file on main, from an
earlier edit that waits on the owner's refreeze decision (PS-Div-Q18). Refreezing it here would
approve that earlier edit as well, so A-PS-31 is refrozen with the others under PS-Div-Q18.

## Result

On #224: A-PS-31 2 passed (before: 2 failed with the TypeError above).
