# Status: tester login, wind-down (2026-12-21)

Session: [PS] UI updates 2 -devbox. Orchestrator: Marshal 5. Follows
`docs/handoffs/2026-12-15-continue-after-3-compactions-0144-handoff.md` (still valid for rules and context).

## State
| Plan PR | State |
|---|---|
| A, F, C | Merged (#231, #230, #217) |
| B: smoke tests with the service token | Not started. Held by Marshal for budget (2026-12-15, 2026-12-21). Worktree `../portfoliosight-smoke-token`, branch `login/smoke-token` at 2f02a1c, no commits, no upstream |
| D, E | Owner's word only |

Note for PR B: some line references in the plan are stale (plan cites `scripts/smoke_preview.sh:56-61`; the file has 30 lines). Work from the code.

## Waiting on the owner
- PS-UI-Q5 answered a (run the dry run) on 2026-12-21. Not run: the dry run (runbook step 4b) needs
  `PS_ACCESS_CLIENT_ID` (step 3, dashboard service token) and `PS_ACCESS_DOMAINS` / `PS_ACCESS_EMAILS`
  (step 4a). All three are absent from the devbox env file, so `scripts/cloudflare_access.py` refuses
  in `read_config`. Follow-up put to the owner via Marshal 5: a) owner does 3, 4a, 4b on the laptop
  (recommended); b) owner copies the lines to the devbox and says the word, this session runs 4b.
- PR B start: Marshal's or the owner's word.
- Deletion of branch `docs/access-app-scoped`: owner.

## Resume
On the word: PR B per plan "PR B" (tasks 2.1-2.3), one sonnet xhigh agent in the worktree above, test-first,
Codex loop of at most 3 rounds, merge own READY PR, report to Marshal.
