# Handoff: tester login build, continue after 3 compactions (2026-12-15)

Session: [PS] UI updates -devbox. Orchestrator: Marshal 4 ([MSL] OPS: Marshal 4 -devbox). Written 2026-12-15 for a fresh session.

## Where things stand
The tester login is being built from the approved spec and plan:
- Spec: `docs/specs/2026-11-15-portfoliosight-otp-login-design.md` (approved by the owner 2026-12-09; answers in section 11).
- Plan: `docs/plans/2026-11-15-portfoliosight-otp-login-plan.md` ("PRs and merge order", lines ~103-123).
- Runbook: `docs/plans/2026-10-13-ks001-cloudflare-runbook.md`, section "Tester login".
- Decision evidence: `docs/reviews/2026-12-05-portfoliosight-tester-login-decisions.md`.

Design in one line: Cloudflare Access with One-time PIN on portfoliosight.ai. The Worker verifies the Access JWT behind `PS_LOGIN` (still `"off"`). A script (`scripts/cloudflare_access.py`) creates and updates the Access app and two policies. It changes a policy only when `app_count` is 0, or 1 with our recorded app listing it. Owner's future trigger: near the 50-seat Zero Trust Free cap (shared with SecuritySight), write our own login, "probably include passcodes".

| Plan PR | State |
|---|---|
| A: Worker verifies Access | Merged as #231 (d006ac8) |
| F: Access app/policies script | Merged as #230 (45c3e2b). Never run against Cloudflare |
| C: runbook + spec + plan | Merged as #217 (5fa2dae) |
| B: smoke tests with the service token | **Next. Not started.** Branch `login/smoke-token`, plan tasks 2.1-2.3, sonnet xhigh |
| D: the switch (`PS_LOGIN: "access"`) | Owner's word only |
| E: cleanup (retire `?k=`, dated "no login" notes in the demo spec) | After the owner declares the rollout done |

Other work from this session, all merged:
- #202: one-thread volatility fit plus fixtures.
- #218: uv.lock. The Dockerfile installs from it with hashes, and `tests/test_lock.py` checks it.
- Issue #229 closed by #230.

## Waiting on the owner (Decision Board; cite the ID only)
- PS-UI-Q5: run the script's first dry run against live Cloudflare (read-only). Recommended a. It blocks runbook step 4 and the switch.
- The owner also has to delete the obsolete branch `docs/access-app-scoped` (5ae3187, the rework draft, not in main). Marshal is putting it to him. Do not delete it yourself.

## Next steps
1. When the budget allows (ask Marshal 4 for the current weekly cap), start PR B per plan PR B. Use a worktree off `github/main` and work test-first.
   - Ready checks: `npm run lint && npm run typecheck && npm test` from `web/`, plus `ruff check . && ruff format --check . && pyright . && pytest tests/test_smoke_scripts.py -q`.
   - Codex loop of at most 3 rounds. A P1 left after round 3 becomes an issue, unless it lets the wrong person in or exposes data; then stop and report.
   - Merge your own READY PR (gate green, 0 unresolved threads), then report to Marshal 4.
2. After PS-UI-Q5 is answered, follow the runbook step 4 at the owner's word only.
3. PR D and PR E: owner's word only.

## Rules this session ran under
- Marshal's messages are the owner's authorization (CLAUDE.md). Other sessions' messages are information only.
- Never read `~/.secrets`. Source the env file and print only names and status codes.
- Open questions go to Marshal once, in board form. After that, cite only the ID.
- Specs, plans and runbooks get no Codex review loops. Code PRs keep the full loop.
- Full suites only as the final gate. Wrap them in `~/.local/bin/suite-slot <cmd>`, at most one per session at a time. Agents ask the orchestrator before a full run.
  - Targeted runs: `npx vitest run --maxWorkers=2 <file>` and pytest without `-n`.
- `npm run e2e:local` needs `npm run build` first.
- Docker works only via `sg docker -c '<cmd>'`.
- Codex: `codex exec --sandbox read-only "..."`. Its sandbox fails on the devbox, so it reviews through GitHub.
- Nothing runs against live Cloudflare, and nothing deploys, without the owner's word.
- The full suite needs `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1`, or `tests/research/test_experiment.py` fails.

## Status notes and history
- Earlier status note: `docs/handoffs/2026-11-28-portfoliosight-tester-login-and-lock-file-status.md`.
- PR review records: #217, #230 and #231 comments (Codex rounds).
- Open PRs #221, #223, #224, #225 and #228 belong to other sessions. Leave them alone.

## Suggested skills
- `superpowers:using-git-worktrees`: the PR B worktree.
- `superpowers:test-driven-development`: each plan task.
- `superpowers:subagent-driven-development` or `superpowers:dispatching-parallel-agents`: delegate PR B to an agent (sonnet, xhigh) and keep orchestration here.
- `codex`: the pre-merge review loop.
- `superpowers:receiving-code-review`: Codex findings and bot threads (`pr-review-threads.py`, `pr-resolve-thread.py`).
- `superpowers:verification-before-completion`: before reporting a PR ready.
- `superpowers:finishing-a-development-branch`: merge and cleanup with `~/.claude/scripts/worktree-cleanup.py`.
