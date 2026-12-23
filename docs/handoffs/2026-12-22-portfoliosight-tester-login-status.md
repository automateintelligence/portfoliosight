# Status: tester login after PR B (2026-12-22, before the devbox reboot)

Session: [PS] UI updates 2 -devbox. Orchestrator: Marshal 5. Replaces
`docs/handoffs/2026-12-21-portfoliosight-tester-login-wind-down.md`; rules and context as in
`docs/handoffs/2026-12-15-continue-after-3-compactions-0144-handoff.md`.

| Plan PR | State |
|---|---|
| A, F, C | Merged (#231, #230, #217) |
| B: smoke tests with the service token | Merged as #232 (0165da6). Its four production login tests moved to PR D (decision 2026-12-21, locked check A-PS-65); the plan records that PR D is not ready until they run and pass |
| D: the switch | Owner's word only. Must settle how the four tests (production-only) are run before merge; first draft in commit 6a83b33, `web/e2e/preview.spec.ts:129-183`. Its stub env in `tests/test_smoke_scripts.py` needs the two token lines |
| E: cleanup | After the owner declares the rollout done |

Open: issue #234 (automated test of the header scoping on the site's hosts).

Waiting on the owner: PS-UI-Q5 follow-up (dry run needs `PS_ACCESS_CLIENT_ID`, `PS_ACCESS_DOMAINS`,
`PS_ACCESS_EMAILS` in an env file: laptop, or devbox on his word); PR D; deletion of branch
`docs/access-app-scoped`.

Housekeeping: local branch `login/smoke-token` is squash-merged; remove with the cleanup script
(`--prs --apply`). No worktree, no work in flight.

Codex on the devbox: `codex exec --sandbox danger-full-access` (or gstack /codex) confined by the
prompt to the PR worktree; round 1 applies its own P0/P1 fixes, later rounds review only.
