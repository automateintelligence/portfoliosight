# Tester login and lock file: status, 2026-11-28 22:50 PST

Session: [PS] UI updates -devbox. Written for a fresh session to pick up.

## PRs
| PR | What | State |
|---|---|---|
| #202 | One-thread volatility fit, rebuilt stale fixtures | Merged; worktree and branch removed |
| #217 | Cloudflare Access runbook (docs/plans/2026-10-13-ks001-cloudflare-runbook.md:753-1296), spec Q5 answered, Q7 deferred | Draft, 3 Codex rounds done, 0 open threads; waits on owner's login question 1 |
| #218 | uv.lock (versions = validated .venv), Dockerfile installs from it with hashes, tests/test_lock.py; branch build/uv-lock | Draft, 1 Codex round (no P0/P1, P2 fixed), 0 threads; image builds (sg docker), full suite 2289 passed with one-thread BLAS, 2026-11-29 |

Merge order once the owner approves: #218 (independent), then #217 after question 1 is answered 1a.

## Owner's open questions (none answered by him yet)
From docs/specs/2026-11-15-portfoliosight-otp-login-design.md section 11:
1. Login type: a Cloudflare Access one-time PIN (recommended), b code built into the Worker.
2. Individual addresses beside domains: y recommended.
3. Session length: a one month recommended.
4. Service token for smoke tests: y recommended.
6. Who creates the Access app: a owner in dashboard (recommended).
Plus: approve the uv.lock PR (changes what the server installs at deploy).
Answered: 5a keep `?admin=` (Marshal's call with Codex). Deferred: 7, dated "no login" notes go in at the switch.

All of these are login, security, account or deploy decisions: they wait for the owner, not Marshal.

## Next steps
- #218 before merge: recheck bot threads; image not yet run on KS-001. Session stopped at the 2026-11-29 budget stop.
- Login build tasks (plan docs/plans/2026-11-15-portfoliosight-otp-login-plan.md, PRs A to E) are blocked on question 1.
- #217 P3 left: readback check 3 (~line 1240) wrong under Q4 n.
- Not confirmed from Cloudflare docs: free-plan seat count, dashboard labels, WAF challenge vs Access callback, logout ends sessions team-wide (spec 4.4 says hostname only).
- Rule: full test suite only as the pre-merge check; iterate on changed tests only.

## Update 2026-12-10 01:58 PST
- #218 merged 2026-12-09 on the owner's word; worktree and branch removed. Not deployed.
- Owner's login answers recorded in #217 (spec approved 2026-12-09). PS-UI-Q2 closed: the API token keeps "Account API Tokens Write".
- PS-UI-Q3 answered c: #217 gets two fixes (the script refuses a policy whose app_count is not 1; the runbook says "stop and ask the owner" instead of deleting or renaming a conflicting app), then one Codex round, then reported ready. Starts after 00:00 PST 2026-12-11 (budget wind-down). Merge is the owner's.
- Branch docs/access-app-scoped (5ae3187, the rework draft) is OBSOLETE, waiting on the owner to delete it. It is pushed, and its worktree was removed. Not in main.
