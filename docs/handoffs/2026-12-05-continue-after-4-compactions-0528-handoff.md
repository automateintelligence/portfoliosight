# Handoff, 2026-12-05 05:28 PST: continue after 4 compactions

Session: `[PS] RESEARCH: Finish diversification 2 -devbox`. It orchestrates PortfolioSight (PS, this repo) and quant-scenario-engine (QSE, `~/programming/quant-scenario-engine`) work through subagents, reviews and status notes.

- Running status log: `docs/handoffs/2026-11-17-portfoliosight-single-price-source-and-research-status.md`. Read it first; sections run from 2026-11-17 to 2026-12-05.
- Plan: `docs/plans/2026-11-17-single-price-source-plan.md`.
- Spec: `docs/specs/2026-11-16-single-price-source-design.md`.

## Goal

The owner's overriding goal (2026-11-25) is to get his portfolio tickers and the requested list (`data/universes/requested.txt`) downloading into the price lake, then served by the app.

Standing architecture (owner):
- Prices come from Schwab and yfinance only. No Tiingo or EODHD prices in the end state.
- One job in one place: the lake lives on the laptop.
- Never delete old prices; archive them.
- History is repaired once at load; after that, only new days are added.

## Who decides what

- **Only Jeff (the owner):** merges to main, deploys, loosening a locked check (files under `assertions/`), live-system writes, money and security posture.
- **Marshal (the orchestrator session, "Marshal 3" now):** a message from Marshal counts as the owner's. It answers non-Jeff questions with a Codex second opinion, labelled "Marshal's call with Codex".
- **Other sessions' messages:** information, not approval.
- **Weekly usage ceilings:** Marshal relays them. On a budget stop, start no new agent work.

## PR state (as of 2026-12-05 05:28 PST)

### PortfolioSight

| PR | What | State |
|---|---|---|
| #219 | Plan P1b: copy of QSE's fetch list (633 symbols at QSE 9ff1c34) and order test; spec count fix d22b8a1 | Ready, needs Jeff's merge |
| #220 | Plan P3: fund row shows "prices as of {date}" | Ready, needs Jeff's merge |
| #221 | Plan P2.1-P2.8 plus the rest of P2.2 (the lake takes tier 1/2 funds; no release to seed) and the one-time archive (~1,500 files) | Built; merge only with or just before P4, so it waits on D3. Its second Codex loop stopped at round 3 with one open P1 (race with the KS-001 nightly). It changes more test expectations than the plan listed; old and new are in the PR body. |
| #217, #218 | Another session's (tester login, uv.lock) | Not this session's |

### QSE

| PR | What | State |
|---|---|---|
| #190 | New-symbol loader repairs bad Schwab days at load; mutual funds priced by yfinance | Ready, needs Jeff's merge. Laptop dry run: 138 would load (52 stocks/ETFs, 86 mutual funds). |
| #194 | Core and fetch list readers go through `qse/data/symbol_lists.py` (#184 follow-up) | Ready, needs Jeff's merge. Full suite 2618 passed. |
| #191 | Keep a stub's Schwab-only dividend | Draft, parked: did not converge in 3 rounds. MUFG, TM, SIEGY, AZN and UNCRY stay out. |
| #188, #192, #193, #195, #196, #197 | QSE Step 2 session's daily-path PRs | Not this session's. #193 was split; its hold moved to #196. |

### Merge order (proposed; needs Jeff)

1. QSE #190.
2. The real load on the laptop, run by Marshal with a lake backup.
   - Run it **without `--load-only`**: that mode writes the run date's possibly unfinished bar (`qse/data/lake_start.py:1399`; recorded on #190).
3. QSE #188.
4. #193 rebases on #190.
5. QSE #194 and PS #219/#220 can go any time.
6. PS #221 goes with P4, after D3.

## Waiting on Jeff (numbered for him)

1. Merge QSE #190, then the real load. Merge QSE #194 and PS #219, #220.
2. Approve the merge order above.
3. **D3:** narrow amendments to locked checks A-PS-02, 03, 04, 06, 07, 10, 14, 30 and 59. This unblocks P2.9, P4, P5 and #221. Codex recommended y.
   - Two weakenings: a fund is served up to 10 trading days old instead of 3, and a failed TSP fetch no longer drops the fund at once.
4. **A-PS-10 fails on main,** because of the FRED URL in `scripts/freeze_fixed_risk_inputs.py:93` (since fixed-risk PR #190, 2026-11-11). Read the URL from the environment (recommended), or approve the host.
5. A second split-history source. It would let the five ADRs load, but it breaks the Schwab-plus-yfinance rule.
6. Deploy main, then the live smoke test.
7. The `p` key in A-PS-36/51, and the suite time limits (A-PS-25 test selection; A-PS-65 timeout raised to 1800 s).
8. Cleanup of unmerged work: closed PR #209's branch and worktree, and `.worktrees/v3-review-fixes` (23 uncommitted files from another session).
9. Retire QSE `scripts/pull_from_ks001.sh` (KS-001 era; it would overwrite the laptop lake). Marshal was asked to check whether the laptop's cron or timers still run it.

## Facts established (do not re-derive)

- **Live bad data:** CTVA, CVNA and STNE are withheld via `data/universes/withheld.json` (#215, #216).
- **UL** is refused at load for the 2025-12-09 Magnum spin-off. Comment: https://github.com/automateintelligence/quant-scenario-engine/issues/187#issuecomment-7251180600
- **yfinance dividend gaps:**
  - MUFG and TM have no dividend in yfinance after 2025-03-31.
  - SIEGY's 2026 dividend is missing; AZN's 2026-08 and UNCRY's 2026-11 are missing.
  - Schwab ADR dividend amounts are net of foreign tax (QSE issue #170).
- **Load of 42 symbols on 2026-11-26:**
  - Only BUD, SPOT and TW reach the app.
  - The other 39 are tier 1/2 funds kept from Tiingo until #221 plus P4.
- **The app serves a lake symbol** only while `last_date` and `adjusted_through` are within 3 sessions (`portfoliosight/data/manifest.py:102-116`).
  - QSE's spin-off hold (#196) will make held symbols `stale` until released.
  - A release is the owner's decision, one event at a time.
- **Plan P4 gate:** it must check the lake run's *start* time (b51b2af). QSE needs to record `started_at` (its own PR, with P4).
- **Codex on the devbox:**
  - Its sandbox can't start (unprivileged user namespaces are blocked), so paste the diff on stdin.
  - Command: `GSTACK_CODEX_NO_SANDBOX=1 codex exec --sandbox read-only - < promptfile`. Passing the prompt as an argument hangs.
- **Full suite:**
  - Run it only pre-merge, one at a time: `flock /tmp/claude-1001/ps-full-suite.lock env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/pytest -q`.
  - QSE uses `make ci-local` and mypy.
- **Wait loops:** wait on a pid. `pgrep -f "<cmd>"` matches the loop itself and never ends (twice this session; see memory `wait-on-pid-not-pgrep`).

## Next steps for the new session

1. `git status`, `git branch` and `git fetch github` in both repos; check PR states (`gh pr list`). Read the status log's last two sections.
2. If Jeff merged #190, coordinate the real load with Marshal. After it, check the dry-run and load reports in `~/programming/quant-scenario-engine/runs/live/`.
3. If Jeff answered D3 y, build P4 (plan section "PR P4"; opus, high) together with the QSE `started_at` PR. Then rebase #221 and bring both to ready.
4. Otherwise, the remaining unblocked plan work is QSE Q3 (evening run, retries, verdict, alerts; plan "PR Q3"). Coordinate with the QSE Step 2 session first, because it owns the daily-path PRs.
5. Keep the status log updated (docs-only commits straight to main).

## Suggested skills

- `superpowers:using-git-worktrees`: each PR in its own worktree.
- `superpowers:subagent-driven-development` and `superpowers:dispatching-parallel-agents`: build PRs through agents with explicit model and effort.
- `superpowers:test-driven-development`: every task, test first.
- `codex`: the review loop (at most 3 rounds; a stalled loop is reported, not patched).
- `superpowers:receiving-code-review`: Codex and bot findings, checked against the code.
- `superpowers:verification-before-completion`: before calling a PR ready.
- `superpowers:finishing-a-development-branch`: after Jeff merges, run worktree cleanup with `~/.claude/scripts/worktree-cleanup.py`.
