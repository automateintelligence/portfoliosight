"""The v3 task, its files, the v3 parent manifest and the job driver on v3 tasks."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

from portfoliosight.research.fixedrisk import analysis3, data, driver, driver3, manifest
from portfoliosight.research.fixedrisk import contracts as C

from . import fakes

LOADER = "tests.research.fixedrisk.fakes:load_inputs"
CALLS = 6


@pytest.fixture(scope="module")
def inputs() -> data.ResearchInputs:
    return fakes.synthetic_inputs()


def hooks() -> driver.Hooks:
    return driver.load_hooks(None, dict.fromkeys(C.ENGINES, C.V3_SOLVER))


def spec_for(inputs, month=None, **kw) -> driver.TaskSpec:
    months = data.schedule(inputs, fakes.ALPHA)
    return driver.TaskSpec(
        "research2003", month or months[-3], "replay", protocol=3, calls=CALLS, **kw
    )


@pytest.fixture(scope="module")
def showcase_out(inputs):
    five = data.lookback5_months(inputs, fakes.ALPHA)[0]
    spec = spec_for(inputs, five, showcase=True, lookback5=True)
    return spec, driver3.run_task(inputs, spec, hooks())


def test_v3_task_rows(showcase_out):
    spec, out = showcase_out
    kinds = {}
    for row in out.selections:
        kinds.setdefault(row["kind"], []).append(row)
    per_column = 2 * len(C.V3_SEARCHED) + 4  # pooled+native per searched arm; F, ENLC, knee, app
    assert len(kinds["main"]) == len(C.RISK_FRACTIONS) * per_column
    assert len(kinds["sens_5y"]) == len(C.RISK_FRACTIONS) * per_column
    assert len(kinds["side_lambda"]) == len(C.RISK_FRACTIONS) * 2 * len(C.LAMBDA_SIDE)
    assert {r["lookback"] for r in kinds["sens_5y"]} == {C.SENSITIVITY_LOOKBACK}
    assert len({r["sel_id"] for r in out.selections}) == len(out.selections)
    assert all(r["status"] in C.V3_USABLE for r in out.selections)
    # the independent banks score every locked selection with weights on each of five seeds
    locked = [r for r in out.selections if r["weights"] is not None]
    assert len(out.evaluated) == len(locked) * len(C.TEST_SEEDS)
    assert {"u1", "tdd"} <= set(out.evaluated[0])
    assert out.timings["pool_rows"] == len(out.pool) > 0
    assert out.timings["seconds_per_evaluation"] > 0
    assert {"knee_3y", "search_3y", "search_5y", "evaluation"} <= set(out.timings["phases"])


def test_v3_task_files(showcase_out, tmp_path):
    spec, out = showcase_out
    driver3.write_task(tmp_path, spec, out, "digest-1")
    paths = driver3.task_paths(tmp_path, spec)
    assert driver.task_done(tmp_path, spec, "digest-1")
    sel = pq.read_table(paths["selections"])
    assert sel.schema.names == driver3.SELECTION_SCHEMA.names
    meta = sel.schema.metadata
    timings = json.loads(meta[driver3.TIMINGS_KEY])
    assert timings["pool_bytes"] == paths["pool"].stat().st_size
    pool = pq.read_table(paths["pool"])
    assert pool.num_rows == len(out.pool)
    assert pool.schema.metadata[b"parent_digest"] == b"digest-1"
    assert set(pool.column("lookback").to_pylist()) == {"3y", "5y"}
    assert pq.read_table(paths["columns"]).num_rows == 2 * len(C.RISK_FRACTIONS)
    assert pq.read_table(paths["evaluated"]).num_rows == len(out.evaluated)


def test_selections_join_to_their_own_pool_records(showcase_out, tmp_path):
    spec, out = showcase_out
    driver3.write_task(tmp_path, spec, out, "digest-1")
    pool = pq.read_table(driver3.task_paths(tmp_path, spec)["pool"]).to_pandas()
    by_record = pool.set_index("record")
    joined = [r for r in out.selections if r["pool_row"] >= 0]
    assert {r["lookback"] for r in joined} == {C.LOOKBACK, C.SENSITIVITY_LOOKBACK}
    for row in joined:
        rec = by_record.loc[row["pool_row"]]
        assert rec["lookback"] == row["lookback"]
        assert rec["r_fraction"] == pytest.approx(row["r_fraction"])
        assert list(rec["weights"]) == pytest.approx(row["weights"])


def restamp(path: Path, digest: str) -> None:
    """Rewrite a task file as if an earlier parent (`digest`) had written it."""
    table = pq.read_table(path)
    meta = {**(table.schema.metadata or {}), driver3.DIGEST_KEY: digest.encode()}
    pq.write_table(table.replace_schema_metadata(meta), path)


@pytest.mark.parametrize("companion", ["pool", "columns", "evaluated"])
def test_a_missing_or_stale_companion_leaves_the_task_incomplete(showcase_out, tmp_path, companion):
    spec, out = showcase_out
    tasks = tmp_path / "job" / "tasks"
    driver3.write_task(tasks, spec, out, "digest-1")
    path = driver3.task_paths(tasks, spec)[companion]
    restamp(path, "digest-0")
    assert not driver.task_done(tasks, spec, "digest-1")
    with pytest.raises(ValueError, match=f"{companion} file .*digest-0"):
        analysis3.load_tables(tmp_path / "job", "digest-1")
    path.unlink()
    assert not driver.task_done(tasks, spec, "digest-1")
    with pytest.raises(ValueError, match=f"{companion} file .* is missing"):
        analysis3.load_tables(tmp_path / "job", "digest-1")


def test_analysis_rejects_a_task_of_another_digest_and_loads_a_matching_one(showcase_out, tmp_path):
    spec, out = showcase_out
    driver3.write_task(tmp_path / "job" / "tasks", spec, out, "digest-1")
    tables = analysis3.load_tables(tmp_path / "job", "digest-1")
    assert len(tables["selections"]) == len(out.selections)
    assert len(tables["columns"]) == len(out.columns)
    assert len(tables["evaluated"]) == len(out.evaluated)
    with pytest.raises(ValueError, match="selections file .*digest-1"):
        analysis3.load_tables(tmp_path / "job", "digest-2")


def make_parent_v3(inputs, run_dir: Path, months, **kw) -> dict:
    parent = manifest.build_parent_v3(
        inputs, snapshot_dir=Path("/snap"), cpu_hours=5.0, calls=CALLS, only_months=months, **kw
    )
    manifest.write_parent(run_dir, parent)
    return parent


def test_v3_parent_digest_and_settings(inputs, tmp_path):
    months = data.schedule(inputs, fakes.ALPHA)[-2:]
    parent = make_parent_v3(inputs, tmp_path, months)
    assert parent["kind"] == manifest.V3_KIND and parent["smoke"] is True
    assert parent["digest"] == manifest.body_digest(parent)
    assert parent["protocol"]["path"] == C.V3_PROTOCOL_PATH
    assert parent["protocol"]["revision"] == C.V3_PROTOCOL_REVISION
    assert parent["menus"]["research2003"]["schedule"] == months
    assert (
        parent["settings"]["calls"] == CALLS and parent["settings"]["arm_tau"]["min_tdd"] == 0.001
    )
    assert list(parent["jobs"]) == ["research2003_replay"]
    assert manifest.v3_mismatches(parent) == []
    other = manifest.build_parent_v3(
        inputs, snapshot_dir=Path("/snap"), cpu_hours=5.0, calls=768, only_months=months
    )
    assert other["digest"] != parent["digest"]  # the solver budget is in the digest
    # a parent whose settings differ from the code is refused
    tampered = json.loads(json.dumps(parent))
    tampered["settings"]["lambda"] = 0.2
    assert any("lambda" in p for p in manifest.v3_mismatches(tampered))
    tampered = json.loads(json.dumps(parent))
    tampered["protocol"]["revision"] = 1
    assert any("revision" in p for p in manifest.v3_mismatches(tampered))
    tasks = driver.job_tasks(parent, "research2003", "replay")
    assert [t.month for t in tasks] == months
    assert all(t.protocol == 3 and t.calls == CALLS and not t.stability for t in tasks)


def test_v3_job_runs_and_resumes_and_refuses_mismatched_settings(inputs, tmp_path, monkeypatch):
    months = data.schedule(inputs, fakes.ALPHA)[-1:]
    parent = make_parent_v3(inputs, tmp_path, months)
    kw: dict[str, Any] = dict(workers=0, snapshot_dir="/snap", inputs_loader=LOADER, poll=0.0)
    # A task is deterministic (seeded banks, no clock in its output), so the rerun of the same task
    # is handed the output of the first run: the job still calls the task a second time, which is
    # counted, and writes its files again; the search is not paid for twice.
    real_run_task = driver3.run_task
    outputs: dict[tuple[str, str, str], Any] = {}
    runs: list[tuple[str, str, str]] = []

    def run_task_once(task_inputs, spec, task_hooks):
        key = (spec.menu, spec.month, spec.engine)
        if key not in outputs:
            outputs[key] = real_run_task(task_inputs, spec, task_hooks)
        runs.append(key)
        return outputs[key]

    monkeypatch.setattr(driver3, "run_task", run_task_once)
    result = driver.run_job(tmp_path, "research2003", "replay", **kw)
    assert result.status == "complete" and result.tasks_done == 1
    job = tmp_path / "research2003_replay"
    spec = driver.job_tasks(parent, "research2003", "replay")[0]
    assert driver3.task_paths(job / "tasks", spec)["pool"].is_file()
    again = driver.run_job(tmp_path, "research2003", "replay", **kw)
    assert again.status == "complete" and "0 to run" in (job / "progress.log").read_text()
    # a companion left by an earlier parent makes the task incomplete: it reruns
    columns = driver3.task_paths(job / "tasks", spec)["columns"]
    restamp(columns, "an-earlier-digest")
    rerun = driver.run_job(tmp_path, "research2003", "replay", **kw)
    assert rerun.status == "complete"
    assert runs == [("research2003", months[0], "replay")] * 2  # the task ran, then ran again
    starts = [ln for ln in (job / "progress.log").read_text().splitlines() if " start: " in ln]
    assert "0 already done, 1 to run" in starts[-1]
    assert pq.read_schema(columns).metadata[driver3.DIGEST_KEY] == parent["digest"].encode()
    # the same run directory under a parent whose settings the code does not have
    body = {k: v for k, v in parent.items() if k not in ("digest", "created_utc")}
    body["settings"] = {**body["settings"], "tail_paths": 50}
    body["digest"] = manifest.body_digest(body)
    (tmp_path / "parent.json").write_text(json.dumps(body))
    with pytest.raises(RuntimeError, match="tail_paths"):
        driver.run_job(tmp_path, "research2003", "replay", **kw)


def test_searches_per_task_counts_side_checks_and_5y(inputs):
    spec = spec_for(inputs)
    assert driver3.searches_per_task(spec) == 6 * 3
    assert driver3.searches_per_task(replace(spec, showcase=True, lookback5=True)) == 6 * 3 * 2 + 12
    assert driver3.searches_per_task(replace(spec, engine="garch", showcase=True)) == 6 * 3
