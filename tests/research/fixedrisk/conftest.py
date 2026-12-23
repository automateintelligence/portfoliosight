"""The shared synthetic inputs (fakes.synthetic_inputs() with no arguments) must leave every test
as they found it: one object serves the whole process, so a test that changed it would change what
the next test sees. After each test that has the object, its data is compared with a private build
of the same seeded inputs, and each ledger built before the test with its state before it; any
change fails the test."""

from __future__ import annotations

import functools
import hashlib
import pickle
from collections.abc import Callable
from typing import cast

import pandas as pd
import pytest
from pandas.util import hash_pandas_object

from tests.research.fixedrisk import fakes

# Values, not pickles: a pickle also carries pandas' internal caches, which differ between two
# equal objects once one of them has been used.
_hash = cast(Callable[..., pd.Series], hash_pandas_object)


def _digest(value: pd.DataFrame | pd.Series) -> str:
    return hashlib.sha256(_hash(value, index=True).to_numpy().tobytes()).hexdigest()


def _data(inputs) -> dict[str, str]:
    out = {f"records/{name}": _digest(frame) for name, frame in sorted(inputs.records.items())}
    out["sessions"] = _digest(pd.Series(inputs.sessions))
    out["cpi"] = _digest(inputs.cpi)
    out["dgs10"] = _digest(inputs.dgs10)
    out["market_caps"] = _digest(inputs.market_caps)
    out["menus"] = hashlib.sha256(pickle.dumps(inputs.menus)).hexdigest()
    return out


@functools.cache
def _reference() -> dict[str, str]:
    """The data of a private build: what the shared object holds when nobody has changed it."""
    return _data(fakes._build_inputs())


def _ledgers(inputs) -> dict[tuple[str, str], str]:
    return {
        key: hashlib.sha256(pickle.dumps((ledger.menus, ledger.rows))).hexdigest()
        for key, ledger in inputs.ledgers.items()
    }


@pytest.fixture(autouse=True)
def _shared_inputs_unchanged():
    shared = fakes._default_inputs.cache_info().currsize > 0
    ledgers_before = _ledgers(fakes._default_inputs()) if shared else {}
    yield
    if fakes._default_inputs.cache_info().currsize == 0:
        return
    inputs = fakes._default_inputs()
    data = _data(inputs)
    changed = sorted(k for k, v in _reference().items() if data.get(k) != v)
    ledgers_after = _ledgers(inputs)
    changed += sorted(f"ledger {k}" for k, v in ledgers_before.items() if ledgers_after.get(k) != v)
    assert not changed, f"a test changed the shared synthetic inputs: {changed}"
