# Test suite speed review, 2026-12-23

Why: decision board PS-Div-Q23 a asked to find anything in the suite that is slow for no benefit.
Result in one line: the suite is slow mostly for good reasons (real builds, real searches, a real
docker image build). I found and fixed about 240 s of repeated work out of 2408 s; the biggest single
item, the docker image build (286 s), is slow with a benefit and has no cheap fix.

## How it was measured

- Full suite, once, on the unchanged main (6c64384), through the shared slot queue:
  `suite-slot env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 pytest -q -p no:cacheprovider --durations=0 --durations-min=0.3`
- 2542 passed, 1 skipped (the live-network marker). pytest reported 2408.14 s (wall 2426 s).
- The devbox has 12 cores and was shared. Load average (1, 5, 15 min) at start 14.19 / 11.23 / 7.31, at end 7.17 / 7.88 / 8.70. The 1-minute load sampled once a minute during the run: min 6.35, median 9.70, max 18.13. So every time below is inflated by other people's work, by an unknown but roughly constant factor, and a run on an idle box is faster (the 2026-11-17 handoff recorded about 1380 s on an idle box).
- pytest's per-test time was split into setup (fixtures) and call. Over the whole run: call 1714 s, setup 530 s, teardown 3 s, for the 608 phases above 0.3 s (sum 2247 s); the other 7020 phases are under 0.3 s each and add up to roughly 160 s.
- Where time went: tests/research/fixedrisk 720 s, tests/engine 416 s, tests/deploy 314 s, tests/research 280 s, tests/jobs 261 s, tests/test_backtest_ranges.py 109 s, tests/api 88 s, everything else under 20 s each.
- Collection (importing every test file) is about 10 s on a quiet box; not a factor.
- No test sleeps for real (the only `time.sleep` calls are 0.01 to 0.1 s waits in the API tests, and the fake search's configurable sleep, set to 0.05 s in one test). No test touches the network except the docker image build. The sync-lake and TSP retry tests already inject a no-op sleep.

## The 30 slowest tests (setup + call, before)

Verdict key: LEAVE = slow with a benefit. FIXED = slow with no benefit, changed in this PR (after time from a targeted run on the same loaded box).

| # | s | Test | What it proves | Verdict |
|--:|--:|------|----------------|---------|
| 1 | 231 | deploy/test_image.py::test_image_runs_as_uid_10001_and_owns_only_its_cache | The production Dockerfile builds (the 227 s is the build in the module fixture, shared by 4 tests) and the app runs as uid 10001 owning only /app/cache | LEAVE (see "The docker image build") |
| 2 | 115 | fixedrisk/test_driver3.py::test_v3_job_runs_and_resumes_and_refuses_mismatched_settings | The v3 job runs a task, skips it when done, reruns it when a companion file is stale, and refuses a parent whose settings differ | FIXED: 115 to 58 s |
| 3 | 64 | engine/test_builder_resources.py::test_full_thirty_fund_dual_engine_build_memory | A full 30-fund, two-engine build in a fresh process stays under the memory budget and has the specified shapes | LEAVE |
| 4 | 61 | fixedrisk/test_driver3.py::test_v3_task_rows (fixture) | One real v3 showcase task at 6 solver calls, shared by 6 tests; the test counts its selection rows by kind | LEAVE (shared once already) |
| 5 | 50 | research/test_report.py::test_an_incomplete_run_is_refused_unless_allowed_and_then_invalid (fixture) | A run without its sensitivities is refused, or reported invalid with `--allow-incomplete`; the fixture is Stage 1 plus three sensitivity runs, shared by 11 tests | LEAVE |
| 6 | 45 | jobs/test_nightly.py::test_entry_point_publishes_real_tensors_offline | `nightly.main()` offline publishes all 18 preset tensors, both engines, valid, with entered mixes, shared models and the cache cap | LEAVE |
| 7 | 44 | fixedrisk/test_sizing3.py::test_sizing_task_runs_a_task_and_the_solver_check | The sizing worker runs a real v3 task and the solver check (already at 4 and 8 calls) and writes its files | LEAVE |
| 8 | 43 | jobs/test_nightly.py::test_every_preset_tensor_ends_on_the_generation_day_with_each_served_funds_close | Every preset tensor ends on the generation day and every served fund has a close | LEAVE (fix reverted, see below) |
| 9 | 43 | engine/test_builder.py::test_schema_accepts_the_build_and_is_not_permissive | The tensor schema accepts the build and rejects 66 named defects, and allows 12 named nulls | FIXED: 43 to 6 s |
| 10 | 37 | jobs/test_nightly.py::test_a_preset_fund_the_catalog_does_not_serve_is_set_aside_and_the_run_still_publishes | An unserved fund is set aside, the run still publishes, and the next generation includes it once served | LEAVE (fix reverted, see below) |
| 11 | 33 | research/test_experiment.py::test_any_worker_count_writes_byte_identical_artifacts | The experiment at 0, 1, 2 and 4 workers writes byte-identical results | LEAVE |
| 12 | 33 | research/test_experiment.py::test_sensitivities_write_separate_artifacts_on_the_primary_seed | The three sensitivity runs write their own artifacts on the primary seed (9 s fixture is Stage 1 on two origins) | LEAVE |
| 13 | 30 | engine/test_builder_resources.py::test_fresh_fit_full_build_is_identical_across_workers[1] | A full build with its own volatility fit is identical at 1 worker to the reference (the 16 s fixture is that reference build) | LEAVE |
| 14 | 29 | engine/test_build_cli.py::test_pinned_invocation_reproduces_the_ui_fixture | `scripts/build_tensor.py` rebuilds exactly the web page's fixture tensor | LEAVE |
| 15 | 28 | engine/test_memory.py::test_a_thirty_fund_build_stays_inside_its_memory_budget | Same 400 MB budget as #3 on a 6 x 5 grid in a fresh process | LEAVE (overlaps #3; a test may not be deleted here, so listed for the owner) |
| 16 | 21 | fixedrisk/test_driver.py::test_a_slow_selection_is_a_breach_and_its_task_is_not_done | A selection over the seconds ceiling stops the job and leaves no partial task | LEAVE (see "The driver job tests") |
| 17 | 20 | fixedrisk/test_driver.py::test_a_failing_task_is_logged_and_the_rest_finish | One failing task is logged, the rest finish, a rerun does only the failed one | LEAVE |
| 18 | 19 | deploy/test_image.py::test_image_files_do_not_carry_the_modes_of_the_build_host | Files in the image are readable and not group/world writable (7 `docker run` calls) | LEAVE |
| 19 | 19 | research/test_experiment.py::test_cli_runs_and_estimates_the_experiment | The experiment CLI runs, runs a sensitivity and estimates | LEAVE |
| 20 | 18 | fixedrisk/test_driver.py::test_an_owner_override_resumes_a_budget_breach_with_plumbing_only_changes | A budget stop resumes only with an owner override limited to allowed paths | LEAVE |
| 21 | 18 | fixedrisk/test_driver.py::test_a_fit_failed_task_is_complete_with_its_rows_logged | A GARCH fit failure is a complete task with labelled rows | LEAVE |
| 22 | 18 | fixedrisk/test_driver.py::test_job_runs_every_task_then_resumes_without_rerunning | A job runs every task, writes its manifest, and a second run does nothing | LEAVE |
| 23 | 18 | fixedrisk/test_driver.py::test_usage_reaches_disk_during_the_job | CPU usage is checkpointed to disk while tasks run | LEAVE |
| 24 | 18 | fixedrisk/test_driver.py::test_garch_cap_hits_are_logged_and_in_the_task_file | Volatility-cap hits are logged and stored in the task file | LEAVE |
| 25 | 18 | fixedrisk/test_driver.py::test_resume_refuses_code_that_differs_from_the_parent | A resume is refused when git head, settings or hooks differ from the parent manifest | LEAVE |
| 26 | 17 | fixedrisk/test_driver.py::test_a_garch_fallback_is_logged_and_in_the_task_file | A GARCH fallback holding is logged and stored | LEAVE |
| 27 | 17 | deploy/test_image.py::test_image_imports_the_service_from_app_and_needs_a_secret_to_start | The image imports the service from /app and refuses to start without the gate secret | LEAVE |
| 28 | 17 | fixedrisk/test_driver.py::test_cli_parent_run_and_status | The driver CLI writes a parent, runs a job and reports status | LEAVE |
| 29 | 17 | fixedrisk/test_driver.py::test_a_new_parent_digest_invalidates_finished_tasks | Finished tasks of an older parent are not accepted | LEAVE |
| 30 | 16 | fixedrisk/test_driver.py::test_worker_processes_run_tasks_and_write_the_same_files | Two spawned worker processes write the same files as in-process | LEAVE |

Tests 16 to 17, 20 to 26 and 28 to 30 (twelve in test_driver.py) went from about 17 to 21 s down to 13 to 15 s each through the fix to `fakes.py` below (file total 234 s to 186 s).

Also in the top 45 and also LEAVE: jobs/test_build_presets.py (16 s, runs the preset builder script as a subprocess and checks it never writes to the store), test_backtest_ranges.py harness run with network routes blocked (15 s), test_search3 fixtures (15 s, 12 s: the search with and without side checks, compared), deploy/test_make_local_store.py (13 s: five script launches, each costing a full Python import), test_experiment fixtures and stage-2 test (13 s, 11 s), fixedrisk/test_report.py (9 to 12 s).

## What was fixed (each its own commit)

1. tests/api/test_range.py: 28 tests each rebuilt the same three-fund tensor in setup (about 2 s each, 62 s for the file). The first test now builds it and records the files the build wrote (store and scratch cache); the others are given those files in their own store and cache. Checked: two real builds of this menu differ only in `built_at` and `build_seconds`, and the store and cache hold the same files. File: about 62 s down to about 15 s.
2. tests/research/fixedrisk/fakes.py: `synthetic_inputs()` with no arguments returns one shared object. The driver tests' jobs load their inputs through the fakes' loader, which built the inputs again, with their ledgers (about 2 s each), for every job. The inputs are never changed by a test, and the ledgers are built on first use and kept on the object. test_driver.py 234 to 186 s, test_data.py 16 to 10 s.
3. Reverted after review (Codex P2, 2026-12-23): tests/jobs/test_nightly.py: two of the three real-build nightly tests set `PS_ENGINES=replay`; that stopped them checking the other engine's tensors at all, which is less proof, so both engines are built again (about 51 s back). They assert which funds a tensor holds and the day it ends on, which do not depend on the engines. The entry-point test still builds both engines for all three presets. 43 to 15 s and 37 to 14 s.
4. tests/research/fixedrisk/test_driver3.py: the job test ran the same real search twice (the second after a stale companion file). `run_task` is wrapped so the first call computes and the rerun is handed that output; the test now also asserts the job called the task twice. 115 to 58 s.
5. tests/engine/test_builder.py: the schema test validated 66 broken and 12 changed copies of the 1.2 MB full tensor. They are now copies of a 6 x 5 build (100 KB) that must itself validate; the full tensor is still validated once. Checked outside the test: all 66 defects give exactly the same validation errors (path and keyword) on both documents, and the 12 allowed changes validate on both. 43 to 6 s.

## Left alone, and why

- The docker image build (tests/deploy/test_image.py, 286 s in all, 12 percent of the suite). The 227 s is `pip install` of the locked dependencies inside the image build, and it is repeated on every full run for two reasons: the Dockerfile copies the source before it installs the dependencies, so any source change rebuilds that layer, and the test removes its image at the end. I measured a cold build at 214 s (quiet) and 434 s (busy), and tried the obvious fix, moving the dependency install ahead of the source copy in a copy of the Dockerfile: after the test's own `docker rmi` and a one-line source change the rebuild still took 245 s, so the reorder alone does not help. A real fix means changing the production Dockerfile and how the test cleans up, or running this test only before a deploy. Both are the owner's call (not a test fix, and skipping a test is not allowed here).
- The driver job tests (12 tests, 13 to 15 s each after fix 2, about 190 s). Each runs a 58-month job although each claim is about job behaviour (breach, failure, resume, override). A shorter schedule would cut this by half or more, but a v2 parent has no way to restrict its months (v3 has `only_months`), so it would need either a later start for the fake menu, which changes which months carry the showcase and 5-year flags the tests rely on, or a hand-edited manifest. I did not do this; it is the best remaining candidate if more speed is wanted.
- test_memory.py (28 s) and the memory test in test_builder_resources.py (64 s) both check the same 400 MB budget on a 30-fund two-engine build in a fresh process, one on a 6 x 5 grid and one on the full grid. The second implies the first. Merging them means deleting a test, which I was told not to do.
- test_report.py and test_experiment.py each run an identical Stage 1 experiment (and the same three sensitivities) under different run ids, about 20 s in all. Sharing them across files needs the run id to match in both; not worth the coupling.
- Product code, not tests: `manifest.library_versions` (called by `host_info` on every job manifest write) looks up every library version again each time, about 30 ms per task, 2 s per 58-task job in the driver tests. A cache there would be a product change, so left.
- The real-compute tests in fixedrisk, engine, jobs, research: they run the real build, search or experiment at the smallest budgets and grids that still give the property (already 6 to 24 solver calls, 12 x 8 grids, 3 levels). Nothing else I read repeats a computation another test already paid for.

## Coverage

The eight test files that changed (and the files that use the changed fakes) were run on main and on this branch with an empty coverage configuration (as A-PS-25 does) over the whole `portfoliosight` package, and the executed-line sets compared file by file: 7982 executed lines in 98 files before, 7982 after, and no line executed before is missed after. Package coverage for those files alone is 45.72 percent both ways. Since the rest of the suite is untouched, the suite-wide union cannot drop, so the engine stays as covered as it was (A-PS-25 will measure it at the merge gate).

## Before and after, whole suite

Same command, same box, both through the slot queue, both 2542 passed and 1 skipped:

| | pytest time | wall | load average at start / end (1 min) | 1-min load sampled each minute (min / median / mean / max) |
|--|--:|--:|--|--|
| before, main 6c64384 | 2408 s | 2426 s | 14.19 / 7.17 | 6.35 / 9.70 / 10.16 / 18.13 |
| after, this branch 94fa5c7 | 1741 s | 1746 s | 2.40 / 5.84 | 2.40 / 3.95 / 4.13 / 6.89 |

(The branch head differs from 94fa5c7 only in this document.)

The raw difference (667 s, 28 percent) is mostly a quieter box, not the fixes. To separate the two: the 438 test phases above 0.3 s that no fix touches took 1431 s before and 1175 s after, so the box was about 18 percent faster in the second run. Scaling the first run by that gives 1977 s, against 1741 s measured: the fixes saved about 236 s, 12 percent of the suite. That matches the sum of the per-test savings measured one fix at a time under the first run's heavy load (test_range 48 s, test_driver 47 s, test_driver3 57 s, test_nightly 51 s, test_builder 36 s, test_data 6 s).

Per file, before and after the full runs (seconds, phases above 0.3 s): test_range.py 62.7 to 2.2, test_driver.py 233.8 to 165.9, test_driver3.py 176.3 to 103.7, test_data.py 15.9 to 10.8, test_nightly.py 133.6 to 66.8, test_builder.py 124.1 to 69.4. The after numbers include the faster box.

What is left of the 1741 s (setup plus call, phases above 0.3 s): tests/research/fixedrisk 535 s, tests/engine 307 s, tests/research 248 s, tests/deploy 211 s (the docker image tests 198 s of it), tests/jobs 166 s, test_backtest_ranges.py 100 s, tests/api 23 s, everything else under 20 s each. None of it repeats work another test already paid for, except the items listed above.

## After review (2026-12-23)

Codex raised three P2s on what the tests prove. The nightly engine change narrowed two tests and was reverted (fix 3 above), so the saving is about 185 s, not 236 s. Kept, with the reason: test_driver3's rerun still makes the job decide to run the task again after its digest changed and resume (the test's claim); only the identical, seeded search is not paid for twice, and an assertion checks the task was called twice. test_builder's schema defects are applied to a small, complete, valid build: a schema rule at one place does not depend on array sizes elsewhere, all 66 defects and 12 allowed changes gave identical errors on both documents, and the full tensor is still validated in the test. The owner can ask for either to be reverted.
