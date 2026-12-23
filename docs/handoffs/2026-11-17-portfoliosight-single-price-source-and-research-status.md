# Status note, 2026-11-17: single price source, research PR B, link setting

Session: [PS] RESEARCH: Finish diversification 2 -devbox. Parked at Marshal's wind-down (usage 68%). Every branch below is pushed; no worktree of this session has uncommitted work. Nothing was merged or deployed after the checkpoint below.

## Checkpoint merged to main today (owner's word)

#204 (smoke suite), #202 (failing tests), #207 (pyright 0 errors), #205 (research PR A), #206 (No allocation limits checkbox, wording). Main after them: `d61dc06`; docs since: `80aa189` (spec), `c89adc3` (plan). Python 2110 passed; web 648 passed; lint and pyright clean. **Not deployed.** Two locked checks fail on main: A-PS-36 (fixed by #212) and A-PS-25/A-PS-65 (suite runtime over their 1000 s / 1200 s limits, see below).

## Open PRs

| PR | Repo | What | State | Needs |
|---|---|---|---|---|
| #212 | portfoliosight | `nl` added to the link contract (spec 8.1, locked A-PS-36, A-PS-51 one token) | ready | merge; then decision 13 (`p` key) |
| #211 | portfoliosight | P1: funds.json, requested.txt (26 owner tickers), QSE fetch-list export (629 / 273 new) | ready | merge; owner glance at 26 hand-typed names in the PR body |
| #208 | portfoliosight | Retry-After on 429; page counts down and retries once | ready except the suite-time checks | merge |
| #210 | portfoliosight | Research PR B, model-side gates | stopped at 3 Codex rounds (3 P1 open) | decision 4 (fourth round with the allow-list fix) and 6 (empty comparison) |
| #209 | portfoliosight | `nl` out of the link | closed, superseded by #212 | decision 14 (delete its worktree and branch) |
| #184 | quant-scenario-engine | Q1: missing core list stops the run; 629-symbol fetch list with one allow-list reader | 3 rounds, round 3 P1s are two read-only readers | decisions 11, 12 |
| #183 | quant-scenario-engine | Q2: start or rebuild a symbol from the lake's own files; load new symbols | 3 rounds, 2 P1 open; structural fix written in the PR body, Codex design attack done (extends, does not overturn; split guard overturned) | decisions 9, 10 |
| #182 | quant-scenario-engine | G0: Schwab probe script | 3 rounds, round 3 fixes unreviewed | decision 5 (strip automatic conclusions) |
| #181 | quant-scenario-engine | Lake and EODHD archive to R2 | parked as draft by the owner | later |

Merge order when approved: #212, then #211, then #208 (portfoliosight); #184 before #183 in QSE (one-line import conflict in `scripts/daily_pipeline.py` near line 65 for whichever goes second); #182 any time after decision 5. Then deploy main (owner) and run the live smoke.

## Decisions for Jeff

1. **D3, locked checks:** may A-PS-02, 03, 04, 06, 07, 10, 14, 30, 59 be updated to the new single-price-source rules (10-trading-day served rule, nightly fetches no prices, Tiingo code removed)? Recommended y. Without it, S3, S4, S8, F1, F10, M2, M5 of the spec's expectations are not met. Plan tasks P2.9, P4, P5 are BLOCKED-D3.
2. **Deploy** main after #212 merges, then the live smoke. Recommended y.
3. **QSE Step 2 frozen copy** on the laptop (needs Jeff at the laptop). It gates the load of new funds (plan O4).
4. **#210:** a fourth Codex round using the structural fix in its PR body (validate every input row against one finite-value allow-list before any computation; explicit "no pool row" count instead of `-inf`). Recommended y.
5. **#182:** strip the automatic conclusions; the probe saves raw answers and prints tables, conclusions written by hand. Recommended y. Also: no yfinance price comparison in the probe (recommended).
6. **#210 reading 4:** check (b) with no comparable pool row: a, pass and list it, as the approved plan says (recommended); b, stop the run.
9. **#183 scope:** a, only the new load/build paths with one complete validator over every input of those paths, existing daily-path weaknesses filed as a separate QSE issue (recommended); b, rework the daily path too (touches what Step 2 reads).
10. **Missing splits:** the 40% guard is dropped (Schwab history is already split-adjusted, so it cannot see a split). a, rely on the Schwab vs yfinance price comparison at load, test it on real past splits, state the limit (recommended); b, find a second split source.
11. **#184 follow-up:** route the dataset-build loader and `refetch_eodhd_fundamentals.py` through the shared list reader. Recommended y.
12. **#184 overlap:** a ticker on both QSE lists stays allowed and fetched once (recommended), or refuses the file.
13. **`p` key:** add the file-prices key to A-PS-36 / A-PS-51 key lists with priced test states (second locked-check change). Recommended y, own PR.
14. **Delete #209's worktree and branch** (superseded). Recommended y.
15. **Suite time vs A-PS-25 / A-PS-65:** the suite takes about 1380 s on an idle devbox; the 40 slowest tests are 730 s (research 454, engine 164, nightly 94). Options: A-PS-25 runs only engine-covering tests (locked change), make the slow research tests smaller, or raise the limits (locked change). No change made.

## Owner steps on the laptop (plan `docs/plans/2026-11-17-single-price-source-plan.md`, O1-O10)

- O1, Schwab probe (after decision 5). Do not run the 06:45 snapshot at exactly 06:45: it competes with the lake job.
- O2, two healthchecks.io checks (`QSE_LAKE_HC_URL`, `PS_SYNC_HC_URL`); confirm `QSE_SCHWAB_HC_URL`.
- O4, load new funds: only after the QSE Step 2 session confirms its snapshot.

## Facts established today

- EODHD Fundamentals paused until 2027-01-16 (API 403); options (UnicornBay) still 200. EODHD dividends and splits were already refused before the pause.
- R2 holds no lake copy; the laptop and the /mnt/d USB drive are the only copies (owner: enough for now).
- FCX and TSM are `seed`/`pending` in R2 (lake check stale since 2026-10-15 and 2026-03-27); WMT is served; the other 26 requested tickers are absent.
- Live limiter enforces 5 tensor POSTs a minute per IP (6th refused, verified).

## Not this session's

`.worktrees/v3-review-fixes` (branch `fix/v3-review-fixes`) has 23 uncommitted files from an earlier session, including locked-check edits. Untouched; owner to decide.

## Update 2026-11-25: owner merged, delegated open decisions to Codex

Merged by the owner's word: #212, #211, #208 (main `57afcef`). Not deployed. The owner said "Ask /codex any other open questions"; Codex's picks (consult, read-only) are now the decisions:

| Decision | Codex pick |
|---|---|
| D3, locked checks A-PS-02, 03, 04, 06, 07, 10, 14, 30, 59 | y, narrow amendments only: retire Tiingo/seed/splice/ledger requirements, keep each check's core protection (arithmetic, publication integrity, redaction, catalog). The spec must state the two real weakenings: freshness 3 to 10 sessions (A-PS-07, 59) and no immediate TSP exclusion on a failed fetch (A-PS-30). |
| 4, #210 fourth round | y, with validation of every input row before mutation and output checks |
| 5, #182 | strip automatic conclusions; no yfinance comparison in the probe |
| 6, #210 empty comparison | pass and list, counts reported separately; malformed pool data stops |
| 9, #183 scope | new paths only; daily-path weaknesses to a separate QSE issue |
| 10, splits | b, a second split source (price agreement cannot prove a split list complete); loader refuses to vouch without one |
| 11, #184 readers | y, separate PR, keep CSV support and core-only dataset membership |
| 12, #184 overlap | allow, fetch once |
| 13, `p` key | y, own PR, priced states in A-PS-36 and A-PS-51 |
| 15, suite time | A-PS-25 selects tests by demonstrated engine coverage (100%, no omissions); A-PS-65 timeout raised (Codex suggested 1800 s) |

Codex also found the plan's gate wording backwards: "the run ended after the close" is not stricter than "started after the close" (a run can start before the close and end after it). The gate must check the run started after the close. Fix in the P4 task.

New tickers from the owner: TW, IXN, BNY (BK now trades as BNY), B (Barrick, formerly GOLD) and GOLD (now Gold.com) go on the requested list; owner to say which of B and GOLD he holds.

## Update 2026-11-26

Owner's word: #214 merged (GOLD off the requested list; main `779d541`); CTVA hidden; lake repair to the QSE Step 2 session (that session is confirming with the owner before it writes); spin-offs tracked in quant-scenario-engine #187; capital gains go into the lake's dividend records (separate QSE PR after the repair, as the QSE session recommends).

- CTVA: live R2 catalog changed by hand (manifest status `unavailable`, reason "price error under repair; no data since 2026-03-20"; symbols.json rewritten, 1548 served). Prices untouched; backups of manifest, symbols and lake overlay kept in the session scratchpad. The next laptop lake sync would serve it again; a PR adds a withheld-symbols list that the sync honours.
- New-fund loader (QSE #186): the held-out dry run passed 5 of 276 under the strict rule. Delegated to Codex: it chose to store Schwab's prices and report yfinance disagreements, with three gaps: a bad Schwab bar on a disputed day (now: refuse when Schwab's bar is the outlier), a missing dividend no price check can see (stated limit), spin-off value not counted (#187). Steady offsets still refuse (10-session median ratio, 0.5% shift, calibrated on the A-L half and confirmed on M-Z). Being built on #186; then a laptop dry run.

### Later 2026-11-26

- Merged by the owner's word: portfoliosight #215 (withheld list) and #216 (CVNA, STNE added); quant-scenario-engine #186 (loader keeps Schwab's bars, judges disputed days and offsets) and #189 (loader adopts the daily job's 22-session stubs, archives them in stub_replaced/).
- Laptop load 14:49 PT: 42 new symbols loaded with full history (lake fingerprint b2974902..., backup in the laptop's data/tft/snapshots/lake_load_20261126/). AZN and UNCRY refused: their stubs carry a Schwab dividend yfinance does not list (2026-08-07, 2026-11-24); recheck later.
- The PS sync takes only BUD, SPOT, TW of the 42: the other 39 are tier 1/2 funds the nightly already keeps from Tiingo ("kept current by the provider"). Moving them to the lake is plan P2-P5 (single price source), which needs the D3 locked-check amendments.
- Open: quant-scenario-engine #190 (one-time repair of bad Schwab days at load; mutual funds yfinance-priced with Schwab as the cross-check; simulated 104/152 stocks and ETFs, 97/124 funds), being rebased on #189, then a laptop dry run. QSE Step 2 session: lake repair, #188 (daily job keeps stored rows), a PR so the daily job only extends started symbols.
- Found: the 06:45 run stores day T's bar 15 minutes after the open and the 02:00 build uses it for last_close (fixed by storing only final sessions, QSE side). Schwab's mutual fund history is back-shifted by the last distribution and not split-adjusted (SEC N-CSR check; notes in the session scratchpad navcheck/).

## Update 2026-11-28 (weekend, Marshal answering with Codex)

- quant-scenario-engine #190 ready (laptop dry run: 138 load, 52 stocks/ETFs and 86 mutual funds); needs Jeff's merge, then Marshal's real load with a lake backup.
- quant-scenario-engine #194 ready (core and fetch list readers through symbol_lists; full suite 2618 passed; mypy errors same as main); independent of #190.
- quant-scenario-engine #191 parked as draft: keeping a stub's Schwab-only dividend did not converge in 3 Codex rounds (splits can hide); at head ddb30b10 it would load none of MUFG, TM, SIEGY, AZN, UNCRY. They wait for yfinance to list the dividends, or for a second split source (Jeff's call). yfinance's MUFG and TM dividend lists also stop at 2025-03-31.
- UL is refused for the 2025-12-09 Magnum spin-off (noted on quant-scenario-engine #187).
- Plan P4 gate corrected to check the lake run's start time (b51b2af); needs QSE to record `started_at`.
- QSE Step 2 session: #192 (daily job extends only loaded symbols), #193 (spin-off hold on adjusted_through; release one event at a time by the owner's decision). Merge order: #190, then #193 rebased on it.
- Still Jeff's: merge #190 and #194; Tiingo to lake switch (locked checks); deploy main; `p` key; suite time limits; #209 and v3-review-fixes cleanup.

### Wind-down 2026-11-28 (budget stop, 93%)

PRs (quant-scenario-engine unless noted): #190 ready; #194 ready; #191 draft, parked (not converging); #193, #196 (Step 2 session) in review; #188 draft, waiting on Jeff for a fourth round. No open portfoliosight PRs.

Merge order: #190, then the real load on the laptop **without `--load-only`** (that mode writes the run date's possibly unfinished bar, lake_start.py:1399; P2 recorded on #190), then #188. #193 rebases on #190. #194 any time.

Needs Jeff: merge #190 and #194; approve the order above; a second split-history source (would let MUFG, TM, SIEGY, AZN, UNCRY load; breaks the Schwab plus yfinance rule); the Tiingo to lake switch (locked checks); deploy main; `p` key; suite time limits; #209 and v3-review-fixes cleanup; whether `scripts/pull_from_ks001.sh` (QSE, KS-001 era, would overwrite the laptop lake) is retired.

## Update 2026-12-05 (Marshal 3, 75% push)

- portfoliosight #219 ready (plan P1b: QSE list copy, 633 symbols at QSE 9ff1c34; order test). #220 ready (plan P3: "prices as of" note).
- portfoliosight #221 (plan P2.1-P2.8 plus the rest of P2.2 and the one-time archive, Marshal's y on both): full suite 2416 passed; second Codex loop stopped at round 3 with one open P1, a race with the KS-001 nightly. Merge only with or just before P4, so it waits on D3. More test expectations changed than the plan listed (each listed in the PR body).
- Locked check A-PS-10 fails on main: FRED URL in `scripts/freeze_fixed_risk_inputs.py:93` (since #190, 2026-11-11). Needs Jeff: read it from the environment, or approve the host.
- GOLD is still on QSE's fetch list after #214 (the export never removes); harmless, a QSE list edit later.

### Later 2026-12-05 (session "Finish diversification 3")

- QSE plan PR Q3 (evening price run, retries, verdict, alerts) started off QSE main on `feat/evening-price-run-alerts` (worktree `.claude/worktrees/evening-price-run`), opus high. The QSE Step 2 session had no objection: not stacked on its #188/#192/#195/#196/#197; rebase on whichever merges first. Design notes from it are in the build brief (run_at passed from main, breaker count in one place for #192, a raised step counts as not finished for #196).
- QSE #199 (plan Q3) built: 9 task commits, Codex rounds 1-2 fixed (6 findings), `make ci-local` 2661 passed at 744d0e60, 0 bot threads. Round 3 left one P1 open (state folder unwritable after a same-day ok: the retry skips; the failure alert still goes out); loop stopped at 3 rounds. Needs Jeff: that P1 (accept as a stated limit, or a fail-closed fix), and one existing test not in the plan's list (`test_a_schwab_failure_never_brings_a_yfinance_price`: 503 now retried, request list 1 -> 3). Then mergeable; rebases on whichever QSE Step 2 PR merges first.
- QSE #199 ready (Marshal's call on both questions): round 3 P1 fixed fail-safe in ebadbc4d; test change 1 -> 3 Schwab calls approved and named in the PR body. `make ci-local` 2662 passed. Needs Jeff's merge.

## Update 2026-12-09 (overnight; Jeff's answers through Marshal 3)

- Merged on MSL-1: PS #219 (52c48da), PS #220 (6d912b8), QSE #194 (0ea1eb54). PS #218 merged by another session.
- PS-Div-Q2 (D3) a and Q3 b: building. PS #222 (A-PS-10 adds fred.stlouisfed.org, exact match) ready; merge approved (Q11). #221 gets P2.9 plus gate changes A-PS-07, A-PS-59 (seven unlisted pins of the 3-session rule change with them, under D3). QSE #201 (lake records `started_at`, start of the last daily price run) ready; merge approved (Q12). Next: P4 (A-PS-30) on #221, then P5 (A-PS-02, 03, 04, 06, 10, 14).
- PS-Div-Q7 (`p` key, A-PS-36/51) and Q8 (A-PS-25 engine tests only, A-PS-65 1800 s): agents building own PRs.
- PS-Div-Q9 done: 23 files saved on `wip/v3-review-fixes-uncommitted-2026-12-09` (c552198); #209 branch and worktree deleted.
- PS-Div-Q10: QSE #202 retires `scripts/pull_from_ks001.sh` (laptop check clean; root crontab unreadable); merge approved.
- PS-Div-Q13 a: refreeze `.frozen` for the 14 drifted checks after #222. Hygiene exclusion of `freeze_fixed_risk_inputs.py` removed after #222.
- Full suites on the devbox now run one at a time under `flock ~/.cache/devbox-fullsuite.lock` (Marshal's rule). No deploy until Jeff (PS-Div-Q6).

### Later 2026-12-09 (overnight)

- Merged: QSE #201 (`d8c32a45`, lake records `started_at`), QSE #202 (`54c3684b`, `pull_from_ks001.sh` retired), PS #222 (`1c69f27`, A-PS-10 allows fred.stlouisfed.org), PS #227 (`7c52be6`, A-PS-36/38/41/46/51 refrozen), PS #226 (`f4c7a30`, hygiene scans the FRED freezer). QSE #191 closed (PS-Div-Q5).
- Open, waiting on the board: PS #223 (`p` key, Q17), PS #224 draft (P4, A-PS-30; Q14 A-PS-31 setup, Q16 overlap limit), PS #225 (A-PS-25 fixed; A-PS-65 needs Q15), refreeze of the other nine (Q18). PS #221 merges with #224. QSE #190, #199 wait on PS-QSE-Q17 after QSE Step 2's update pass.
- Next: P5 (retire Tiingo; A-PS-02, 03, 04, 06, 10, 14) stacked on #224.
- P5 built: PS #228 draft, stacked on #224 (gate changes A-PS-02, 03, 04, 10; A-PS-06 and A-PS-14 retired; A-PS-07 second change; Tiingo code removed, label kept in stored data). Full suite held until P4 settles. Freezer keeps cache-only path (PS-Div-Q19 a, Marshal's call). Footer wording is PS-Div-Q20 (A-PS-48).
- Stack merge order: #221, #224, #228. Waiting on the board: PS-Div-Q14, Q15, Q16, Q17, Q18, Q20; PS-QSE-Q17. Full suites on the devbox: one per session, via ~/.local/bin/suite-slot; targeted runs capped at 2 workers.

## Wind-down 2026-12-09 10:59 PST (budget stop, 91% weekly; Marshal 3)

All branches pushed; no runs of this session in flight. Nothing new starts until Jeff lifts the stop.

**Merged 2026-12-09:** PS #219, #220, #222, #226, #227; QSE #194, #201, #202. QSE #191 closed.

**Open PRs**

| PR | What | State | Waits on |
|---|---|---|---|
| PS #221 | P2 + P2.9; A-PS-07, A-PS-59 | ready; full suite 2420 | merges with #224 |
| PS #224 (draft) | P4: nightly fetches nothing, publish gate; A-PS-30 | built, 3 Codex rounds; full suite not run | PS-Div-Q14 (A-PS-31 setup), PS-Div-Q16 (overlap limit) |
| PS #228 (draft) | P5: Tiingo removed; A-PS-02, 03, 04, 07, 10; A-PS-06, 14 retired | built, Codex 1 round clean; full suite not run | #224; PS-Div-Q20 (footer, A-PS-48) |
| PS #223 | `p` key in A-PS-36, A-PS-51 | ready; full suite 2290 | PS-Div-Q17 (merge) |
| PS #225 | A-PS-25 engine tests only (green); A-PS-65 1800 s (still red) | full suite not run | PS-Div-Q15 (A-PS-65 limit; README 64 of 60 lines) |
| QSE #190 | loader repairs bad Schwab days at load | ready (needs update after Step 2's merges) | PS-QSE-Q17 (order), then the laptop load |
| QSE #199 | Q3 evening run, retries, verdict, alerts | ready (needs update after Step 2's merges; conflicts with #192/#195 resolved by rebase) | PS-QSE-Q17 |

**Merge order:** PS: #223 and #225 any time after their answers; #221 then #224 then #228 together. QSE: Step 2's #193, #196, #197, then #190 and the real laptop load, then #188 and #199.

**Also with Jeff:** PS-Div-Q18 (approve four past locked-check edits so nine checks refreeze), PS-Div-Q21 (Schwab and Yahoo data licences: settle before any of their prices reach a public page; no deploy and no price-design change until then), PS-Div-Q6 (deploy).

**On resume:** run the held full suites one at a time via `~/.local/bin/suite-slot` (#224, then #228, then #225); targeted runs capped at 2 workers.

## Owner ruling 2026-12-09 12:2x PST (via Marshal 3)

- PS-Div-Q21 settled: "We are NOT showing their prices publicly! We are using prices internally." Data licensing for Schwab and yfinance prices does not arise; P4 and P5 proceed as designed. Recorded as decision 13 in docs/specs/2026-11-16-single-price-source-design.md. Do not raise it again. PS-Div-Q20 (footer wording) stays open.
- Budget stop lifted 12:04 PST. QSE #199 updated over #201/#202/#192/#195 (332387ae; 408 targeted tests pass); its full check runs when a slot is free.

## Daily ceiling stop 2026-12-09 16:08 PST (Jeff: 25% per day this week, via Marshal 3)

Nothing running; every branch pushed. Resume after midnight Pacific.

| PR | head | state | waits on |
|---|---|---|---|
| PS #223 | b898575 | full check passed (2290 passed) | PS-Div-Q17 |
| PS #225 | 684b392 | full check passed (2290 passed) | PS-Div-Q15 |
| PS #221, #224, #228 | - | stack; #224/#228 full suites held | PS-Div-Q14, Q16 |
| QSE #199 | 332387ae | ci-local passed (2731 passed) | board question sent: merge now (rec) or after #188 |
| QSE #190 | 6d227f9e | main merged in; ci-local passed (2731 passed) | board question sent: merge, laptop dry run, then real load (rec) |

- PS-Div-Q6 answered b: deploy and live smoke test after the PS merges. PS-QSE-Q17 answered a: order #200, #192, #195 (merged), #190 and the load, #188, #193, #196, #197; each merge and the load still need Jeff's word.
- Open board: PS-Div-Q14 to Q18, Q20, plus the two QSE questions above.
- **On resume:** once the #190 board question is answered, write the laptop dry-run and load commands; then run the held suites one at a time via suite-slot (#224, then #228).

## Wind-down 2026-12-10 02:03 PST (Thursday ceiling, via Marshal 3)

Nothing running; every branch pushed. Resume after midnight Pacific.

| PR | head | state | waits on |
|---|---|---|---|
| PS #223 | b898575 | ready; full check passed | PS-Div-Q17 |
| PS #225 | 684b392 | ready; full check passed | PS-Div-Q15 |
| PS #221 | d533e71 | main merged in; full check passed (2420) | board (A-PS-59 refreeze, PS-Div-Q18) |
| PS #224 (draft) | aedf0e7 | over #221; full check passed (2453) | PS-Div-Q14, Q16 |
| PS #228 (draft) | 6622f04 | over #224; full check passed (2362); e2e for smoke.spec.ts not run | #224 |
| QSE #199 | 332387ae | ready; ci-local passed | its board question (merge now, rec) |
| QSE #190 | 6d227f9e | ready; ci-local passed | its board question (merge, laptop dry run, then load, rec) |

- Merge order: PS #221, then #224, then #228 (stack); #223 and #225 independent. QSE: #190 and the load, #188, #193, #196, #197 (PS-QSE-Q17 a); #199 per its own question.
- Needs Jeff: PS-Div-Q14 to Q18, Q20, and the two QSE questions. Deploy waits until after the PS merges (PS-Div-Q6 b).
- 2026-12-10 00:4x: the first stack suite run was killed for low devbox memory; rerun on Marshal's go passed.
- **On resume:** e2e for #228 (build first; ask Marshal, full-suite slot); laptop commands for #190 once answered.

## 2026-12-21 03:5x PST: QSE #199 and #190 merged (PS-QSE-Q27 a, Q28 a)

- QSE #199 merged as 6086202d; #190 updated over it and merged as a61c8aa3. Worktrees and branches removed.
- Laptop steps: quant-scenario-engine docs/runbooks/2026-12-21-laptop-lake-load-after-190.md (ed5789af): dry run, count compare against #190's tables, real load only on ALL MATCH. Waits on Marshal or Jeff to run it on the laptop.
- QSE main is red on 4 clock-bound tests, none of them #190's: FOMC_DATES_2025_2026 ends 2026-12-09 (get_next_fomc_date() returns None), and a chain-cache test's file is past 365 days. Reported to Marshal; it needs an owner.
- PS #221/#224/#228 passed full suites on 12-10; still wait on PS-Div-Q14 to Q18 and Q20.

## Wind-down 2026-12-21 04:0x PST (Jeff's word, via Marshal 5)

Nothing running; every branch pushed.

| PR | state | waits on |
|---|---|---|
| PS #223 | ready, full check passed | PS-Div-Q17 |
| PS #225 | ready, full check passed | PS-Div-Q15 |
| PS #221 | full check passed | PS-Div-Q18 (A-PS-59 refreeze) |
| PS #224 (draft) | full check passed | PS-Div-Q14, Q16; after #221 |
| PS #228 (draft) | full check passed; e2e for smoke.spec.ts not run | after #224 |
| QSE #199, #190 | merged 2026-12-21 | - |

- Merge order: PS #221, #224, #228 (stack); #223 and #225 independent. QSE next: laptop dry run and load (runbook above), then #188, #193, #196, #197.
- Needs Jeff: PS-Div-Q14 to Q18 and Q20. Deploy after the PS merges (PS-Div-Q6 b).
- Laptop dry-run reports from Marshal: record them on arrival, nothing more.

## 2026-12-21 laptop lake dry run (recorded only, per wind-down)

Run by Marshal -wsl-22 on QSE main ed5789af. All four lines DIFFERENT, so no real load; nothing written to the lake.

| half, kind | load (already in lake) | expected |
|---|---|---|
| A-L stock | 39 of 70 (22) | 44 |
| A-L fund | 33 of 53 | 53 |
| M-Z stock | 52 of 82 (20) | 60 |
| M-Z fund | 40 of 71 | 44 |

- Top refusals. Funds: too_many_replaced (25 in M-Z, mostly Vanguard target-date and Schwab index funds), coverage_gap, stub_dividends_disagree. Stocks: price_offset, offset_inconclusive, too_many_undecided on foreign ADRs, and session_count_mismatch.
- Files on the devbox in ~/handoffs/qse-lake-start-2026-12-21/: lake_start_dry_2026-12-21_{AL,MZ}_main.json, compare.txt (every refused symbol), two run logs. The symbol lists were read from ~/programming/qse-pr186/runs/live/ (123 and 153 symbols).
- Not analysed yet. On resume: find out why the counts fall short of #190's simulated ones (A-L funds most of all: 33 against 53), then take it to the board.

## 2026-12-21 PS-Div-Q14 answered a (recorded during wind-down)

- A-PS-31 may change its setup only: a made-up price-data record that passes the gate, and the nightly called without providers. The claim stays word for word, in its own commit with a gate-change note. To be done on #224 when work resumes. Jeff asked why this needed asking and what No would mean; the answer went to Marshal 5 (No: #224 cannot merge, and P4 is dropped or redesigned).

## 2026-12-21 evening: resume (Marshal 5, on Jeff's word)

- PS #224: A-PS-31 setup-only gate change, d4c56b1, under PS-Div-Q14 a (note docs/reviews/2026-12-21_gate-change_a-ps-31-lake-setup.md). It went from 2 failed to 2 passed. One Codex round found nothing (its sandbox read only the diff; the full file was checked by hand). .frozen not touched; A-PS-31 refreezes under PS-Div-Q18.
- Diagnosis of the laptop dry run, shared with the QSE Step 2 session (it takes the funds, this session the stocks). These are readings of the reports, untested:
  - Today's main agrees with the branch's own 2026-11-26 dry run (`runs/live/lake_start_dry_2026-11-26_*_repair.json`, same rules) on 255 of 276 symbols. #190's simulated counts ran ahead of the code even on 11-26 data, and the simulation script isn't in the repo.
  - Changed since 11-26: Dec 14-17 stub dividends from Schwab that yfinance didn't have yet on Dec 21 (most of the new refusals); FMAGX's year-end payout (Schwab 0.033 against yfinance 2); Schwab rewrote IWD's 2007-2008 closes, about 0.2493 lower; schwab_no_data for FFTWX and FIPDX.
  - The joint board question waits on the Step 2 session's fund analysis.
- The QSE main test fix is the Step 2 session's (branch fix/tests-clock-and-live-service).
- PS #223 merged as a120229 under Jeff's 2026-12-14 self-merge ruling (state/decisions.md:159); its locked-check change was approved as PS-Div-Q7 a. Pre-merge at 5babb65 (main merged in): full pytest 2448 passed, 5 skipped; ruff, format, pyright clean; 0 threads. PS-Div-Q17 is settled. Worktree and branch removed.
- Still waiting: #225 on PS-Div-Q15; #221 and #224 on PS-Div-Q16 and Q18; #228 after them (needs an e2e run). Real lake load on PS-Div-Q22.
- PS-Div-Q16 answered a (Marshal's call, not Jeff's word; Jeff may overrule): #224's overlap limit accepted as stated; the fix is issue #233 (pin every build to one sync), a separate small PR. PS-Div-Q17 withdrawn. #224 waits only on PS-Div-Q18. #228's e2e full run needs no ask; start it through suite-slot when #228 is next.

## 2026-12-22 evening

- Merged under the self-merge ruling: #235 (6c53e4f), #221 (f6a433b), #224 (6bfee39; full suite on 4105e93: 2633 passed, 5 skipped; ruff, format, pyright clean; 0 threads). Follow-up for #224: issue #233.
- QSE #210 merged (80f96ff8): no bar dated the run day is stored. QSE main is protected from today: every QSE change, docs included, goes through a PR with the ready-to-merge label.
- #225: A-PS-65's pytest leg ran past 3000 s again (3000.16 s, load 3.5 to 8.6 on 12 cores); the other legs passed. Waits on PS-Div-Q23 (rec a: 4500 s).
- #228: main merged with aedf0e7 as the merge base (only smoke.sh and .frozen conflicted), README at 60 lines, A-PS-02/03/04/07/10/48 refrozen, A-PS-06 and A-PS-14 dropped, gate intact. Full suite and e2e running.
- QSE #211 (load everything, Alpaca as third source) stays draft until Jeff's go. Dry run of 275 symbols with the recommended fund rules: 150 load, 83 flagged, 42 already in the lake. Fund rules: PS-QSE-Q30, Q36.
- QSE PR #217: the 61 flagged stocks and ETFs by cause. Schwab subtracts special dividends as a fixed dollar amount (HSBC $1.05 to the cent, 2006 to 2024; RIO; BHP); yfinance scales earlier prices by a fixed factor for corporate actions (BHP 1.1210); thin ETFs' early days missing from Schwab; launch days; recent dividends yfinance lacks; four ADRs a session apart in 2007. Board: PS-Div-Q24 to Q27; up to 36 of 61 clear if all four are a. Open: code traces for JNK/TIP's double-listed dividend and NTSX/SCHA/MTSUY's expected start.
- QSE laptop daily job has crashed since Dec 21 (QSE #199's exchange_calendars import, missing from the cron's Python); fix is board q33 with Jeff.
- Jeff's answers 22:1x PST (via Marshal): PS-Div-Q23 a (A-PS-65 4500 s, plus profile the suite and fix tests slow for no benefit, separate PR, before and after times); Q24 a, Q25 a, Q26 a, Q27 a (build into QSE #211 test-first).
- Before the devbox reboot: #225 at cadd2ae has 4500 s / outer 5100 s, note `docs/reviews/2026-12-22_gate-change_a-ps-65-timeout-4500.md`, A-PS-65 refrozen; A-PS-65 run still to do, then merge. #228 at ff42f5e (web/tests/copy.test.ts:141 drops the retired sentence); Python suite green on 55f3d83 (2542 passed, 1 skipped), web tests + build + e2e rerun to confirm after reboot, then merge. Q26 check run on the devbox: 2,367 of 2,974 Schwab-missing days are zero-volume same-close days in yfinance; thin ETFs yes, 2007 ADRs no (`~/inventory/qse-pr211-dry-run-2026-12-22/no_trade_check*.{py,txt}`; refreeze.py copied there too).
- Next after reboot: #228 web checks and merge; A-PS-65 on #225 and merge; Q24-Q27 into QSE #211; suite profiling PR.
- #228 merged as d73c349 (Tiingo retired): vitest 822 passed, e2e:local 144 passed on ff42f5e; 0 threads. #225 needs main merged in (README and .frozen will overlap) before its A-PS-65 run.

## 2026-12-23 night

- #225 merged as af4cab4: A-PS-65 4500 s (PS-Div-Q23 a), 10 passed in 3551 s at load 10-12 with the three single-thread variables set; without them 26 research tests fail on their guard. PS-Div-Q28: put the variables into the check's command.
- QSE #211: PS-Div-Q24 to Q27 built (Tasks Q4.10 to Q4.13), Codex three rounds plus a focused check on the NVS shape commit, blank-Yahoo-row fix, frozen at 039db486. Laptop dry run at da34177c (run date 2026-12-22): 178 load, 55 flagged, 42 kept with the fund recommendations; stocks and ETFs 77 load, 33 flagged. Rerun at 039db486 pending (only NVS and BHP should change); then the ready label; merge on Jeff's go.
- Follow-up QSE branch feat/lake-followups: stray Schwab rows before a year-long gap (NTSX, SCHA; Marshal tier 1). PS-Div-Q29 (payout listed on two dates: JNK, TIP, CWB, VGK) open. DB, LYG, BHP before 2015, ASML stay flagged (Marshal tier 1).
- Slow-test profiling: agent running, separate PR.
- #236 merged as 90a8d9a: test-suite speed-ups (PS-Div-Q23 follow-up), about 185 s of about 2,000 s; nightly narrowing reverted; shared-input guard; shuffled-order run green. Docker image test left as is (Marshal).
- 2026-12-23: #237 merged (6452471): the lake sync reads QSE's state file before and after QSE #196 (vouched_in_state, revision, adjusted_through, flagged, refused_bars, repaired_sessions), still an allow-list, dates only from _adjusted_through.json. #238 merged (82af4ce): `make deploy-backend` stops a gate-era backend while the live meta/lake.json lacks started_at/vouched_through (laptop sync before #221); today it refuses. Laptop PortfolioSight is at 1d101e5c; its update (to 6452471 or later) is the runbook's first step, before QSE's (QSE PR 222). Full suite of #238: 5 image-test errors from a docker build over 900 s under load; the file passed alone (258 s).
