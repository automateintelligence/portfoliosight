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

Repeated on 2026-12-28 on the same copies, the sync step only, with the take limit of 3 (#259) and
the withheld list of #242 (the eight plus IP): 1,093 taken, 106 moves (69 `seed+tiingo`, 37
`tiingo`), no symbol newly visible, exactly the eight no longer visible, IP still hidden, and one
alert (the TSP one below).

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

**Done 2026-12-28, 13:24 PST, at 0a61151:** 1,277 taken, 109 moves, 1,542 symbols visible before and
after, the TSP alert only. 8 of the 109 start later: USRT 2016-11-04 (was 2007-05-04), GSG, VDC, VDE
and VHT 2006-11-27 (were 2004 to 2006; the owner's yes, PS-Div-Q32, names these five), and FNDE,
FNDF and NOBL by one day. The steps stay here for a repeat and for the way back.

What changes for a user: the sync still takes a symbol only up to 3 sessions late (#259), so the
late stocks do not come back with this update. A symbol taken from the lake now stays served until
it is more than 10 sessions late, then it goes off the site; the old code gave it to Tiingo after 3.
The funds QSE vouches come from the lake (106 records moved on the 12-24 copies); Tiingo tails stop
being put on them. What does not change: the ready-made portfolios are built by the old nightly at
02:00 with its 3-session rule, so on a day QSE lags, a preset can show a stock greyed "...: not
used" while the same stock can be picked as available.
The 211 funds QSE does not vouch stay on Tiingo through the old nightly.

Independent of phase 1: main with #242 holds the same eight records, so phase 2 works whether
phase 1 was done, refused or never answered. #242 also holds IP, which is hidden today and stays
hidden. Any other symbol with a wrong price needs its own PR and the owner's yes.

The commit: main after #259 and #242 are merged; Marshal gives the SHA.
`git diff --stat 7a5028a <SHA> -- portfoliosight scripts data` shows exactly four files:
`data/universes/withheld.json` (#242), `data/universes/tiers.json` (#248), `scripts/sync_lake.py`
(#259) and `scripts/compare_with_tsp.py` (#256, not used by the sync). The other merges since then
(#249, #250, #251, #252, #255, #258) do not touch these folders. Anything else merged later is not
covered. If the commit changes, repeat step D on it.

Only the withheld list keeps a symbol hidden for good: one that is hidden because it is late is
taken, and shown, on the first day QSE vouches it within 3 sessions. ACONW came in that way on
2026-12-29, unchecked; it, ACAN, ACDSF and ACSAF are on the list since then.

The day comes from Marshal. QSE's 185 dates were checked on 2026-12-28 (condition met).

**Times (Pacific).** Run steps A to E on a weekday between 09:55 and 17:00, and start no real sync
(step E) after 17:00; if it is later, take the next day. The morning window polls every 10 minutes
until 09:50. The new code also has a window from 18:00 to 21:50; it runs only if the crontab has
the hours 18-21. Look first: `crontab -l | grep sync_lake.py` (the documented line is
`*/10 7-9 * * 1-5`). The old nightly on the server runs at 02:00 and the laptop backup at 05:30.

**Keys.** Run every Python script below as cron does, without the shell's own variables:
`env -i HOME="$HOME" LOGNAME="$LOGNAME" SHELL=/bin/sh PATH=/usr/bin:/bin <command>`. The scripts keep
an R2 key that the shell already has, and the owner's shell has other values than
`~/.secrets/portfoliosight.env`: `AccessDenied` on 2026-12-28. `scripts/r2_backup.sh` reads the
file itself and is not affected.

A. Record the way back: `git -C ~/programming/portfoliosight rev-parse HEAD`; then
   `scripts/r2_backup.sh` and
   `cp -r /mnt/d/portfoliosight-data /mnt/d/portfoliosight-data-before-update-$(date +%Y%m%d)`.
   The comparison tool is not in the older checkouts, so give it a checkout of its own, once:
   `git fetch github && git worktree add --detach ../portfoliosight-check github/main`. Then
   `.venv/bin/python ../portfoliosight-check/scripts/compare_backup.py /mnt/d/portfoliosight-data-before-update-<day>`
   must end with `equal: all N files`. If not, stop. A count and a total size are not enough: on
   2026-12-28 both were equal while 9 files, `meta/current.json` among them, held old content.
   (`cp -a` ends with status 1 on this drive, because it refuses file times.)
B. `git fetch github && git checkout --detach <SHA>`. `pyproject.toml` is unchanged since
   1d101e5c. The crontab line stays as it is.
C. Expected counts, read only, from the checkout:

   ```bash
   .venv/bin/python - ~/tft-quantile-forecaster/data/tft/raw/eodhd/datalake_us_core \
     /mnt/d/portfoliosight-data <<'EOF'
   import json, sys
   from collections import Counter
   from datetime import date
   from pathlib import Path
   from portfoliosight.data.calendar import session_back
   from portfoliosight.data.universe import is_tsp, load_tiers
   from portfoliosight.data.withheld import WITHHELD_FILE, load_withheld

   lake, store = (Path(a).expanduser() for a in sys.argv[1:3])
   info = load_tiers().info()
   vouched = json.loads((lake / "_adjusted_through.json").read_text())["symbols"]
   latest = date.fromisoformat(max(vouched.values()))
   floor, served = (session_back(latest, n).isoformat() for n in (3, 10))
   withheld = load_withheld(WITHHELD_FILE, set(info))

   def reason(s):
       if s in withheld: return "withheld"
       if info[s].note: return "data ended"
       if not (lake / "eod_history" / f"{s}.parquet").is_file(): return "not in the lake"
       if s not in vouched: return "not vouched"
       if vouched[s] < floor: return "behind"
       return "take"

   funds = [s for s in info if not is_tsp(s)]
   print("floor", floor, dict(Counter(map(reason, funds))))
   print("names", sorted((s, vouched[s]) for s in funds
                         if reason(s) == "take" and vouched[s] < "2026-12-21"))
   entries = json.loads((store / "meta" / "manifest.json").read_text())["symbols"]
   print("off the site", sorted(
       (s, e["last_date"], reason(s)) for s, e in entries.items()
       if s in funds and e["source"] == "lake" and e["status"] == "ok"
       and reason(s) not in ("take", "withheld")
       and min(e["last_date"] or "", e["adjusted_through"] or "") < served))
   EOF
   ```

   Its `take` count is E (1,094 on the 12-24 copies; the rehearsal took 1,093). `names` must be
   empty: it lists symbols last vouched before 2026-12-21, among them the 75 that QSE vouched late
   and that are not all checked (on the 12-24 copies it shows ACDSF, because the latest session there
   is 12-23). If it is not empty, stop. `off the site` lists the lake symbols the sync will take off the
   site for being more than 10 sessions late; send it to Marshal for the owner before step E.
D. Dry run: `.venv/bin/python scripts/sync_lake.py --dry-run --force`.

**Stop rule: stop, change nothing more, and check out laptop/withheld-eight if any holds:**

- `names` in step C is not empty;
- an `ALERT` line other than exactly this one, by content: "the TSP funds are behind ... the
  tsp.gov file does not reach it yet" (the day's TSP price is published in the evening);
- `taken` above E or below E - 5;
- any status other than `ok` in the `taken` line;
- `moves by old source` names a source other than `lake`, `seed`, `seed+tiingo`, `tiingo`;
- `moves` below 90 or above 130 (12-24 copies: 106 = seed+tiingo 69, tiingo 37), or more than 20
  `lake` moves (the lake run changed after the morning sync: run D again after the next window).

E. On Marshal's word, after the result of D: one real sync,
   `.venv/bin/python scripts/sync_lake.py --force`; same stop rule; it ends with
   `synced the lake run generated at ...`. From here the laptop also fetches the TSP funds.
F. Read `meta/migration.json`: `old_first_date` and `new_first_date` of every moved symbol. Report
   each one that starts later; a shorter history needs the owner's yes. Do the same after QSE's price
   load, when more funds move.
G. Next morning: in `meta/manifest.json`, GE, MSFT and PFE are `lake`; the 211 unvouched funds
   still `tiingo`/`seed+tiingo` with a date that moves.

Way back, the code: `git checkout laptop/withheld-eight` (not 1d101e5c: its list of 3 would release
six of the eight). Before step A that branch must hold the same `data/universes/withheld.json` as
main. Rehearsed 2026-12-24: nothing is deleted, the archive stays, 111 of the 114 lake funds stay on
the lake; the old sync releases what is more than 3 sessions behind (GE, MSFT and PFE among them)
and the old nightly gives those Tiingo tails, as today.

Way back, the whole store: only on Marshal's word, after the checkout above, outside a sync window
and not near 02:00 or 05:30. `<day>` is the date of the copy from step A.

```bash
mv /mnt/d/portfoliosight-data /mnt/d/portfoliosight-data-after-update
cp -r /mnt/d/portfoliosight-data-before-update-<day> /mnt/d/portfoliosight-data
scripts/r2_backup.sh --restore
```

Use `cp -r`, not a rename: `aws s3 sync` skips a file of the same size unless the local
one is newer, so files with their old times leave wrong records in the bucket with exit status 0.
Tried on 2026-12-28 against a local stand-in for the bucket (AWS CLI 2.40.3 and 1.44.87): the old way
left a price file and the manifest wrong, this way put all of them right. Not tried on the real
bucket or the laptop drive. The restore deletes nothing, so files added by the update stay.

Then compare the bucket with the copy, byte for byte, with the tool's own checkout from step A (this
branch does not have the tool):

```bash
.venv/bin/python ../portfoliosight-check/scripts/compare_backup.py --after-restore /mnt/d/portfoliosight-data-before-update-<day>
```

It must end with `equal: all N files`. Lines `only in the store` are files the update added.

## Phase 3: the site's server, later

**The server's commit since 2026-12-30, 21:18 PST:** 76660264915a8c2bf5829981bab3fc59e273b8aa, branch
`release/ks001-tsp-mix`: the commit it ran before (8e697426d5d138c640506bd4ab78935690e38cb3, 2026-11-15)
plus only the TSP example's starting mix (#292). It keeps the old price source, so none of the
conditions below was needed or met. Way back: `make deploy-backend SHA=8e697426d5d138c640506bd4ab78935690e38cb3`.
Keep the branch on GitHub until phase 3: the server fetches its commit from there. main holds the same
mix, so phase 3 keeps the example.

Not before all of these:

1. QSE's load has landed and vouches the funds it is expected to (181 of the 211 per QSE Step 2's
   corrected forecast of 2026-12-24, `~/inventory/qse-load-dry-run-review-2026-12-24/`).
2. Each fund below has an answer: corrected, replaced in its preset, or shown as unavailable.
   After the deploy the server fetches no prices, so an unanswered fund drops off the site 10
   sessions later.
3. `make deploy-backend` refuses while any served fund would stop being refreshed (#247).
4. The KS-001 build hold is cleared and no KnowledgeSight deploy runs.
5. Each hidden symbol that the new nightly would show has an answer. It recalculates every status
   with the 10-session rule (`portfoliosight/jobs/nightly.py:206`). On the catalog of 2026-12-28 it
   would show ACMB, CBSH, EWZ and WRB, which are hidden today. IP, ACAN, ACDSF, ACONW and ACSAF
   stay hidden by the withheld list. Compare again on the day.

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
