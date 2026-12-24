# Runbook: laptop sync and site update on one afternoon (2026-12-24)

Owner decision: PS-Div-Q30 (both steps or neither). Governing plan:
`docs/plans/2026-11-17-single-price-source-plan.md`; spec
`docs/specs/2026-11-16-single-price-source-design.md` (sections 6 and 7.1). Nothing here starts
before the owner's yes and Marshal's message naming the day. Building on KS-001 also waits for
Marshal's word that the AWS key step is done or skipped and no KnowledgeSight deploy is running.

## Why

The laptop's lake sync runs 1d101e5c (2026-11-26) and the server's nightly runs code from before
#221. Both treat prices more than 3 sessions old as out of date. On 2026-12-24 the 02:00 nightly
marked 185 lake stocks stale (QSE vouches them only to 2026-12-17), and the 07:13 sync released
them to `seed`. The old nightly then fetches Tiingo tails for released stocks (AABVF, ABCFF and
ABDXF were released on 12-23 and were `seed+tiingo`/ok on 12-24). The old sync never takes a tier 1
or 2 symbol back from a provider, so GE, MSFT and PFE (preset `research2003`) would stay on
Tiingo. Main takes from the lake everything it vouches within 10 sessions, archives each record
it replaces, and its nightly fetches nothing.

## The commit

Both the laptop and KS-001 move to one commit: the squash merge of #242 on main, directly on
7a5028a. Check it before starting:

```bash
git fetch github && git log --oneline 7a5028a..<SHA>   # exactly one line: #242
```

Anything merged after that commit is not covered by the owner's yes.

## Before the day: what the site update starts

QSE vouches 107 of the 318 tier 1 and 2 funds Tiingo keeps today. The other 211 are not in
`_adjusted_through.json` at all, among them 15 preset funds: DBJP, EDV, IWD, LTPZ, PCY, TIP, VB,
VBIAX, VBR, VGSTX, VIPSX, VNQ, VOE, VTV, VWOB. Main's sync does not take them, and main's nightly
fetches nothing, so after step D they keep their last Tiingo date and drop out of the site 10
sessions later, unless QSE's load vouches them first. Counted from the 12-24 manifest and vouched
file in `~/inventory/qse-held-dates-2026-12-24/`.

## Time

A weekday, after the laptop's morning window has synced that day's lake run (after 09:50 PT) and
before 18:00 PT, and well before the server's 02:00 nightly. B to D happen the same afternoon. If
D cannot happen that day, do not do C: the new sync beside the old nightly re-marks the 4-to-10-
session symbols stale at 02:00, and both sides fetch TSP prices.

## A. Record the way back

1. The commit KS-001 runs now (read only):
   `ssh "$PS_KS001_SSH_HOST" 'cat ~/portfoliosight/deploy/.env; git -C ~/portfoliosight rev-parse HEAD'`
   The deploy writes `GIT_SHA=<sha>` there (`scripts/deploy_ks001.sh`); note both lines.
2. The laptop's commit: `git -C ~/programming/portfoliosight rev-parse HEAD` (expected 1d101e5c).
3. Back up the store: `scripts/r2_backup.sh`, then
   `cp -a /mnt/d/portfoliosight-data /mnt/d/portfoliosight-data-before-update-$(date +%Y%m%d)`
   (the 05:30 backup mirrors with `--delete`, so the copy is what survives).

## B. Laptop: update and dry run

1. In `~/programming/portfoliosight`: `git status` is clean, then
   `git fetch github && git checkout --detach <SHA>`. `pyproject.toml` is unchanged since
   1d101e5c; the `.venv` needs nothing. The crontab line stays as it is.
2. Expected counts for that day's lake (read only):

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

   Call its `take` count E. On the 12-24 files with #242's withheld list: E = 1,288, withheld
   11, behind 65, not vouched or not in the lake 307, data ended 1.
3. Dry run: `.venv/bin/python scripts/sync_lake.py --dry-run --force`.

**Stop rule. Stop, change nothing more, and check out the commit from A2 if any of these hold:**

- any line starting `ALERT`;
- `taken` is above E or below E - 5 (today the old sync lost 3 to "not in the lake" and
  "unusable prices"; more than 5 means something new);
- `status` in the `taken` line holds anything but `ok`;
- `moves by old source` names a source other than `lake`, `seed`, `seed+tiingo` or `tiingo`;
- `moves` is outside 250 to 400, or its `lake` share is above 20. On the 12-24 files it is
  about 300: 189 `seed`, 74 `seed+tiingo`, 38 `tiingo`. Tiingo tails written on later nights
  move symbols from `seed` to `seed+tiingo`; they change neither `taken` nor the total. Stocks
  released on later nights add to `seed`, QSE dates that move (expected 12-28) take some away;
  both stay inside the range. A `lake` move means the lake run changed after the morning sync;
  more than 20 means stop and run B again after the next window has synced.

## C. Laptop: one real sync

`.venv/bin/python scripts/sync_lake.py --force`. The same stop rule applies to its counts; it
must end with `synced the lake run generated at ...` and a `tsp:` line that is not an `ALERT`.
From here the TSP funds come from the laptop (tsp.gov).

## D. Site: deploy the same commit

From a checkout at `<SHA>` with `~/.secrets/portfoliosight.env` sourced by the Makefile:
`make deploy-backend SHA=<SHA>`. `check-lake-gate` passes only after C. The script builds the
image while the old container keeps serving, replaces the API container once and waits for the
health check (`scripts/deploy_ks001.sh`). How long the API is down while the container is
replaced has not been measured. The next 02:00 nightly runs the new image.

## E. Next morning

The 02:00 generation is published (the nightly's log, or `/api/health`), and GE, MSFT and PFE are
`ok` in `meta/manifest.json`.

## Way back

- **Site:** `make deploy-backend SHA=<the commit from A1>`.
- **Laptop:** `git checkout --detach 1d101e5c` (or the commit from A2).
- **Store:** nothing is deleted. Every replaced record stays at
  `archive/prices/{SYMBOL}.{old source}.parquet`, but no tool copies them back. A full return
  is: move `/mnt/d/portfoliosight-data` aside, rename the copy from A3 to it, run
  `scripts/r2_backup.sh --restore` (it never deletes). Untested. The old code then treats the
  funds as it did before. Stopping at B is the clean way out.
