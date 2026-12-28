# Runbook: laptop lake sync update, then the site's server later (2026-12-24)

Governing plan: `docs/plans/2026-11-17-single-price-source-plan.md`; spec
`docs/specs/2026-11-16-single-price-source-design.md` (sections 6 and 7.1). Three phases, each on
the owner's own yes, relayed by Marshal with the day. Nothing here runs before that.

## Where things stand

- The laptop's lake sync runs 1d101e5c (2026-11-26). The server's nightly runs code between
  c870a84 (2026-11-11: engine 0.3.0, builds research2003) and 954b1bd^ (before #215: it rewrites
  the withheld reason to "no data"). Both use a 3-session rule. The old sync releases a symbol
  more than 3 sessions behind to `seed`; the old nightly then gives it a Tiingo tail and serves
  it again, also when QSE stopped vouching it for a fault. The old sync never takes a tier 1 or 2
  symbol back from Tiingo (GE, MSFT and PFE risk staying there).
- The old sync reads only `generated_at` and `symbols` of `_adjusted_through.json`; QSE's newer
  files do not stop it.
- Hidden for being more than 3 sessions behind, per the laptop's sync log: usually 70 to 85
  symbols a day since late October, 92 on 11-03, 99 on 12-11, 261 on 12-24. More than 10
  sessions behind, on the four days QSE has copies for: 58, 61, 64, 67.

## The rehearsal (done 2026-12-24)

All of phase 2 and the way back, run on copies of the live store (08:40 PST) and the laptop lake
(after the 12-24 morning run), with no credential reachable, against both ends of the server's
range: `~/inventory/ps-rehearsal-2026-12-24/` on the devbox (PASS.md written first, RESULT.md,
driver.py, per-step snapshots). Result: pass, with one alert the written condition did not list
(VFSVX, below). The two server ends behaved identically. Untested: real Tiingo answers and budget,
the live tsp.gov answer, the exact server commit, the KS-001 container, alert delivery.

## Phase 1: the eight wrong records off the site (old code, one data file)

Branch `laptop/withheld-eight` (bf41202) = 1d101e5c + #242's `data/universes/withheld.json`.

1. On the laptop, in `~/programming/portfoliosight`: `git status` clean, then
   `git fetch github && git checkout laptop/withheld-eight`.
2. The next poll in a sync window holds AACS, AAMCF, AARTY, CHRW, ENS, HUN, HYD and KR:
   unavailable, "price error under repair; no data since {good_through}" (the old nightly
   rewrites the reason to "no data"; they stay unavailable). Nothing else changes (rehearsed).
3. Way back: `git checkout --detach 1d101e5c`. KR, ENS, HUN, CHRW, AARTY and HYD return from the
   lake; AACS and AAMCF stay unserved until the old nightly gives them a Tiingo tail, which brings
   back their wrong history.

## Phase 2: the laptop moves to main; the server stays as it is

What changes for a user: stocks QSE vouches within 10 sessions come back in the symbol list and in
mixes a user builds (12 to 23 more symbols than today on a normal day, 195 on 12-24); the 107
funds QSE vouches come from the lake; Tiingo tails stop being put on records QSE flagged or
released. What does not change: the ready-made portfolios are built by the old nightly at 02:00
with its 3-session rule, so on a day QSE lags, a preset shows a stock greyed "...: not used"
while the same stock can be picked as available (rehearsed: research2003 with GE, MSFT, PFE).
The 211 funds QSE does not vouch stay on Tiingo through the old nightly.

Independent of phase 1: main with #242 holds the same eight records, so phase 2 works whether
phase 1 was done, refused or never answered. On 2026-12-27 #242 gained 23 more symbols (20 of them
served that day; the table is in the PR). Phase 2 takes those off the site too. The rehearsal ran
without them; step C reads the list, so E is lower by those of them QSE vouches that day.

The commit: main at 7a5028a, plus #249, #251, #252 and one handoff note (they change only `web/`,
`docs/` and `tests/test_smoke_scripts.py`), plus two squash merges, #242 (the withheld list) and #248
(VFSVX's note), plus this runbook. `git diff --stat 7a5028a <SHA> -- portfoliosight scripts data`
shows exactly `data/universes/withheld.json` and `data/universes/tiers.json`. If #248 is not
merged, the commit is #242's merge alone and the VFSVX alert below is expected. Anything else
merged later is not covered. If the commit changes after the rehearsal, repeat only step D on it.

The day comes from Marshal: a weekday after the morning sync, never Monday 12-28 before QSE's
185 dates have been checked; the steps run after 09:50 PT and before 18:00 PT.

A. Record the way back: `git -C ~/programming/portfoliosight rev-parse HEAD`; then
   `scripts/r2_backup.sh` and
   `cp -a /mnt/d/portfoliosight-data /mnt/d/portfoliosight-data-before-update-$(date +%Y%m%d)`.
B. `git fetch github && git checkout --detach <SHA>`. `pyproject.toml` is unchanged since
   1d101e5c. The crontab line stays as it is.
C. Expected counts, read only, from the checkout:

   ```bash
   .venv/bin/python - ~/tft-quantile-forecaster/data/tft/raw/eodhd/datalake_us_core <<'EOF'
   import json, sys
   from collections import Counter
   from datetime import date
   from pathlib import Path
   from portfoliosight.data.calendar import session_back
   from portfoliosight.data.universe import is_tsp, load_tiers
   from portfoliosight.data.withheld import WITHHELD_FILE, load_withheld

   lake = Path(sys.argv[1]).expanduser()
   info = load_tiers().info()
   vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
   floor = session_back(date.fromisoformat(max(vouched.values())), 10).isoformat()
   withheld = load_withheld(WITHHELD_FILE, set(info))

   def reason(s):
       if s in withheld: return "withheld"
       if info[s].note: return "data ended"
       if not (lake / "eod_history" / f"{s}.parquet").is_file(): return "not in the lake"
       if s not in vouched: return "not vouched"
       if vouched[s] < floor: return "behind"
       return "take"

   print("floor", floor, dict(Counter(reason(s) for s in info if not is_tsp(s))))
   EOF
   ```

   Its `take` count is E (1,288 on the 12-24 lake; the rehearsal took 1,287).
D. Dry run: `.venv/bin/python scripts/sync_lake.py --dry-run --force`.

**Stop rule: stop, change nothing more, and check out laptop/withheld-eight if any holds:**

- an `ALERT` line other than exactly these two, by content: "the TSP funds are behind ... the
  tsp.gov file does not reach it yet" (the day's TSP price is published in the evening), and,
  only while #248 is not in the commit, "1 tier 1 or 2 fund(s) 5 or more sessions late ...:
  VFSVX" with VFSVX as its only name. Any other alert, or that alert naming anything else,
  stops;
- `taken` above E or below E - 5;
- any status other than `ok` in the `taken` line;
- `moves by old source` names a source other than `lake`, `seed`, `seed+tiingo`, `tiingo`;
- `moves` outside 250 to 400 (12-24: 300 = seed 189, seed+tiingo 74, tiingo 37), or more than
  20 `lake` moves (the lake run changed after the morning sync: run D again after the next
  window). Tiingo tails written on later nights only shift moves from `seed` to `seed+tiingo`.

E. One real sync: `.venv/bin/python scripts/sync_lake.py --force`; same stop rule; it ends with
   `synced the lake run generated at ...`. From here the laptop also fetches the TSP funds.
F. Next morning: in `meta/manifest.json`, GE, MSFT and PFE are `lake`; the 211 unvouched funds
   still `tiingo`/`seed+tiingo` with a date that moves.

Way back: `git checkout laptop/withheld-eight` (not 1d101e5c: its list of 3 would release six of
the eight). Its list must first be made equal to main's `data/universes/withheld.json`: with the
list of 11 it would put the 23 symbols added on 2026-12-27 back on the site. Rehearsed: nothing is deleted, the archive stays, 111 of the 114 lake funds stay on
the lake; the old sync releases what is more than 3 sessions behind (GE, MSFT and PFE among them)
and the old nightly gives those Tiingo tails, as today. A full store return (move the mirror
aside, rename the A copy to it, `scripts/r2_backup.sh --restore`) is untested.

## Phase 3: the site's server, later

Not before all of these:

1. QSE's load has landed and vouches the funds it is expected to (181 of the 211 per QSE Step 2's
   corrected forecast of 2026-12-24, `~/inventory/qse-load-dry-run-review-2026-12-24/`).
2. Each fund below has an answer: corrected, replaced in its preset, or shown as unavailable.
   After the deploy the server fetches no prices, so an unanswered fund drops off the site 10
   sessions later.
3. `make deploy-backend` refuses while any served fund would stop being refreshed (#247).
4. The KS-001 build hold is cleared and no KnowledgeSight deploy runs.

Funds QSE does not expect to vouch, or not yet (2026-12-24):

| Fund | Tier | Kind | Preset | QSE | Why |
|---|---|---|---|---|---|
| DBJP | 1 | ETF | guide2017 | not expected | small gaps in its first years |
| EDV | 1 | ETF | guide2017 | not expected | days before Yahoo's first row, held by no source |
| TIP | 1 | ETF | guide2017 | not expected | Yahoo lists one dividend twice (PS-Div-Q29) |
| ACWI | 2 | ETF | - | not expected | small gaps in its first years |
| AWSHX | 2 | mutual fund | - | not expected | Yahoo payout wrong |
| BCOIX | 2 | mutual fund | - | not expected | a fault in QSE's own check (likeliest to come later) |
| CWB | 2 | ETF | - | not expected | a fault in QSE's own check (likeliest to come later) |
| EFV | 2 | ETF | - | not expected | in the lake, held by a dividend conflict |
| FDKVX | 2 | mutual fund | - | not expected | days before Yahoo's first row |
| FIENX | 2 | mutual fund | - | not expected | on neither load list (converted to an ETF) |
| FTBFX | 2 | mutual fund | - | not expected | Yahoo payout wrong |
| IGOV | 2 | ETF | - | not expected | small gaps in its first years |
| JNK | 2 | ETF | - | not expected | Yahoo lists one dividend twice |
| MWTRX | 2 | mutual fund | - | not expected | bad price or too many unconfirmed days |
| NTSX | 2 | ETF | - | not expected | days before Yahoo's first row |
| QQQ | 2 | ETF | - | not expected | in the lake, held by a dividend conflict |
| SCHA | 2 | ETF | - | not expected | days before Yahoo's first row |
| SPTS | 2 | ETF | - | not expected | bad price or too many unconfirmed days |
| VFH | 2 | ETF | - | not expected | small gaps in its first years |
| VFSVX | 2 | mutual fund | - | not expected | Yahoo has no such fund (no data since 2019) |
| VGK | 2 | ETF | - | not expected | a fault in QSE's own check (likeliest to come later) |
| VGLT | 2 | ETF | - | not expected | small gaps in its first years |
| VMBS | 2 | ETF | - | not expected | small gaps in its first years |
| VNQI | 2 | ETF | - | not expected | small gaps in its first years |
| VSVNX | 2 | mutual fund | - | not expected | bad price or too many unconfirmed days |
| VWUSX | 2 | mutual fund | - | not expected | Yahoo payout wrong |
| DODFX | 2 | mutual fund | - | later | Yahoo has not listed the December payout yet |
| VEXAX | 2 | mutual fund | - | later | same |
| VFIAX | 2 | mutual fund | - | later | same |
| VGSLX | 2 | mutual fund | - | later | same |

Then, on one afternoon, the laptop already on main: read the server's current commit
(`ssh "$PS_KS001_SSH_HOST" 'cat ~/portfoliosight/deploy/.env; git -C ~/portfoliosight rev-parse HEAD'`,
read only; the deploy writes `GIT_SHA=<sha>` there), then `make deploy-backend SHA=<SHA>`. The
image builds while the old container serves; the API container is replaced once (down time not
measured). Way back: `make deploy-backend SHA=<the commit read before>`.
