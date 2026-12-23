"""The guard in conftest.py notices a change to the shared synthetic inputs."""

from __future__ import annotations

from tests.research.fixedrisk import conftest as guard
from tests.research.fixedrisk import fakes


def test_a_changed_shared_record_is_noticed_and_an_unchanged_one_is_not():
    inputs = fakes.synthetic_inputs()
    assert guard._data(inputs) == guard._reference()
    name = sorted(inputs.records)[0]
    frame = inputs.records[name]
    column = frame.select_dtypes("number").columns[0]
    original = frame[column].iloc[0]
    try:
        frame.loc[frame.index[0], column] = original * 2 + 1
        assert guard._data(inputs) != guard._reference()
    finally:
        frame.loc[frame.index[0], column] = original
    assert guard._data(inputs) == guard._reference()
