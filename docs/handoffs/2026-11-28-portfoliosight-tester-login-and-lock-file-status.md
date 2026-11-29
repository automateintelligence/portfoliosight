# Tester login and lock file: status, 2026-11-28 22:50 PST

Session: [PS] UI updates -devbox. Written for a fresh session to pick up.

## PRs
| PR | What | State |
|---|---|---|
| #202 | One-thread volatility fit, rebuilt stale fixtures | Merged; worktree and branch removed |
| #217 | Cloudflare Access runbook (docs/plans/2026-10-13-ks001-cloudflare-runbook.md:753-1296), spec Q5 answered, Q7 deferred | Draft, 3 Codex rounds done, 0 open threads; waits on owner's login question 1 |
| (uv.lock) | Lock file, Dockerfile and CI install from it; branch build/uv-lock, worktree .worktrees/uv-lock | Agent running; full pytest pre-merge run was at 60% at 22:44 under load ~37 (slow, not hung). PR number pending |

Merge order once the owner approves: uv.lock PR (independent), then #217 after question 1 is answered 1a.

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
- When the uv.lock agent reports: verify the PR (draft, Codex rounds, `pr-review-threads.py`), report it ready.
- Login build tasks (plan docs/plans/2026-11-15-portfoliosight-otp-login-plan.md, PRs A to E) are blocked on question 1.
- #217 P3 left: readback check 3 (~line 1240) wrong under Q4 n.
- Not confirmed from Cloudflare docs: free-plan seat count, dashboard labels, WAF challenge vs Access callback, logout ends sessions team-wide (spec 4.4 says hostname only).
- Rule: full test suite only as the pre-merge check; iterate on changed tests only.
