# PortfolioSight deployment runbook (KS-001 and Cloudflare)

Spec: `docs/specs/2026-10-13-portfoliosight-demo-design.md` §9.5. Each step below records what
was run, the result with secrets removed, and the date. A step that is not done says so.

Conventions used in every command here:

- Settings and secrets come from the laptop env file: `set -a; . ~/.secrets/portfoliosight.env; set +a`.
- No secret value is written in this file. Where a rule or a command holds the gate secret,
  this file shows `<PS_GATE_SECRET>`.
- The server is named only by the setting `PS_KS001_SSH_HOST`.

## Status on 2026-10-13

Done: steps 1, 2, 3, 4, 6, the Worker part of step 7, the timer and the cron line of step 8, and
the first generation (`2026-10-12-0.1.0`, both presets, twelve tensors, served from R2).

> **Status 2026-10-15:** steps 5 and 8 below are done. The owner added the `api.portfoliosight.ai` route to the `contabo-backend` tunnel in the dashboard on 2026-10-13, and remounted `/mnt/d` with uid/gid (fstab line added). Verified 2026-10-15: `/api/health` on the site answers 200, and a custom menu (AAPL, MSFT, BND, VNQ, 5y) built through the site in about 10 s; `scripts/r2_backup.sh` exits 0 and the DoD-28 restore dry run uploads nothing. The entries below are kept as the record of the attempts.

Not done, each waiting on the owner (issue #86, details under "Remaining"):

- Step 5: `api.portfoliosight.ai` is not routed. The tunnel takes its ingress from Cloudflare
  (remotely managed), not from the file on the host, and the project's API token may not read or
  change tunnels. Until the hostname is added there, `/api/health` and `POST /api/tensors`
  answer 530 on the site; presets, symbols and tensors are read from R2 and work.
- Step 8, backup: the mirror on `/mnt/d` is populated, but the drive as mounted does not let the
  laptop account set file times, so every backup run exits 2 and a restore dry-run lists every
  file.
- Step 7: evidence that the sender alias accepts mail.

## Step 1. R2 bucket

Done 2026-10-13. The bucket `portfoliosight-data` exists (created 2026-10-13 through the
Cloudflare API). After the owner replaced the two R2 keys:

```
PS_STORE=r2 PS_R2_BUCKET=portfoliosight-data python -m portfoliosight.data.store --verify
```

answered `head_bucket ok`, `put ok`, `get ok`, `delete ok`, `list ok` and exit 0. The bucket held
one object then, `meta/provider_limits.json` (Starter, 45 per hour, 900 per day, 450 symbols per
month, `method: probe`, `measured_on: 2026-10-13`), copied from the laptop's local store. The
probe was not run again.

## Step 2. Seed from the laptop

Done 2026-10-13. The lake was only read.

```
python scripts/seed_r2_from_lake.py --adjusted-through 2026-03-27 --dry-run
python scripts/seed_r2_from_lake.py --adjusted-through 2026-03-27
```

- Dry run: 1,405 symbols checked, 1,400 to seed, 5 not seedable, 0 with `adj_close != close`
  after 2026-03-27; latest adjustment in the lake 2026-03-27. Nothing written.
- Real run: "seeded 1400 symbols (0 already in the store with the same size, 0 left to the
  provider's record)", in 6 min 50 s.
- `meta/manifest.json` then listed 1,400 symbols with `source: seed`, `status: pending`.

## Step 3. Data licensing decision

Owner decision 2026-10-13: Tiingo data under personal use for development and testing; commercial license before public opening (§9.6).

The site stays in private preview (`PS_PRIVATE_PREVIEW="1"`) until the owner buys the
commercial license. The provider tier and limits are still measured and recorded under
"Measured".

## Step 4. KS-001: clone, secrets, deploy, catch-up, first generation

Done 2026-10-13, except the lower tiers of the catch-up, which the nightly is walking.

Host before anything was changed: nine containers of other services, all healthy; 11.2 GB of
memory available; 44 GB of disk free; port 8010 free; no PortfolioSight directory, secrets file,
volume or timer.

Clone and secrets:

```
ssh "$PS_KS001_SSH_HOST" 'git clone -o github <repository> ~/portfoliosight'
scripts/ks001_secrets.sh       # "copied to the host: TIINGO_API_KEY CLOUDFLARE_ACCOUNT_ID
                               #  CLOUDFLARE_R2_ACCESS_KEY_ID CLOUDFLARE_R2_SECRET_ACCESS_KEY PS_GATE_SECRET"
```

The file on the host has those five keys and mode 600. No other file there was touched.

Deploy. The first attempt, `scripts/deploy_ks001.sh 503bf76…`, built the image but the
container restarted in a loop with `PermissionError: /app/portfoliosight/__init__.py`. Cause:
the host account's umask is 007, so the checkout's files are closed to others, `COPY` kept those
modes, and the image's `app` user could not read the code. The container was stopped
(`docker compose -f deploy/docker-compose.yml stop api`); no other service was affected. Fixed
in the image (pull request #84: the Dockerfile sets the modes itself, with a test), then:

```
scripts/deploy_ks001.sh fe38a7a122b3c706f9416ee838e775d964030e75
# portfoliosight fe38a7a… is healthy on <host>
```

Host after the deploy:

- `portfoliosight-api`: image `portfoliosight:fe38a7a…`, healthy, `127.0.0.1:8010->8000`,
  2 CPUs, 1536 MB memory limit, 256 MB reservation, restart `unless-stopped`, user `app`, one
  mount (the volume `portfoliosight_ps-cache` at `/app/cache`, 4 MB in use), 225 to 330 MB of
  memory in use.
- The nine other containers: same names, images and ports as before, all healthy, none restarted.
- 12.5 GB of memory available; 42 GB of disk free. The 2 GB are the image (940 MB), its build
  cache (830 MB) and the checkout (7 MB); the image of the failed attempt was removed. No price
  data is on the host.

Catch-up, tier 1 first. It was run from the laptop with the same env file (spec §5.4 allows
either), because the host had no working image until pull request #84 merged:

```
PS_STORE=r2 python -m portfoliosight.data.download --mode catch-up --tiers 1
PS_STORE=r2 python -m portfoliosight.data.download --mode catch-up --symbols EFA
PS_STORE=r2 python -m portfoliosight.data.download --mode catch-up --tiers 1      # names
PS_STORE=r2 python -m portfoliosight.data.download --mode catch-up --symbols EFA  # its name
```

- 48 Tiingo requests, all inside the ledger (45 in the UTC hour 18:00, then the names pass slept
  to 19:00 and spent 3): 39 for tier 1 (7 seeded tails, 16 full histories with their meta), 1 for
  the EFA tail, 8 names. 24 unique symbols.
- Tier 1 after it: the 16 TSP funds `ok` (through 2026-10-09, the last price tsp.gov had;
  2026-10-12 was a federal holiday), 22 funds `ok` through 2026-10-12, FIENX `stale` with the
  reason "converted to an ETF; no data since 2024-10-30" (by design). No `ok` symbol is named by
  its ticker.
- EFA (tier 2; it replaces FIENX in the default menu on a branch not merged yet): `ok` through
  2026-10-12, named.
- The log output of these four runs was lost: the laptop's disk was full at that moment. The
  results above are read from `meta/manifest.json` and `meta/budget.json`.

First generation. The nightly was started once by hand, through systemd so that only one can
run (the timer of step 8 was installed first):

```
ssh "$PS_KS001_SSH_HOST" 'sudo systemctl start --no-block portfoliosight-nightly.service'
```

- Started about 12:03 PDT; "published generation 2026-10-12-0.1.0" at 19:04:26 UTC.
  `meta/current.json` points at it; `tensors/2026-10-12-0.1.0/` holds 12 objects.
- `GET /api/presets` with the header: 200, `x-ps-source: r2`, `guide2017` (23 funds, FIENX
  excluded in the tensors) and `tsp` (5 funds), six lookbacks each, all `ready`.
- `GET /api/symbols` with the header: 200, 39 symbols, `tiers_served: [1, 2]`.

Where the catch-up stands, and what happens next:

- Before publishing, the run refreshed tier 1 (one request, FIENX; the other funds were
  current). After publishing it walks tier 2 (`income` first), then the tier 3 slice, at 45
  requests an hour. About 655 requests were left at that point (61 seeded tier 2 tails, 232
  tier 2 symbols with no record at 2 requests each, 130 tier 3 tails): about 14.5 hours, so
  until about 02:40 PDT on 2026-10-14. It will have used 447 of the 450 unique symbols of the
  month.
- `meta/status.json` is written when the run ends; until then `/v1/health` has no nightly
  status. The catalog is rewritten after each group, so `/api/symbols` grows in three steps.
- Do not start a second nightly or downloader while this one runs: each rewrites the whole
  catalog from its own copy. `systemctl is-active portfoliosight-nightly.service` answers
  `activating` while it runs.
- The timer's fire at 02:00 on 2026-10-14 falls inside this run, and systemd does not start a
  unit that is still running: that night's generation (`2026-10-13-0.1.0`) is not built by the
  timer. Start the service once by hand after the run has ended, or the timer builds
  `2026-10-14-0.1.0` at 02:00 on 2026-10-15.
- From then on a nightly run fetches about 447 symbols and takes about ten hours on Starter, so
  `meta/status.json` shows the day's run finished only around noon Pacific.
- Names: a symbol the nightly fetches in full (no record yet) gets its name with it, but a tail
  refresh is one request and no name. So the seeded symbols of tier 2 (61) and of the tier 3
  slice (130) are listed under their ticker until one more pass is run by hand (191 requests,
  about four and a half hours at 45 an hour, no new unique symbol), on the host:
  `docker compose -f deploy/docker-compose.yml run --rm --no-deps nightly python -m portfoliosight.data.download --mode catch-up --tiers 2,3`.
  Only when no nightly is running (`systemctl is-active portfoliosight-nightly.service` answers
  `inactive`), and started early enough to end before the next 02:00; if it cannot, stop the
  timer for that night (`sudo systemctl stop portfoliosight-nightly.timer`, and `start` it again
  afterwards). Check afterwards that no `ok` symbol in `meta/manifest.json` has `name` equal to
  its id.
- Run the nightly right after every deploy that changes the engine version: until a generation
  for the new version is published, custom builds answer `engine_version_mismatch`. A preset
  whose fund list changes is built with the next generation, not into a published one.

## Step 5. Tunnel ingress and DNS

Not done: the hostname cannot be routed with what the run may use. Attempted 2026-10-13.

(a) Baseline, from the laptop: every hostname in the host's ingress file and its HTTPS status,
saved under `~/.local/state/portfoliosight/`. This is "the loop of (a)" wherever this file asks
for it again; run it before and after a change and `diff` the two `ingress-baseline-*` files.

```
state="$HOME/.local/state/portfoliosight"; mkdir -p "$state"; stamp="$(date -u +%Y%m%dT%H%M%SZ)"
ssh "$PS_KS001_SSH_HOST" "sed -n 's/^[[:space:]-]*hostname:[[:space:]]*//p' /etc/cloudflared/config.yml" \
  | tr -d '"'"'" | sed 's/[[:space:]]*#.*$//' | grep -v '^api\.portfoliosight\.ai$' > "$state/ingress-hosts-$stamp.txt"
while read -r h; do
  printf '%s %s\n' "$h" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$(printf '%s://%s/' https "$h")")"
done < "$state/ingress-hosts-$stamp.txt" | tee "$state/ingress-baseline-$stamp.txt"
```

The file named three hostnames of other services: two answered over HTTPS (200 and 404); the
third gives no HTTPS answer at all (`000`: TLS handshake failure at Cloudflare's edge; it
answers 301 over plain HTTP), before and after.

(b) The reviewed script, on the host, with `PS_INGRESS_ALLOW_UNREACHABLE=1` for that third name:

```
before: <first> answers 200
before: <second> answers 404
before: <third> gives no HTTP answer; left out of the check
Validating rules from /etc/cloudflared/config.yml.new.<suffix>
OK
after: <first> answers 200
after: <second> answers 404
installed the rule for api.portfoliosight.ai; backup: /etc/cloudflared/config.yml.bak-20261013T184823Z
```

`cloudflared tunnel --config <candidate> ingress validate` is accepted by cloudflared 2026.1.2.
The loop of (a), run again from the laptop, gave the same three results as the baseline.

(c) `scripts/cloudflare_dns.py ensure-cname …` created the proxied record
(`created_this_attempt: true`).

(d) Failed: with the header `https://api.portfoliosight.ai/v1/health` answered 404 with an empty
body, and no request reached the container. Without the header it answered 403 (the edge rule).

Cause: cloudflared's running configuration (its `/config` endpoint on the host) is version 17,
received from Cloudflare, and lists only the three older hostnames. The tunnel is managed
remotely; the ingress list in the file on the host is not used. The Cloudflare API answers
"Not authorized" to this project's token for the tunnel and its configuration.

State left:

- The DNS record was removed again (`cloudflare_dns.py rollback-cname --result …`: "deleted
  record …"). The zone holds the two Worker records only.
- The rule stays in the host's file. It has no effect while the tunnel is managed remotely, and
  taking it out would have meant a second restart of a tunnel that other services use. To take
  it out later, first make sure nobody else has changed the file since:
  `diff /etc/cloudflared/config.yml.bak-20261013T184823Z /etc/cloudflared/config.yml` on the
  host must show the two added lines and nothing else. Only then, in `~/portfoliosight` there:
  `bash scripts/cloudflared_ingress.sh rollback /etc/cloudflared/config.yml.bak-20261013T184823Z`.
  It puts the whole backup back and restarts cloudflared without further checks, so run the
  loop of (a) from the laptop before and after and compare. If the diff shows anything else, do
  not use the backup: take the two lines out by hand in a copy, validate the copy with
  `cloudflared tunnel --config <copy> ingress validate`, and install it the same way.
- cloudflared is active; the other hostnames answer as in the baseline.

The owner's step is under "Remaining".

## Step 6. WAF rules and rate-limiting rule

Done 2026-10-13, from the laptop, through the API.

The gate secret was generated first, on the laptop only (48 hex characters, appended to the
laptop env file; nothing was sent to KS-001):

```
scripts/ks001_secrets.sh --ensure-gate-secret
```

State before: the zone had no DNS record and no custom or rate-limiting ruleset.

```
set -a; . ~/.secrets/portfoliosight.env; set +a
python scripts/cloudflare_rules.py --dry-run     # three rules to create, secret shown as [redacted]
python scripts/cloudflare_rules.py --apply       # three rules created
python scripts/cloudflare_rules.py --apply       # second run: three times "unchanged"
```

Rules now on the zone `portfoliosight.ai` (and nothing else was written):

| Phase | Rule | Action | Expression |
|---|---|---|---|
| `http_request_firewall_custom` | `ps-challenge-site` | Managed Challenge | `(http.host in {"portfoliosight.ai" "www.portfoliosight.ai"}) and not any(http.request.headers["x-ps-gate"][*] == "<PS_GATE_SECRET>")` |
| `http_request_firewall_custom` | `ps-block-api-direct` | Block | `(http.host eq "api.portfoliosight.ai") and not any(http.request.headers["x-ps-gate"][*] == "<PS_GATE_SECRET>")` |
| `http_ratelimit` | `ps-tensor-post` | Block | `(http.request.uri.path eq "/api/tensors")`, 20 requests per 10 s per IP (`ip.src`, `cf.colo.id`), blocked for 10 s |

Since 2026-12-30 `ps-challenge-site` leaves out the public pages (`PUBLIC_PAGES` in
`scripts/cloudflare_rules.py`).

Checked 2026-10-13 with `curl` from the laptop (browser-like user agent, no cookies):

- `GET /` without the header: 403, `cf-mitigated: challenge`, Cloudflare's challenge page, no
  `x-ps-source` (the Worker was not reached). The same for `GET /api/presets`.
- `GET /` with a wrong `x-ps-gate` value: 403, `cf-mitigated: challenge`.

If the gate secret is ever changed: change it in the laptop env file, run
`python scripts/cloudflare_rules.py --apply` (the two WAF rules are updated in place), set the
Worker secret again (step 7), copy the secrets to KS-001 again ("Changing the four keys on KS-001") and
recreate the API container so that it reads the new file
(`docker compose -f deploy/docker-compose.yml up -d --force-recreate api` on the host; a plain
restart keeps the old value). Until all four hold the same value the page gets no data.

Not checked yet (they need the API host of step 5): the block on `api.portfoliosight.ai` with a
routed origin behind it, and the application's own limiter seeing the visitor's address.

## Step 7. Worker deploy

Worker part done 2026-10-13, from `web/` on the laptop. State before: the account had no
Worker named `portfoliosight` and no custom domain in this zone.

```
set -a; . ~/.secrets/portfoliosight.env; set +a
npm run build
npx wrangler deploy --dry-run        # bindings as in wrangler.jsonc
npx wrangler deploy                  # creates the Worker and both custom domains
for name in PS_GATE_SECRET MAILCHANNELS_API_KEY MAILCHANNELS_DKIM_PRIVATE_KEY; do
  printf '%s' "${!name}" | npx wrangler secret put "$name"    # the value goes on stdin only
done
```

The Worker was deployed before its secrets on purpose: `wrangler secret put` on a Worker that
does not exist yet creates a draft outside the reviewed configuration. In the minute between,
the site answered nobody (the edge challenges a request without the header, and the Worker
refuses every request while it has no secret).

What exists now:

- Worker `portfoliosight`, compatibility date 2026-09-01, `workers_dev: false`,
  `preview_urls: false`.
- Custom domains `portfoliosight.ai` and `www.portfoliosight.ai` (wrangler created the two
  proxied records; the zone holds no other record).
- Bindings: `DATA` → R2 bucket `portfoliosight-data`; `SHARE_LIMITER` → Durable Object class
  `ShareLimiter` (namespace `portfoliosight_ShareLimiter`, SQLite-backed, migration `v1`);
  `ASSETS`; vars `API_ORIGIN`, `SHARE_FROM`, `SHARE_REPLY_TO`, `SHARE_CAP_IP_MINUTE`,
  `SHARE_CAP_IP_DAY`, `SHARE_CAP_GLOBAL_DAY`, and `PS_PRIVATE_PREVIEW` = `"1"`.
- Secrets (names only): `PS_GATE_SECRET`, `MAILCHANNELS_API_KEY`,
  `MAILCHANNELS_DKIM_PRIVATE_KEY`. The mail key is the real one, not the `test` no-op.

Rollback: `npx wrangler rollback` from `web/`.

Checked 2026-10-13 with `curl` from the laptop and the Cloudflare API:

| Check | Result |
|---|---|
| `GET /` with the header | 200, `text/html`, title "PortfolioSight", no private-preview text, no `cf-mitigated` |
| `GET /api/presets` with the header | 503 `{"error":{"code":"unavailable",…}}` with `x-ps-preview: 1`: the Worker runs, preview is on, and the bucket has no generation yet |
| `GET /api/symbols` with the header | 503 `unavailable`, for the same reason |
| `GET https://www.portfoliosight.ai/?u=tsp` with the header | 301 to `https://portfoliosight.ai/?u=tsp` |
| Worker setting `PS_PRIVATE_PREVIEW` (API) | `"1"` |
| `workers.dev` for the script (API) | `enabled: false`, `previews_enabled: false` |
| `GET` on the account's `portfoliosight.<subdomain>.workers.dev` | 404, with and without the header |
| Durable Object namespace (API) | `portfoliosight_ShareLimiter`, class `ShareLimiter`, `use_sqlite: true` |
| `POST /api/share`, site origin, recipient `not an address` | 400 `invalid_recipient` |
| `POST /api/share`, site origin, two addresses in `to` | 400 `invalid_recipient` |
| `POST /api/share` without the site origin | 403 `forbidden_origin` |

No email was sent. Limits of these checks, stated plainly:

- The share validators answer before the limiter is asked, so the three share requests above
  never reached the `ShareLimiter` object. Its migration is applied and its namespace exists,
  but its SQL has still not run on real storage. The first valid share (the Phase 7 share test,
  one message to `PS_SHARE_TEST_RECIPIENT`) is the first real run.
- The preview page itself (403 with "PortfolioSight is in private preview") cannot be seen from
  outside without the header while the edge challenge stands in front of it; the evidence that
  preview is on is the Worker setting and the `x-ps-preview: 1` header.
- A real browser passing the Managed Challenge is the owner's check H-PS-01 (Phase 7).

With data (2026-10-13, after step 4): `GET /api/presets` and `GET /api/symbols` with the header
answer 200 with `x-ps-source: r2` and `x-ps-preview: 1`. `GET /api/health` answers 530 (Cloudflare
error 1016) until step 5 is done.

Mail alias: not shown. A `RCPT TO` probe from the laptop (no message sent) was refused by the
domain's mail host for the laptop's own address ("JunkMail rejected") before the recipient was
looked at, so it says nothing about the alias. Owner item: create
`portfoliosight@automateintelligence.ai` as an alias on the mail host, or confirm it exists.

## Step 8. Nightly timer, backup and cron

Timer: done 2026-10-13.

```
scripts/deploy_ks001.sh --install-timer fe38a7a122b3c706f9416ee838e775d964030e75
```

- `portfoliosight-nightly.timer`: `enabled`, `OnCalendar=*-*-* 02:00:00` host time
  (America/Los_Angeles), `Persistent=yes`; next fire 2026-10-14 02:00 PDT.
- `portfoliosight-nightly.service`: `Type=oneshot`, the host account as `User`, working
  directory the checkout, `ExecStart=/usr/bin/docker compose -f deploy/docker-compose.yml run --rm --no-deps nightly`.
  The job's container has the same 2 CPU and 1536 MB limits.
- First run by hand: see step 4. Its log is `docker logs` of the `portfoliosight-nightly-run-…`
  container while it runs (the host account cannot read the system journal).

Laptop backup: installed and run 2026-10-13; it mirrors, but it does not end clean on this drive.

- `aws` on the laptop is AWS CLI 1.44, installed in one pyenv Python version only; the pyenv
  shim on `PATH` could not run it ("pyenv: aws: command not found"), in a shell or under cron.
  One link makes both find it, with no change to the script, which already appends
  `~/.local/bin` to `PATH`: `ln -s ~/.pyenv/versions/3.12.8/bin/aws ~/.local/bin/aws`. To undo,
  remove the link. The spec names AWS CLI v2; v1.44 runs the same `s3 sync` against R2.
- Durable copy and the path the cron line names:

```
install -D -m 755 scripts/r2_backup.sh "$HOME/.local/share/portfoliosight/bin/r2_backup.sh"
mkdir -p "$HOME/programming/portfoliosight/scripts"
ln -s "$HOME/.local/share/portfoliosight/bin/r2_backup.sh" "$HOME/programming/portfoliosight/scripts/r2_backup.sh"
```

  `git status` in the main checkout shows `scripts/` untracked until the run branch is merged
  there; the merge then brings the real file of the same content (remove the link first).
- The exact scheduled command, once, under a minimal environment
  (`env -i HOME=… LOGNAME=… SHELL=/bin/sh PATH=/usr/bin:/bin /bin/sh -c "…r2_backup.sh >> …r2_backup.log 2>&1"`):
  `/mnt/d/portfoliosight-data/` now holds `meta/` and `prices/` (1,432 price files, 1,436 objects,
  150 MB), every one downloaded. Exit status 2, not 0.
- Why 2: `/mnt/d` is mounted so that every file belongs to root, and the laptop account may not
  set a file's time there. `aws s3 sync` downloads each object, cannot set its time, prints
  "unable to update the last modified time" for it and exits 2. Three consequences, all seen:
  the script exits 2 on every run (the status it also uses for "D: not mounted"); because the
  local files look newer than the bucket's, the next run downloads everything again (the second
  run did: 147 MB); and a restore dry-run lists all 1,436 files as uploads, where a faithful
  mirror lists none. The mirror's content is correct; its file times are not.
- Codex was consulted (read-only): no change inside `r2_backup.sh` can fix this within its
  contract (one `aws s3 sync`, its exit status trusted), and the script was left as specified.
  The owner's step is under "Remaining".
- Cron: `scripts/install_backup_cron.sh` added one line and changed no other
  (`crontab -l | grep -c r2_backup.sh` → 1):
  `30 5 * * * $HOME/programming/portfoliosight/scripts/r2_backup.sh >> $HOME/.local/state/portfoliosight/r2_backup.log 2>&1`.
  The crontab as it was before is kept in `~/.local/state/portfoliosight/crontab-before-20261013.txt`.
  Until the drive is fixed the 05:30 run downloads the whole bucket each night (150 MB now,
  about 300 MB when the catch-up is complete) and adds about 1 MB of progress lines to the log.

Laptop lake sync (spec §5.4, added 2026-10-15). Order: deploy the backend image that knows
`meta/lake.json` first (an older nightly ignores it, fetches lake symbols and writes the manifest
without them), then install the cron. `scripts/install_sync_lake_cron.sh` adds one
line and changes no other (`crontab -l | grep -c sync_lake.py` → 1):

```
*/10 7-9 * * 1-5 $HOME/programming/portfoliosight/.venv/bin/python $HOME/programming/portfoliosight/scripts/sync_lake.py >> $HOME/.local/state/portfoliosight/sync_lake.log 2>&1
```

Weekdays every 10 minutes from 07:00 to 09:50 PT (the laptop's clock is America/Los_Angeles).
Each poll waits until QSE's 06:45 run has rewritten `_adjusted_through.json`, syncs that run once,
then does nothing until the next run. A run still missing at 09:50 writes a line starting
`ALERT sync_lake` to `~/.local/state/portfoliosight/sync_lake.log` and exits 1:
`grep ALERT ~/.local/state/portfoliosight/sync_lake.log`. It runs from the main checkout and its
`.venv`, so `git pull` there brings changes to it. Manual run of the lake run there is:
`.venv/bin/python scripts/sync_lake.py --force` (`--dry-run` to see the counts only).

## Second attempt on 2026-10-13 (22:30 UTC): tunnel route and backup drive

Both owner steps of issue #86 were tried again from the laptop. Neither is done; nothing was
changed at Cloudflare, on the host, or on the drive.

Tunnel route (step 5), after the owner added "Zero Trust Write" to the project's API token:

- `GET /accounts/{account}/cfd_tunnel` now answers 200, with an empty list (`total_count: 0`,
  the same with `is_deleted=true`). The token sees one account, the one in `CLOUDFLARE_ACCOUNT_ID`.
- `GET /accounts/{account}/cfd_tunnel/222b8001-009a-47b2-8a31-3ea624ce32ca` and
  `GET …/cfd_tunnel/222b8001-009a-47b2-8a31-3ea624ce32ca/configurations` answer 401,
  `{"code": 1001, "message": "Not authorized"}`.
- Reading: the token may list tunnels in the project's account and that account holds none, so
  the tunnel on KS-001 most likely belongs to another Cloudflare account. Not confirmed: that
  would take the tunnel's own credentials, which the run does not read. If it is so, no
  permission on this token can reach it; the hostname has to be added in the account that owns
  the tunnel (dashboard path under "Remaining", item 1), or a token of that account is needed.
  If the tunnel is in the project's account after all, the permission Cloudflare's API
  reference names for these calls is one of `Cloudflare One Connector: cloudflared Write`,
  `Cloudflare One Connectors Write` or `Cloudflare Tunnel Write` (Account level).
- Stopped there: no configuration was read, so none was written, and no DNS record was created.
  `api.portfoliosight.ai` does not resolve; `/api/health` on the site answers 530 with the header.
  The two error bodies are kept in `~/.local/state/portfoliosight/` (`tunnel-list-…`,
  `tunnel-config-GET-401-…`, mode 600).

Backup drive (step 8):

- `/mnt/d` is a 9p drvfs mount without `uid`/`gid` (every file shows root, mode 777), and it is
  mounted twice, one mount on top of the other. `/mnt/c` carries `uid=1000;gid=1000` and no
  `metadata`. Measured on a scratch file on each drive: a file's time can be set on `C:` and
  not on `D:` ("Operation not permitted"). So the owner options alone are enough; `metadata` is
  not needed, and `D:` would then behave as `C:` does today.
- `/etc/wsl.conf` has no `[automount]` section and `/etc/fstab` is empty. No process of the
  laptop account held a file open under `/mnt/d` when checked. Two cron jobs of another project
  write there: every 15 minutes, and at 05:00.
- Not changed: mounting needs root, and `sudo` asks for a password in this session. The owner's
  commands, to run in a WSL shell just after a quarter-hour job has ended (for example at :03)
  and not near 05:00 or 05:30:

```
cd ~
sudo umount /mnt/d && sudo umount /mnt/d            # twice: the mount is stacked; "target is busy" means stop and retry later, do not force
sudo mount -t drvfs D: /mnt/d -o uid=$(id -u),gid=$(id -g)
mount | grep -c ' /mnt/d '                          # 1
f=/mnt/d/portfoliosight-data/.time-check; touch "$f" && touch -d 2026-01-01 "$f" && echo "times can be set"; rm -f "$f"
```

  This lasts until WSL restarts or the drive is plugged in again. To keep it across a WSL
  restart, one line in `/etc/fstab` (used at start when the drive is present; after a re-plug
  the `mount` line above is needed again):

```
D: /mnt/d drvfs uid=<the account's uid>,gid=<its gid> 0 0
```

  Then the three commands of "Remaining", item 2 (align the times once, run the backup, restore
  dry run). `r2_backup.sh` has no dry-run mode of its own; the dry run is the `aws s3 sync
  --dryrun` line there.

Gate, same hour: A-PS-55 red (2 of 4: `api.portfoliosight.ai` does not resolve), A-PS-67 red
(2 of 3, same cause), A-PS-58 red (the backup exits 2 on this drive, so the mirror and
restore-dry-run legs fail, and the crontab leg counts the conductor's two lines as well).

## Admin mode: menus of up to 100 funds (2026-10-15)

Owner decision 2026-10-15: 30 funds a menu for the public, 100 in admin mode (engines spec §6.2,
demo spec §6 "Menu limit by access tier"). Admin mode is a browser cookie made from the Worker
secret `PS_ADMIN_SECRET`, its own value (never `PS_GATE_SECRET`'s). Only the Worker holds it: the
API trusts `x-ps-tier: admin` beside the gate secret, so KS-001 needs nothing new. That makes
`PS_GATE_SECRET` the API's tier anchor too: whoever holds it (until step 9 it was also the `?k=`
preview key) can call `api.portfoliosight.ai` directly with `x-ps-gate` and `x-ps-tier: admin` and get the
admin limit. (Since the access levels, 2026-12-29, a person can also get 100 funds by login
address, without this secret and without the list of requested tickers: "Tester login" step 4d.)
Keep the preview key owner-only; if a `?k=` link was ever shared, rotate the gate
secret (step 6, "If the gate secret is ever changed"), and give the Worker and the API a
separate origin secret before a paid tier depends on this. The limits are
the Worker vars `PS_MENU_MAX_PUBLIC` / `PS_MENU_MAX_ADMIN` and the API settings of the same names
(defaults 30 and 100; keep the two places equal if either changes).

Done 2026-10-15 from the laptop: the secret was generated once (32 random bytes as 64 hex
characters, appended to the laptop env file as one `PS_ADMIN_SECRET=` line, never printed) and
set on the Worker from the file on stdin:

```
f=~/.secrets/portfoliosight.env
grep -q '^PS_ADMIN_SECRET=' "$f" || printf 'PS_ADMIN_SECRET=%s\n' "$(openssl rand -hex 32)" >> "$f"
cd web && (set -a; . "$f"; set +a; printf '%s' "$PS_ADMIN_SECRET" | npx wrangler secret put PS_ADMIN_SECRET)
```

**Turn admin mode on** (once per browser; the cookie lasts 180 days): read the value of
`PS_ADMIN_SECRET` in `~/.secrets/portfoliosight.env` and open

    https://portfoliosight.ai/?admin=<PS_ADMIN_SECRET>

The site redirects to the same page without the parameter and sets the `ps_admin` cookie
(HttpOnly, Secure, SameSite=Strict). Settings then shows an "Admin" tag and the funds list says
"Up to 100 funds." With the tester login on, sign in first, then open the admin link. (Before
step 9 the preview link came first, or both at once:
`?k=<PS_GATE_SECRET>&admin=<PS_ADMIN_SECRET>`; after step 9 `?k=` opens nothing.) A wrong value
is ignored with no message. The typed address, with the secret, stays in that browser's history; clear it there if
the browser is shared, and it also passes through Cloudflare's request logs for the zone:
rotation (below), not clearing history, is the remedy if the value may have been seen.
**Turn it off**: `https://portfoliosight.ai/?admin=off`.

**Rotate the secret** (voids every admin cookie at once): replace the line and set the Worker
secret again, then open the admin link with the new value.

```
f=~/.secrets/portfoliosight.env
sed -i '/^PS_ADMIN_SECRET=/d' "$f" && printf 'PS_ADMIN_SECRET=%s\n' "$(openssl rand -hex 32)" >> "$f"
cd web && (set -a; . "$f"; set +a; printf '%s' "$PS_ADMIN_SECRET" | npx wrangler secret put PS_ADMIN_SECRET)
```

Check, with the gate header and a cookie jar (the value is read from the file, never typed):
`GET /api/tier` without the cookie answers `{"tier":"public","menu_max":30}`; after
`GET /?admin=$PS_ADMIN_SECRET` with `-c jar`, `GET /api/tier` with `-b jar` answers
`{"tier":"admin","menu_max":100}`; a request with a forged `x-ps-tier: admin` header and no
cookie answers public.

Checked live 2026-10-15 after `make deploy-backend` (image `5a085ff`) and `make deploy-frontend`
(Worker version `44efa895-6fc4-4dc4-b757-497c27d0b449`), with the gate header:

| Check | Result |
|---|---|
| `GET /api/tier`, no cookie | `{"tier":"public","menu_max":30}` |
| the same with a forged `x-ps-tier: admin` (and with a forged `ps_admin` cookie) | public, 30 |
| `GET /?u=tsp&admin=<secret>` | 302 to `/?u=tsp`, `ps_admin` cookie set |
| `GET /api/tier` with that cookie | `{"tier":"admin","menu_max":100}` |
| `GET /?admin=<wrong>` | 302 to `/`, no cookie |
| `GET /?admin=off` | 302, `ps_admin=; …; Max-Age=0` |
| `POST /api/tensors`, 31 funds and lookback `4y` (refused before any build) | public and forged header: `funds` "at most 30" and `lookback`; admin cookie: `lookback` only |

## Changing the four keys on KS-001

`scripts/ks001_secrets.sh` changes only `CLOUDFLARE_ACCOUNT_ID`, the two R2 keys and `PS_GATE_SECRET` in the
server's `~/.secrets/portfoliosight.env`; the other settings there stay as they are. Not used yet in this form
(2026-12-30). The first use needs the owner's own yes. Use a checkout of current main: older copies of the script
replace the whole file.

1. Check, read only: `scripts/ks001_secrets.sh --check-host`. It says that the file would be accepted, or the
   number of the refused line. Refused: stop. A person looks at that line on the server.
2. Copy the file beside itself (mode 600), under a name with the date and time. The command stops when that name
   exists already, so it never overwrites an older copy. Write the name down:

   ```
   ssh "$PS_KS001_SSH_HOST" 'cd ~/.secrets && umask 077 && set -C && cat portfoliosight.env > portfoliosight.env.before-YYYYMMDD-HHMM'
   ```
3. The owner's yes, then `scripts/ks001_secrets.sh`.
4. Recreate the API container so that it reads the new file (command in step 6 above), and check `/api/health`.

Way back: put the copy in place, then recreate the container again.

```
ssh "$PS_KS001_SSH_HOST" 'cd ~/.secrets && umask 077 && set -C && cat portfoliosight.env.before-YYYYMMDD-HHMM > .portfoliosight.env.back && mv .portfoliosight.env.back portfoliosight.env'
```

When the new file works, delete the copy: it holds secrets.

## Rollback points

The nightly never prunes a generation named in `meta/pinned.json` (`{"generations": [...]}`), so each rollback point below keeps its data. Remove a generation from that file once its rollback point is retired.

### `dashboard-bootstrap-2026-10-15`: before the simulation engines

The dashboard with bootstrap ranges (engine 0.2.0), tagged before any GARCH or copula code.

- Commit: `4a17431c6a9a8c466057af3e741d1bef2fc8963a` (tag `dashboard-bootstrap-2026-10-15`)
- KS-001 image: `portfoliosight:4a17431c6a9a8c466057af3e741d1bef2fc8963a`, id `sha256:7a2e5446ca378faaae56087ddd3ded70f9b1db7b247f99511e8a68072b21cf04`
- Worker version: `6a9a30c7-19c0-4a9c-987f-03c9fa365280`
- Generation: `2026-10-14-0.2.0` (pinned)

To roll back, run all three from the main checkout, in this order (the page may show errors for the minute between them):

```bash
make deploy-backend SHA=4a17431c6a9a8c466057af3e741d1bef2fc8963a
set -a; . ~/.secrets/portfoliosight.env; set +a
.venv/bin/python -c "from datetime import UTC, datetime; from portfoliosight.data import store as s; s.put_json(s.store_from_env(), 'meta/current.json', {'generation': '2026-10-14-0.2.0', 'published_at': datetime.now(UTC).isoformat()})"
(cd web && npx wrangler rollback 6a9a30c7-19c0-4a9c-987f-03c9fa365280)
```

The rolled-back nightly builds engine 0.2.0 generations again, so the next night publishes a current one and the pointer moves on by itself.

### Simulation engines 0.3.0: prepared store rollout

The store increment is reviewed in PR #182. API, UI, final validation and owner release review
remain prerequisites for deploying Phase 1. Replay and ENB remain the defaults. The steps here
record the intended rollout and recovery procedure; retain the bootstrap rollback point above.

- Build settings are `PS_ENGINES=replay,garch` for presets and, by default,
  `PS_ENGINES_CUSTOM=replay,garch` for custom menus. Both settings must include `replay`;
  unknown engine IDs are refused. Copula is not enabled by this increment.
- A generation's preset engine policy is immutable. Resume an interrupted nightly with the
  same normalized `PS_ENGINES` policy recorded in `meta/{G}/generation.json`. A changed policy
  raises `engine_policy_mismatch` before refresh, further builds or pointer publication.
- Models live at `models/{G}/{shape_sha256[:16]}/garch.json` and `pool.npy`, shared by matching
  included fund sets across lookbacks and caps. JSON records the full shape identity and log
  return/splice provenance. A ready model requires valid JSON and its matching pool; an
  unavailable model stores JSON without a pool. Matching partial uploads can resume. Conflicting
  occupied paths raise `artifact_conflict`; malformed or legacy provenance can raise
  `artifact_invalid`, including on a warm cache. Resolve the generation conflict;
  preserve existing artifacts rather than replacing them in place.
- Nightly discovery and pruning include `models/` alongside `meta/` and `tensors/`.
  Generations named in `meta/pinned.json` retain all three. Publication waits for all twelve
  preset/lookback tensors. Before an authorized rollout, retain the pinned
  `2026-10-14-0.2.0` bootstrap generation and record the candidate image, Worker version and
  generation. Roll back using all three commands above; model retention is part of keeping
  the rollback generation usable.
- From the reviewed candidate checkout, run `scripts/build_presets.py` with its own `.venv`,
  `--store-dir /mnt/d/portfoliosight-data`, an explicit complete `--asof` snapshot,
  `--presets guide2017,tsp`, `--lookbacks 1y,2y,3y,5y,10y,ew`, and `--engines replay,garch`.
  Direct `--out` to a fresh directory under `runs/dry-0.3.0/`; existing nonempty output is
  refused. The CLI reads the mirror and writes only its isolated output. Retain exit status,
  build JSON lines, engine/fallback/outlier findings and before/after source digests.

The October 18 local preflight selected the complete October 16 snapshot because the mirror's
current pointer named a generation with missing metadata. It left that inconsistency intact.
All twelve builds were ready, with two fits and ten reuses; the source digest matched exactly
before and after. Named fallbacks and outliers remain disclosed in the evidence. Receipts live
under the store checkout's `runs/dry-0.3.0/phase122-20261018/evidence/`. These local timings do
not establish KS-001 performance acceptance or authorize generation publication.

## Measured

- Provider tier and limits: Tiingo Starter; 45 requests per hour, 900 per day, 450 unique symbols
  per month in force (probe on 2026-10-13: the 51st meta request within two minutes answered 429).
- 23-fund build on KS-001, measured at the origin on 2026-10-13: 7.2 s from POST to the first 200, grid 48 × 32.
  Fresh key by the override `max = 0.24` on the first fund, queue idle, default preset's 23
  funds, lookback `5y`; the tensor holds 22 funds and excludes FIENX, and reports 3.4 for its
  own build time. A second fresh key (`max = 0.2399`) took 6.8 from POST to the first 200.
  "At the origin" means `POST /v1/tensors` and the polling `GET` were sent inside the API
  container to its own port, because the site cannot reach the origin until step 5 is done.
  Measure once more through `https://portfoliosight.ai/api/tensors` after step 5 and add the
  number here.
- Grid in effect: NX = 48, NY = 32. The fallback was not needed and was not applied.
- Builds on worker processes, 2026-10-15, image `7661840` (PR #103), `api` at `cpus: "4"`
  (`cpu.max` `400000 100000`, so 4 workers; host load average 3.5 to 4.8). Through the API at
  the origin, custom 23-fund portfolios (the default preset's funds, `max = 0.2` and then `0.21` on
  VTI, `5y`): the first build after the deploy 8.4 s `build_seconds` (this includes starting the
  fork server and its 4 workers, about 4 s); the second 3.2 s, and 8.2 s from POST to the
  first 200. With `scripts/bench_build.py` run inside the API container: a 23-fund synthetic
  menu 10.6 s on 1 worker (first build of the process) and 3.9 s on 4; a 100-fund portfolio 87.2 s on
  1 worker and 31.4 s on 4. The container peaked at 566 MiB of its 1536 MiB during the 100-fund
  build and holds about 530 MiB with the API's pool started.
- Six-lookback preset build time (target: three minutes): `guide2017` 15.8 and `tsp` 7.5, in
  seconds, as the sum of the six tensors' own `build_seconds` in generation `2026-10-12-0.1.0`.
  The whole first nightly, refresh included, published 68 seconds after it started.
  `meta/status.json.preset_build_seconds` exists only when that run has ended; compare then.

## Remaining

Owner steps (issue #86). Every block assumes the repository root and
`set -a; . ~/.secrets/portfoliosight.env; set +a`.

### 1. Route `api.portfoliosight.ai` through the tunnel (step 5)

Done 2026-10-13 by the owner (dashboard); verified 2026-10-15. See the status note at the top.

Either of:

- Cloudflare dashboard → Zero Trust → Networks → Tunnels → the tunnel
  `222b8001-009a-47b2-8a31-3ea624ce32ca` → Public Hostname → Add: subdomain `api`, domain
  `portfoliosight.ai`, service `HTTP`, URL `localhost:8010`. The dashboard creates the proxied
  DNS record itself (none exists now, which it requires). Leave the tunnel's other public
  hostnames as they are.
- Or add `Account › Cloudflare Tunnel › Edit` to the project's API token. No script for the
  tunnel's configuration exists yet (`scripts/cloudflare_dns.py` only manages the DNS record):
  the run would first write and review one that reads the configuration, adds this one rule
  above the catch-all, writes it back with every other rule untouched and keeps the previous
  version for a rollback, and then create the record with
  `python scripts/cloudflare_dns.py ensure-cname --name api.portfoliosight.ai --target 222b8001-009a-47b2-8a31-3ea624ce32ca.cfargotunnel.com --proxied`,
  keeping its JSON line for `rollback-cname`.

Nothing has to be restarted on the host. Run the loop of step 5 (a) before and after, and
compare: the other hostnames must answer as before. Then check:

```
printf 'x-ps-gate: %s\n' "$PS_GATE_SECRET" | curl -sS -o /dev/null -w '%{http_code}\n' -H @- "$(printf '%s://api.portfoliosight.ai/v1/health' https)"   # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$(printf '%s://api.portfoliosight.ai/v1/health' https)"                                                    # 403, Cloudflare's block page
printf 'x-ps-gate: %s\n' "$PS_GATE_SECRET" | curl -sS -o /dev/null -w '%{http_code}\n' -H @- "$(printf '%s://portfoliosight.ai/api/health' https)"       # 200
```

and, with the origin reachable:

- 25 `POST /api/tensors` in 10 s: at least one 429 without `x-ps-source`; 25 `GET`s: none.
- `CF-Connecting-IP` through the Worker: six `POST /api/tensors` from the laptop within a minute;
  the sixth answers the application's own 429 with `x-ps-source: origin`, and from a second
  network the count starts again. If every visitor shares one address, fix the Worker's
  forwarding before going further.
- The benchmark through the site (see "Measured").
- The gate tests A-PS-55, A-PS-57, A-PS-60, A-PS-67, A-PS-68.

### 2. Let the laptop account set file times on the backup drive (step 8)

What is needed: the laptop account can set the time of a file under
`/mnt/d/portfoliosight-data`. How `D:` is mounted now: `mount | grep /mnt/d` and
`ls -ln /mnt/d/portfoliosight-data` (every file shows uid 0). One way is to mount the drive
with the account as owner, for example in `/etc/wsl.conf`:

```
[automount]
options = "metadata,uid=<the account's uid>,gid=<its gid>"
```

followed by `wsl --shutdown` from Windows. This changes how every Windows drive is mounted,
other projects' backups included, so it is the owner's decision and was not done by the run.
With `metadata`, a file that already carries Linux ownership keeps it, so look at the listing
again afterwards. The check, on a file of its own:

```
f=/mnt/d/portfoliosight-data/.time-check; touch "$f" && touch -d 2026-01-01 "$f" && echo "times can be set"; rm -f "$f"
```

Then bring the mirror's times in line once and run the backup as scheduled:

```
endpoint="$(printf '%s://%s.r2.cloudflarestorage.com' https "$CLOUDFLARE_ACCOUNT_ID")"
r2() { AWS_ACCESS_KEY_ID="$CLOUDFLARE_R2_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$CLOUDFLARE_R2_SECRET_ACCESS_KEY" AWS_DEFAULT_REGION=auto aws s3 sync --endpoint-url "$endpoint" "$@"; }
r2 s3://portfoliosight-data /mnt/d/portfoliosight-data --delete --exact-timestamps
"$HOME/programming/portfoliosight/scripts/r2_backup.sh"; echo $?      # 0
r2 /mnt/d/portfoliosight-data s3://portfoliosight-data --dryrun       # prints no upload
```

The last line is the restore check, a dry run. `r2_backup.sh --restore` itself is only ever run
after the bucket is confirmed lost.

A-PS-58 also counts the crontab lines that name the project and wants exactly one: while the
conductor's own two lines for this repository are in the crontab it reads red for that reason
alone, and turns green when the run has ended and they are gone.

### 3. Mail alias (step 7)

Create `portfoliosight@automateintelligence.ai` as an alias on the mail host, or confirm that
the host accepts mail for it, and note it under step 7.

### 4. Redeploy the Worker

The deployed Worker answers 404 to `HEAD` on a stored tensor (`GET` is fine); A-PS-57 asks for
`HEAD` on the twelve preset tensors. Fixed on the run branch (`web/worker/index.ts`, with
tests), not deployed yet: the Worker is redeployed once, from the run branch head, together
with the default-menu change that is still on its own branch. From `web/`:
`npm run build && npx wrangler deploy`, then with the header
`curl -sI …/api/tensors/<generation>/<hash>/5y` answers 200 with `x-ps-source: r2`.

### 5. After the first nightly has ended

- Read `meta/status.json` (`finished`, `errors`, `refreshed_per_tier`, `preset_build_seconds`)
  and note the result under step 4.
- If the 02:00 fire of 2026-10-14 was skipped (step 4), start the service once by hand
  (`sudo systemctl start --no-block portfoliosight-nightly.service`) and wait until it has ended.
- Then, with no nightly running, the names pass for tiers 2 and 3 (step 4).
- A-PS-57 turns green on a day when the generation is the day's, the run has ended without an
  error and `/api/health` answers: on Starter, from about noon Pacific.

## Tester login (spec 2026-11-15)

**Written 2026-11-28, brought to the owner's answers 2026-12-09. Nothing below has been done
yet.** Spec: `docs/specs/2026-11-15-portfoliosight-otp-login-design.md` (sections 4, 7, 11);
plan: `docs/plans/2026-11-15-portfoliosight-otp-login-plan.md` (PR C, task 3.1; PR F, the
script). The owner's answers of 2026-12-09 (spec section 11): Cloudflare Access with One-time
PIN (1a), domains and individual addresses (2y), a one-month session (3a), a service token for
the smoke tests (4y), the secret `?admin=` link kept (5a), and a script that creates and updates
the Access app and its policies (6b, `scripts/cloudflare_access.py`, spec 4.12). Two steps stay
in the dashboard and say why: the One-time PIN check (step 1) and the service token (step 3).

The owner's trigger for the other design: "until we get close to the cap and then we must write
our own, and probably include passcodes." The cap is the Zero Trust Free plan's 50 users, shared
with SecuritySight. "Seat count check" below is how it is watched.

The dashboard paths and labels below were read from Cloudflare's docs on 2026-11-28:
`developers.cloudflare.com/cloudflare-one/identity/one-time-pin/`,
`.../applications/configure-apps/self-hosted-public-app/`, `.../policies/access/`,
`.../policies/access/policy-management/`, `.../identity/users/session-management/`,
`.../identity/service-tokens/`, `.../identity/authorization-cookie/validating-json/`,
`.../identity/authorization-cookie/application-token/`, `.../applications/app-launcher/`,
`.../team-and-resources/users/seat-management/`, `.../insights/logs/audit-logs/`, and
`developers.cloudflare.com/fundamentals/api/reference/permissions/`. Cloudflare renames menus;
if a label is not where this says, search the Zero Trust sidebar for the word, and correct this
file. "Not confirmed from the docs" at the end lists what could not be checked.

Conventions, as in the rest of this file: `<team>` is the Zero Trust team name, `<domain>` an
allowed email domain, `<address>` an invited address, `<aud>` the app's audience tag. None of
the real values is written here, in a commit, in a PR or in the e2e output (spec 4.10, demo plan
run rule 4). Settings and secrets come from `set -a; . ~/.secrets/portfoliosight.env; set +a`.

### The one-hostname rule (the 2026-08-05 lockout)

Recorded at `~/programming/securitysight/deploy/onboard.sh:370-376` and `:104-118`. An Access
application created on `barkerstorage.pages.dev` became the governing app for
`barkerstorage.securitysight.ai`, because both were hostnames of the same Pages project. The
enforced policy was the wrong app's internal-only rule. Every user was locked out of a live
security system for 33 hours. The failure was silent: Access sends no one-time PIN to an address
the governing policy does not permit, the login page still says "A code has been emailed to
you", and nothing is written to the Access log because the attempt never becomes a decision.
Deleting the extra app restored the right one at once. Four wrong hypotheses were tried before
the `kid` query parameter of the login redirect (readback check 5 below) named the app that was
actually enforcing.

For PortfolioSight that means:

- Exactly one Access application, on `portfoliosight.ai/login`, `/api` and `/admin`, no wildcard
  (until 2026-12-30 on the whole hostname; see "The public pages" below).
- Never one on `www.portfoliosight.ai` (a Worker 301 to the apex, no content), never on
  `api.portfoliosight.ai` (the tunnel hostname the Worker fetches with `x-ps-gate`; an app there
  would answer the Worker's own upstream requests with a login redirect and the page would get
  no data), never on a `workers.dev` host (`workers_dev: false` anyway), never a second
  hostname added to the same app.
- Do not turn on "Protect with Access" on the `api.portfoliosight.ai` public hostname of the
  `contabo-backend` tunnel (step 5 above) for the same reason.
- When an address that is on the list gets no code, the first check is readback 5, not the
  policy: which app is enforcing.

### The public pages

The landing page `/`, the pricing page `/pricing` and its form are open to everyone
(docs/specs/2026-12-29-portfoliosight-pricing-page-design.md, sections 4 and 8). Cloudflare's login covers
`/login`, `/api` and `/admin`; the Worker guards the rest. The owner's list of requests is
`https://portfoliosight.ai/admin/requests`. To put the login in front of every page again, or to open
the public pages again:

```
set -a; . ~/.secrets/portfoliosight.env; set +a
python scripts/cloudflare_access.py --apply --whole-site   # everything behind the login
python scripts/cloudflare_access.py --apply                # the public pages open
scripts/smoke_preview.sh                                   # what is open and what is not
```

### The sign-in with a mailed code

For everyone who sent the form, and for the testers (docs/specs/2026-12-30-portfoliosight-free-login-design.md).
The switch is `PS_FREE_LOGIN` in `web/wrangler.jsonc`: "on", or "off" and Sign In leads to Cloudflare's
login again; `make deploy-frontend` after a change. The owner signs in at `/login` for the admin pages.

- End one person's access: Delete in `https://portfoliosight.ai/admin/requests`. A tester's line in the
  address files goes too, then `python scripts/cloudflare_access.py --apply`.
- No code arrives: the person looks in the spam folder and asks again. The Worker's log says "sign-in: mail
  service answered ..." or "sign-in: today's mail limit is reached" (200 codes a day for everyone together,
  200 more for browsers that signed in before).
- Before the first "on": `python scripts/cloudflare_access.py --apply` (writes the testers' list to the
  Worker) and `python scripts/cloudflare_rules.py --apply` (the tensor limit on both addresses).

### Step 1. Readiness (owner, dashboard, no change to the site)

Spec 7 step 1. Nothing on the site changes.

1. Seats. Zero Trust home ("Cloudflare One overview") shows the seats consumed and the seats
   remaining. One seat per person who has ever authenticated, across SecuritySight's facility
   apps and this one; a service token takes no seat. The Free plan allows 50 and blocks the 51st
   at login (`docs/reviews/2026-12-05-portfoliosight-tester-login-decisions.md`, gap 1). Confirm
   the remaining seats cover the testers you mean to invite (spec 4.1: a few dozen), and apply
   the "Seat count check" below. Removing a user who has stopped testing frees the seat: Zero
   Trust > Team & Resources > Users, tick the user, Action > Remove users.
2. One-time PIN. Zero Trust > Integrations > Identity providers. Under "Your identity
   providers", One-time PIN must be listed (it is, for SecuritySight). If not: Add new identity
   provider > One-time PIN; its only setting is an optional redirect URL, left empty. This stays
   a dashboard step, not the script's: it is done once per team and is already done; the API
   path (`POST .../access/identity_providers`, type `onetimepin`) needs an identity-provider
   write permission (`Access: Identity Providers Write`, `Zero Trust Write` or `Access:
   Organizations, Identity Providers, and Groups Write`, Cloudflare's One-time PIN page read
   2026-12-09) that nothing else needs.
3. Team name. Zero Trust > Settings shows the team name. The team domain, which step 5 needs,
   is `https://<team>.cloudflareaccess.com` (no trailing slash; the Worker compares `iss`
   exactly, spec 4.5). Write it into the laptop env file now as
   `PS_ACCESS_TEAM_DOMAIN=https://<team>.cloudflareaccess.com`; it is not a secret in the strong
   sense, but it stays out of the repo (spec 4.11).
4. API token (question 6b). No change: the project's token (`CLOUDFLARE_API_TOKEN`) already
   has `Access: Apps and Policies Write` and `Zero Trust Write` (checked 2026-12-09). Cloudflare's
   API reference lists either as sufficient for creating and updating reusable Access policies,
   and the permissions reference says the group covers applications and policies; the production
   test of spec 6.3 and readback checks 1 to 3 below read with the same token. Not confirmed:
   whether those two also cover the script's two reads, the identity-provider list (the docs list
   `Access: Organizations, Identity Providers, and Groups Read`) and the service-token list
   (`Access: Service Tokens Read`). The script's dry run at step 4 tells: a 403 on either read
   names the permission; add it at Cloudflare dashboard > My Profile > API Tokens > the token >
   Edit, and record the date here. (Reading the team domain through the API,
   `GET /accounts/<id>/access/organizations` as `onboard.sh:96-104` does, is not attempted; the
   dashboard path in 3 is used.)

Record: date, seats used and remaining (numbers), OTP present (yes), token permission check (date,
and any permission added).

### Step 2. Code (PR A merged and deployed with `PS_LOGIN=off`)

Spec 7 step 2, plan PR A. `make deploy-frontend` from the main checkout at the merged SHA;
`web/wrangler.jsonc` has `"PS_LOGIN": "off"`. Visitors see no change (plan task 1.4 proves the
off path). `scripts/smoke.sh` and `scripts/smoke_preview.sh` pass exactly as today. PR B (the
service-token headers) must also be merged before step 3 is of any use, and PR F (the script,
plan tasks 6.1 and 6.2) before step 4 can be run.

Record: PR numbers, deployed SHA, Worker version id (`npx wrangler deployments list` from
`web/`), both smoke results.

### Step 3. Service token (owner, dashboard)

Spec 7 step 3, 4.7, question 4 y. Nothing on the site changes: a token that no policy admits
opens nothing. This stays a dashboard step, not the script's: the Client Secret is shown once
and goes straight from the dashboard into the env file by hand, so no code ever holds it; and
creating a token through the API needs `Access: Service Tokens Write`, which the project's token
is not confirmed to have (step 1, item 4). The script only reads the token list to learn the
token's id for the `Smoke tests` policy.

1. Zero Trust > Access controls > Service credentials > Service Tokens > Create Service Token.
2. Service token name: `portfoliosight-smoke`.
3. Service Token Duration: one year (`8760h`). The dropdown's labels were not confirmed from the
   docs; pick the one-year entry. A non-expiring token is not wanted (spec 4.7: yearly
   rotation).
4. Tags: none.
5. Generate token. The page shows the Client ID and the Client Secret once, each beside its
   header name (`CF-Access-Client-Id`, `CF-Access-Client-Secret`). **The Client Secret is shown
   only now.** Append both to the laptop env file, in the dashboard tab, without echoing them in
   a terminal:

   ```
   PS_ACCESS_CLIENT_ID=<client id>
   PS_ACCESS_CLIENT_SECRET=<client secret>
   ```

   The smoke helpers send them as those two headers, route-scoped to the site's hosts like the
   gate header (plan task 2.1); the reporter redacts both values.
6. Note the expiry date the token list shows. Put it in the record line below and in the owner's
   calendar: when it expires the smoke tests fail with a 302 to the login page (spec 4.9).

Yearly rotation, before the expiry date, as spec 4.7 says (a new token, both values replaced,
the old token revoked), in this order so the smoke tests never lose their way in:

1. Create a second token as in 1 to 5 above, named `portfoliosight-smoke-<year>`. Put its
   Client ID in the env file as `PS_ACCESS_CLIENT_ID_NEXT` (keep the current two lines as they
   are for now; the new Client Secret goes nowhere yet, or into a line of its own that nothing
   reads).
2. Load the file again, then run the script: `set -a; . ~/.secrets/portfoliosight.env; set
   +a`, `python scripts/cloudflare_access.py --dry-run`, then `--apply`. The `Smoke tests`
   policy admits exactly the tokens whose Client IDs are in `PS_ACCESS_CLIENT_ID` and
   `PS_ACCESS_CLIENT_ID_NEXT` (spec 4.12; the names play no part), so the plan shows `update`
   with two `service_token` rules.
3. Replace `PS_ACCESS_CLIENT_ID` and `PS_ACCESS_CLIENT_SECRET` with the new values and remove
   the `_NEXT` line. Start a fresh shell (sourcing the file again does not unset a variable
   whose line was removed, so a shell that still holds `PS_ACCESS_CLIENT_ID_NEXT` would keep
   admitting the old token), load the file (`set -a; . ~/.secrets/portfoliosight.env; set +a`),
   and run `scripts/smoke_preview.sh`.
4. Service Tokens > the old token > Delete; in that same fresh shell, run the script again
   (`update`, one rule).
5. Record the new expiry date (and the calendar entry).

Rule for every edit of the env file in this file: load it again before the next command, in a
fresh shell if a line was removed or emptied.

The dashboard also offers, in the token's row, **Refresh** (moves the expiry to now plus the
duration; both values stay the same) and **Rotate** (a new Client Secret for the same Client ID,
with a grace period of one hour to 30 days for the old one, or Revoke immediately). Neither is
the rotation the spec asks for: Refresh keeps the same secret in use, Rotate keeps the Client ID.
Rotate is the right tool when only the secret may have leaked and there is no time for the five
steps above; replace the `PS_ACCESS_CLIENT_SECRET` line, run the smoke test, then let the grace
period end.

Delete revokes a token for good; with no token admitted the `Smoke tests` policy opens nothing
and only browsers get in. Disable does the same until it is enabled again (the script refuses to
run while the token behind `PS_ACCESS_CLIENT_ID` is disabled or gone: fix the token or the env
line first).

Rollback: delete the token. Nothing else depends on it.

Record: date created, expiry date, the two names added to the env file (names only).

### Step 4. The Access application and its policies (laptop, the script; question 6b)

Spec 7 step 4, 4.1, 4.3, 4.12; plan PR F. **From 4c on, Cloudflare's login page is in front of
the site.** Until step 6 is deployed the Worker still asks for the preview key behind that login,
so between 4c and 6 only a browser that already holds the `ps_preview` cookie (the owner's) sees
the site; a tester who logs in sees the private-preview page. Do 4c, 5 and 6 in one sitting, and
do 4c only when the first tester is ready (spec 7 step 4).

#### 4a. The tester list (two files and the env file, no change to the site)

The invited addresses are in two files, one per level
(`docs/specs/2026-12-29-portfoliosight-access-levels-design.md` section 2). Make them once; the
commands leave files that exist as they are:

```
mkdir -p ~/.secrets/portfoliosight-access
touch ~/.secrets/portfoliosight-access/testers.txt ~/.secrets/portfoliosight-access/full.txt
chmod 700 ~/.secrets/portfoliosight-access
chmod 600 ~/.secrets/portfoliosight-access/*.txt
```

| File | May log in | Funds a portfolio |
|---|---|---|
| `testers.txt` | yes | 30 |
| `full.txt` | yes | 100 |

One address a line. Blank lines and lines that start with `#` are ignored; a note after an address
on the same line is not allowed. An address goes in one file only. Both files must exist; either may
be empty. The owner's choice of 2026-12-29: all three current testers start in `full.txt`.

Four lines in the laptop env file (spec 4.11, 4.12):

```
PS_ACCESS_DOMAINS=<domain>,<domain>        # allowed email domains, without "@"; the 30-fund level
PS_ACCESS_APP_ID=                          # empty until 4c; then the ids the script printed
PS_ACCESS_SMOKE_POLICY_ID=
PS_ACCESS_TESTERS_POLICY_ID=
```

The earlier line `PS_ACCESS_EMAILS` is gone: copy its addresses into the files, remove the line and
start a fresh shell. The script refuses to run while it is set, so that there are never two lists.

The three id lines are the script's only notion of ownership: it updates exactly the resources
whose ids are recorded, and never adopts anything by name, however it is named or shaped (spec
4.12 "Ownership"). With the lines empty it creates, and only if nothing in the account already
carries one of its names.

`PS_ACCESS_DOMAINS` must be present and may be empty when a file lists an address. Include rules
are OR: a person passes `Testers` by matching any one domain or address. Nothing
else is allowed; Access denies by default. The list lives here, in the Access policy and the Worker
secret the script writes, and in the owner's private notes; never in the repo, a commit, a PR or a
chat.

#### 4b. The dry run (reads only, no change to the site)

```
set -a; . ~/.secrets/portfoliosight.env; set +a
python scripts/cloudflare_access.py --dry-run
```

The script reads the team's identity providers, service tokens, reusable policies and
applications, and prints one JSON line per resource it would write: `Smoke tests` (decision
`non_identity`, one `service_token` rule for the token whose Client ID is `PS_ACCESS_CLIENT_ID`,
a second during a rotation; a token is never picked by its name),
`Testers` (decision `allow`, the counts of `email_domain` and `email` rules) and the application
`PortfolioSight` (type `self_hosted`, destination `portfoliosight.ai` only, session `720h`, the
One-time PIN provider's id as the only provider, instant authentication on, App Launcher tile
off, the two policies in that order). It prints counts and ids, never a domain or an address.
On the first run every `op` is `create`. Two more lines, `PS_TESTER_EMAILS` and
`PS_FULL_EMAILS`, are the Worker secrets with the testers and domains and with the addresses of
`full.txt`: they show how many there are, and their `op` is always `write`, because Cloudflare does
not return a secret's value to compare with.

What the script does not do: it never touches a resource with another name, and it stops before
any write when it finds any application other than `PortfolioSight` on `portfoliosight.ai`, an
application whose destination is a wildcard, a parent, `www.`, `api.` or a path form of the
hostname (the one-hostname rule), any policy or application carrying one of its names whose id
is not the recorded one (so a `Testers` of SecuritySight's is never adopted, whatever its rules
look like), a recorded id whose resource no longer carries its name or hostname, or a recorded
policy whose `app_count` (the number of applications using the reusable policy, read by id
before any update) is missing from the response, is 2 or more, or is 1 without the recorded
`PortfolioSight` application (read by `PS_ACCESS_APP_ID`) listing that policy among its own,
which includes the recorded application answering 404 (a policy another application uses
would change that application's access too; a count of 1 alone does not say whose application
it is; a missing field counts as unknown and refuses). Only a count of 0, nobody's, or a count
of 1 that our own application accounts for lets a policy update proceed (spec 4.12
"Ownership"). The refusal names the resource, its id, the count and the reason (a hostname
other than `portfoliosight.ai` or a name under it shows as `[redacted]`; find the resource by
its id), and instructs no change to anything. On a refusal, stop and ask the owner, describing the conflict
read-only as the refusal printed it: the resource's name, its id, and its hostname (an
application) or its `app_count` (a policy). Do not edit, detach, rename or delete anything in
the account, ours included; the owner decides, and the dry run is run again only after that.
A 403 on one of its reads names the Cloudflare permission to add (step 1,
item 4); nothing is written. A list that the API answers with more than one page, or without
paging information, stops the script the same way; the first dry run shows whether Cloudflare
answers the four reads in the form the script requires.

What the script sets, for the record (the dashboard shows the same under Applications >
PortfolioSight > Edit):

| Setting | Value |
|---|---|
| Application name | `PortfolioSight` (spec 4.8; the name on Cloudflare's login page) |
| Public hostname | `portfoliosight.ai`, no path. **One hostname, no `www`, no wildcard, no second hostname** (the one-hostname rule above) |
| Access policies | `Smoke tests` (precedence 1), then `Testers` (precedence 2). No other policy, in particular none of SecuritySight's |
| Identity providers | One-time PIN only (`allowed_idps` = its id) |
| Instant authentication | on (one provider: the login page goes straight to the email field) |
| Session Duration | `720h`, the maximum Cloudflare offers (question 3 a) |
| Show application in App Launcher | off (builder's call: testers open the site by its URL; a tile on `<team>.cloudflareaccess.com` would also show them SecuritySight's app names) |
| Custom logo | none (spec 4.12: a field is added to the script if the owner provides an image URL) |
| Policy session durations | unset, so the application's |
| Everything else | Cloudflare's defaults |

Cloudflare evaluates Service Auth policies before Allow policies whatever their order, so a
token never reaches the email rules and a browser never matches the token rule. A value changed
by hand in the dashboard is put back by the next `--apply`; change the script (and its tests),
not the dashboard.

Record: date, the `op` of each of the three lines, the rule counts (counts, not values).

#### 4c. Apply

```
python scripts/cloudflare_access.py --apply        # three "create" lines, each with its id, and the secret's
```

The secret is written last, with `npx wrangler` from `web/` (run `npm ci` there first on a new
checkout). If only that step fails, the message says that the login list was applied and the full
list was not, and the exit code is not zero: run `--apply` again, it is safe.

Put the three ids the output shows into the env file's `PS_ACCESS_APP_ID`,
`PS_ACCESS_SMOKE_POLICY_ID` and `PS_ACCESS_TESTERS_POLICY_ID` lines (they are UUIDs, not
secrets, but they stay in the env file like the rest). Then:

```
set -a; . ~/.secrets/portfoliosight.env; set +a
python scripts/cloudflare_access.py --dry-run      # three times "unchanged", and the secret's "write"
```

Without the ids recorded, the next run refuses ("no recorded id" for each of the three names):
that is the ownership rule working, not a fault; record the ids.

If `--apply` stops part way (a write refused, the connection lost, the terminal closed): each
line is printed as soon as its write has answered, so the resources already created have shown
their ids. Put those in the env file and run `--dry-run`: the recorded ones show `unchanged` and
the missing one `create`; `--apply` finishes the set. A policy created before the application
was is at `app_count` 0 until the application exists, which the ownership check allows (spec
4.12 "Ownership": a count of 0 is nobody's). If the output was lost as well, `--dry-run`
refuses each unrecorded resource by name and prints its id and creation time. That is a lead,
not proof: a name and a time do not show that this run created the resource, and a same-named
resource made by someone else at about the same time would look the same. Recording the id is
therefore the owner's own decision, taken only when all three hold: (1) the dashboard
(Policies, Applications) shows exactly one resource of that name, the one the refusal named;
(2) its creation time lies within the minutes of the `--apply` recorded below; (3) the
account's audit log (Zero Trust > Insights > Logs > Audit logs, at that time) shows that
creation as made by you, from the laptop's address. What the log records for an API-made create
is not confirmed from the docs (list at the end); if it shows less than that, (3) fails. If any
of the three fails, record nothing: the resource stays as it is and the owner decides what
happens to it. Never record an id on the name and the time alone.

Then, in the dashboard: Applications > PortfolioSight > Edit > Additional settings > copy the
**Application Audience (AUD) Tag** (64 hex characters). Append it to the laptop env file as
`PS_ACCESS_AUD=<aud>`. Do not paste it into a terminal, a commit or a chat. The script prints
only its first four characters (spec 4.12), which the readback compares against.

What has changed on the site: a browser without a `CF_Authorization` cookie for
`portfoliosight.ai` is sent to `https://<team>.cloudflareaccess.com/cdn-cgi/access/login/...`
before the Worker runs. The `?k=` link no longer reaches the Worker without a login (spec 4.6);
after step 9 it opens nothing at all.
`scripts/smoke_preview.sh` now needs the token of step 3 (it sends it when the two names are in
the env file).

To add a tester later: the address into one of 4a's files, or the domain into its line; load the env
file again (a fresh shell when a line of it was removed), `--dry-run` (the `Testers` line shows `update` and one rule
more), `--apply`; the change applies to the app at once. To remove
one: take the address out of its file, or the domain out of the line, and run the script the same
way; if they should be out now as well,
Applications > PortfolioSight > Edit > Revoke existing tokens (that signs every tester out, once)
or Team & Resources > Users > the user > Action > Revoke (that user only; up to a minute to take
effect). Removing the user under Team & Resources > Users also frees the seat.

Rollback: Applications > PortfolioSight > the row's menu > Delete (the script has no delete
mode; one click is enough). The site is back on the preview key within a minute (readback check 4
confirms it). The policies and the token may stay; they do nothing without the app. To come back:
`--dry-run` (the recorded app id answers 404, so the application line shows `create`; the
policies, at `app_count` 0 since the deletion, show `unchanged`, or `update` if 4a's lines
changed meanwhile; a count of 0 passes the ownership check, spec 4.12), `--apply`, the new app
id into `PS_ACCESS_APP_ID`, and the new AUD into the env file; a recreated app has a new
audience tag, so step 5 is run again before step 6.

Record: date and time, the AUD's first four characters (enough to match the readback, not enough
to use), session duration as printed.

#### 4d. Change a person's level

30 funds or 100 funds, by login address (access levels spec). No deploy.

1. Move the person's line from `testers.txt` to `full.txt` (100 funds), or back (30 funds). For a
   person who gets in by domain only, add the address to `full.txt`; remove it to go back.
2. Run:

   ```
   set -a; . ~/.secrets/portfoliosight.env; set +a
   python scripts/cloudflare_access.py --dry-run
   python scripts/cloudflare_access.py --apply
   ```

   A moved line leaves the login list as it is: three times `unchanged`. The `PS_FULL_EMAILS` line
   shows the new number of addresses.
3. The person reloads the page: the funds list says "Up to 100 funds." (or 30). They stay signed
   in. The Worker reads the level on every request.

Everybody back to 30: empty `full.txt` (move the lines to `testers.txt`, or those people cannot log
in again) and `--apply`. After `npx wrangler rollback`, run `--apply` again: an earlier Worker version
may hold an earlier list.

The full level opens nothing else: the list of requested tickers still needs the admin link.

Record: date, the number of addresses at the full level (a count, no address).

### Step 5. Secrets (laptop)

Spec 7 step 5, 4.11. Both values are in the env file after steps 1 and 4c. Same form as step 7
above (`printf '%s' | wrangler secret put`, value on stdin only):

```
set -a; . ~/.secrets/portfoliosight.env; set +a
cd web
for name in PS_ACCESS_TEAM_DOMAIN PS_ACCESS_AUD; do
  printf '%s' "${!name}" | npx wrangler secret put "$name"    # the value goes on stdin only
done
npx wrangler secret list                                     # the two names appear; no values
```

Nothing changes for visitors while `PS_LOGIN` is `off`: the Worker does not read either secret
(spec 4.5, plan task 1.4). Check before step 6 that `PS_ACCESS_TEAM_DOMAIN` has no trailing
slash and starts with `https://`, and that `PS_ACCESS_AUD` matches the tag you copied: a
mismatch in either refuses every request after the switch (fail closed, spec 4.5).

Rollback: not needed; `npx wrangler secret delete <name>` removes one if wanted.

Record: date, `wrangler secret list` names.

### Step 6. The switch (laptop, PR D)

Spec 7 step 6, plan task 4.1. Branch `login/switch`; the one line in `web/wrangler.jsonc`:

```
"PS_LOGIN": "access"
```

After the owner merges, from the main checkout at the merged SHA:

```
make deploy-frontend
```

From this deploy the Worker verifies the `Cf-Access-Jwt-Assertion` header on every request and
the preview key, the `ps_preview` cookie and the `x-ps-gate` header alone open nothing (spec
4.5, 4.6). A tester who logged in at step 4c now sees the chart.

Rollback (either; both leave the Access app in place, so the login page stays in front and only
the Worker's check is withdrawn; to restore the `?k=` link fully, delete the app as in step 4;
this holds only before step 9, after it follow the order in step 9):

```
(cd web && npx wrangler rollback)                 # the previous Worker version
# or: "PS_LOGIN": "off" in web/wrangler.jsonc, commit, make deploy-frontend
```

Record: date and time, merged SHA, Worker version id, which rollback command was written here
before the deploy (plan "Review focus", PR 4).

### Step 7. Verify (laptop and owner)

Spec 7 step 7, 6.3, 4.3. If either script is red: roll back first (step 6), diagnose second.

Laptop:

```
scripts/smoke_preview.sh     # the three login cases of spec 6.3 and the Access readback
scripts/smoke.sh             # DoD-01 to DoD-31, with the token
```

Then the readback checks 1 to 7 below, and record their results.

Owner, in a browser profile that has never seen the site and that keeps its cookies between
sessions (a fresh profile of a normal browser, or a second browser; **not a private window**,
which drops its cookies when it closes and would make check 3 below ask for a login for that
reason alone), with an address that `Testers` allows:

1. Open `https://portfoliosight.ai`. Expect the Managed Challenge (if any), then Cloudflare's
   page titled with the team name and "PortfolioSight", with an email field and "Send login
   code". The app's hostname in the address bar during the login is
   `<team>.cloudflareaccess.com`.
2. Enter the address, "Send login code". Expect "A code has been emailed to you" and, within a
   minute or two, a mail from `noreply@notify.cloudflare.com` with a code. Enter it, "Sign in".
   Expect the chart.
3. Close the browser, open the site again in the same profile the next day, and again after a
   week: expect the chart without a login. If a login is asked before 30 days, diagnose before
   changing anything: (a) the browser kept the `CF_Authorization` cookie for `portfoliosight.ai`
   (its devtools, Storage > Cookies; a profile that clears cookies on exit explains everything);
   (b) Applications > PortfolioSight > Edit shows Session Duration one month, and Policies >
   `Testers` shows "Same as application session timeout" (a shorter policy session wins over the
   app's); (c) nobody pressed "Revoke existing tokens" or revoked the user. Only if all three
   hold is the global session the cause, and the remedy of spec 4.3 (Zero Trust > Access
   controls > Access settings > "Set your global session duration" > Edit > one month) is the
   owner's decision, not the builder's, because it applies to every application of the team,
   SecuritySight's facilities included. Record the value before and after. The docs read on
   2026-11-28 say the app token lasts its own session duration and the global one only decides
   whether a new app token is issued without a new login when the app token ends, so the
   24-hour default should not be noticed; this check is what proves it.
4. Settings > "Sign out" (`/cdn-cgi/access/logout`). Expect the login page again on the next
   request. Note: this URL revokes the person's session across all Access applications of the
   team (spec 4.4, corrected 2026-12-09); a tester who also uses a SecuritySight facility app
   is signed out there too. Harmless for testers.
5. `?admin=<PS_ADMIN_SECRET>` on the logged-in browser: Settings shows "Admin" as under "Admin
   mode" above (spec S6).
6. From a second private window, an address that no rule allows: "A code has been emailed to
   you", and no mail arrives within ten minutes. Zero Trust > Insights > Logs > Access
   authentication logs shows no row for it (no decision is made). Then the logged-in address:
   one row, Allow true, App "PortfolioSight", App domain `portfoliosight.ai`.

Record: date of each check, pass or fail, the global session value before and after.

### Step 8. Invite

Spec 7 step 8, 4.2, 4.9. The owner's mail to each tester says:

- The link: `https://portfoliosight.ai`.
- Type your email address, then the code that arrives from `noreply@notify.cloudflare.com`
  (allow-list that address and the `notify.cloudflare.com` domain if your mail is filtered).
- The code is valid for 10 minutes and once; asking for a new one voids the old one; if the
  page says the code was already used, your mail scanner opened it first, ask for a new one.
- The page says "A code has been emailed to you" whether or not your address is on the list. If
  no code arrives in two minutes, reply to this mail.
- You stay signed in for a month on that browser. "Sign out" is in Settings.

Addresses go in the policy (step 4a and 4c, the script) before the mail goes out, and the "Seat
count check" below is read before each batch. Record: date, number of invites (a count), seats
used after.

### Step 9. Cleanup (PR E, after the owner says the rollout is done)

Spec 7 step 9, plan tasks 5.1 and 5.2: the `?k=` path and the `ps_preview` cookie leave
`preview.ts`; `x-ps-gate` stays for the API origin and the WAF exemption; `ROADMAP.md` and the
demo spec's dated notes (question 7, deferred until the switch date is known).

Record: the owner declared the rollout done on 2026-12-27 (both testers signed in). Task 5.1
merged 2026-12-28 as PR #250 (07e0f8b); task 5.2 (the dated notes) in the following docs PR.
Not yet deployed. The `?k=` link already opens nothing on the live site: with `PS_LOGIN=access`
the Worker ignores it (test `login_on_ignores_the_preview_credentials`). PR E only removes it from
the `off` fallback. Marshal's call of 2026-12-29: no deploy for this alone; it goes live with the
next deploy that changes something visible, and if the login must be switched off before then,
PR E's version is deployed first. Pre-cleanup Worker version id (live since 2026-12-27; confirm
with `npx wrangler deployments list` before that deploy): dcced954.

Deployed 2026-12-29 15:44 PST from 6c2f2d5 (PR #266, access levels) with PR #250: Worker version
d92abce8. Confirmed before it: dcced954 was live. The three testers of that day are in `full.txt`.

**Before the deploy of PR E, record the active Worker version id** (`cd web && npx wrangler
deployments list`): it is the last version that still has the `?k=` path. A Worker version
carries its vars, so that version has `PS_LOGIN=access` baked in: rolling back to it keeps the
login on and the site working while a proper revert is prepared, but it does not by itself bring
the key back. After PR E is deployed:

- Deleting the Access app (step 4's rollback) opens nothing: the Worker then refuses every
  request for want of an assertion (second row of the rollback table). This holds for the
  pre-cleanup version too, because its `PS_LOGIN` is `access`.
- `"PS_LOGIN": "off"` with the current code (step 6's second rollback) leaves a preview gate
  that only the `x-ps-gate` header passes: the smoke tests get in, no browser does.
- To restore the preview key, in this order: a branch that reverts PR E's Worker changes
  (`preview.ts` and its tests) **and** sets `"PS_LOGIN": "off"` in the same commit; merge;
  `make deploy-frontend`; readback check 6 shows `off`; only then delete the app (step 4's
  rollback); readback check 4 shows no 302 to `cloudflareaccess.com` and `?k=` opens the site.
  Deleting the app before that deploy puts every visitor on the 401 page. The login code stays
  in the Worker; only `?k=` and the cookie return.
- There is no post-cleanup state in which the login stays and only the Worker's check is
  withdrawn: the pre-cleanup version keeps `PS_LOGIN=access`, and `off` on the cleanup code is
  the header-only gate above. The Worker's check can only go together with the revert of the
  previous bullet, and then the app is deleted too.

Record: PR number, merge date, the pre-cleanup Worker version id.

### What a tester sees when something fails (spec 4.9)

| What happens | What the tester sees | What to do |
|---|---|---|
| Address not on the list | "A code has been emailed to you", no mail | Nothing on our side; they reply to the invite; add the address in step 4a and run the script (4c) if they should be in |
| Address on the list, no mail, within ten minutes | the same | Readback check 5 first (which app is enforcing), then Insights > Logs, then the tester's spam folder for `notify.cloudflare.com` |
| Wrong code | Cloudflare's error, "That account does not have access" or a retry | Nothing |
| Expired code (10 minutes) | Cloudflare's error | "Request new code" on the page |
| Code consumed by a mail scanner | "This One-Time PIN has already been used" | "Request new code" |
| Session expired while the page is open | A reload, then the login page | Nothing (spec 4.8) |
| Access app deleted, moved, or overridden by another app | The Worker's 401 "Sign in to PortfolioSight" page on every request, or the wrong login page | `scripts/cloudflare_access.py --dry-run` shows what differs; `--apply` restores it (then step 5 again if the AUD changed), or rollback; readback checks 1 and 5 |
| Policy loosened by mistake | Nothing: the wrong people can log in and the Worker serves them (spec 4.5: a valid assertion with our `aud`) | Only the readback catches it: the script's `--dry-run` (anything but `unchanged`) and check 1 (rule keys and counts) after every policy change; `--apply` puts it back; then Applications > PortfolioSight > Edit > Revoke existing tokens |
| Access certs endpoint unreachable | 503 `login_unavailable` for the minutes it lasts | Wait; nothing is cached longer than 5 minutes |
| `PS_LOGIN=access` deployed before the app exists | Nobody gets in | Step order above forbids it; `scripts/smoke_preview.sh` catches it; rollback of step 6 |
| Service token expired | smoke tests fail with a 302 to the login page | Step 3's yearly rotation (a new token, the script, the two env lines, delete the old token, the script again); the expiry date is in the step 3 record. Refresh only extends the same secret: a stopgap for a run that cannot wait, followed by the rotation the same day |
| Seats exhausted (50 on the Free plan) | A new tester is blocked at login | "Seat count check" below: remove inactive users; past the warning line, the owner's trigger for the Worker-built login applies |

### Readback checks

All read-only. Run after step 4c, after step 6, after any run of the script and after a
rollback. Every command below hides addresses: the Python prints counts and rule keys, never rule
values. (The script's own `--dry-run` is the first readback: three times `unchanged` means the
account holds exactly what spec 4.12 says; the fourth line, the Worker secret, always says `write`
and proves nothing. The checks below look at what the script does not
write: other apps, SecuritySight's policies, the edge, the Worker, the log.)

```
set -a; . ~/.secrets/portfoliosight.env; set +a
cf() { curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID$1"; }
```

1. **Exactly one app, on the apex only** (the token's `Access: Apps and Policies Write` covers
   the read; the same request `onboard.sh:78-92` makes, with the same `per_page=1000` and the
   same refusal to trust a truncated list):

   ```
   cf "/access/apps?per_page=1000" | python3 -I -c '
   import json, sys
   d = json.load(sys.stdin)
   assert d.get("success"), d.get("errors")
   assert (d.get("result_info") or {}).get("total_pages", 1) == 1, "TRUNCATED: do not trust this list"
   apps = d["result"]
   def uris(a):  # every hostname or URI an app protects: destinations supersede the older fields
       out = [x.get("uri") for x in a.get("destinations") or [] if x.get("type", "public") == "public"]
       out += a.get("self_hosted_domains") or []
       out += [a.get("domain")]
       return sorted({u for u in out if u})
   def covers(u):  # a wildcard host that would match portfoliosight.ai or a path on it
       host = u.split("/")[0]
       return host == "*" or (host.startswith("*") and "portfoliosight.ai".endswith(host[1:]))
   ours = [a for a in apps if "portfoliosight.ai" in uris(a)]
   bad = sorted({(a["name"], a["id"], u) for a in apps for u in uris(a) if ("portfoliosight" in u and u != "portfoliosight.ai") or covers(u)})
   other = sorted({(a["name"], x.get("type")) for a in apps for x in a.get("destinations") or [] if x.get("type", "public") != "public"})
   print("apps on portfoliosight.ai:", len(ours), " other URIs that cover ours (paths, wildcards, www, api):", bad)
   print("apps with non-public destinations (private, Worker), to eye-check in the dashboard:", other)
   for a in ours:
       print("name:", a["name"], " type:", a["type"], " session:", a.get("session_duration"),
             " uris:", uris(a), " aud starts:", (a.get("aud") or "")[:4], " idps:", a.get("allowed_idps"))
       for p in a.get("policies") or []:
           keys = sorted({k for r in p.get("include") or [] for k in r})
           print("  policy:", p["name"], " decision:", p["decision"], " include keys:", keys,
                 " rules:", len(p.get("include") or []), " require:", len(p.get("require") or []), " exclude:", len(p.get("exclude") or []))
   '
   ```

   Expect: `apps on portfoliosight.ai: 1`, `other URIs that cover ours ...: []`, the
   non-public list unchanged from before step 4c (eye-check any new entry in the dashboard: an
   app on a Worker or a private network cannot govern this hostname, but a new one is a
   question), `uris:
   ['portfoliosight.ai/admin', 'portfoliosight.ai/api', 'portfoliosight.ai/login']` (in any order, no wildcard; one entry
   `portfoliosight.ai` until 2026-12-30), type `self_hosted`, session `720h`
   (question 3 a), the `aud` start matching the step 4c record, and the policies: `Smoke tests`
   `non_identity` (the API's name for the dashboard's Service Auth) with include keys
   `['service_token']` and `Testers` `allow` with include keys a subset of
   `['email', 'email_domain']` (`email` when a level file lists an address), require and
   exclude 0, nothing else. This is the check `web/e2e/preview.spec.ts` automates (plan task
   2.2; it should read `destinations` the same way). Any other app whose URIs include a parent
   of `portfoliosight.ai` or a wildcard covering it is a 2026-08-05 pattern: stop and ask the
   owner, quoting the `(name, id, uri)` entries the `bad` line printed; change nothing, that
   app or ours. PortfolioSight has no ownership record for it, so it may be live for another
   project.
2. **Only One-time PIN.** `allowed_idps` in the output above lists exactly one provider id, the
   one the script's `--dry-run` prints as the One-time PIN provider (it reads the provider list
   and takes the one of type `onetimepin`, spec 4.12). The app's Authentication tab in the
   dashboard shows One-time PIN as the only ticked provider.
3. **The policies are the account's two, not SecuritySight's.** The reusable policies, names,
   decisions, rule keys and counts only (the raw response holds every facility's addresses; never
   print it, and never pipe it to a file):

   ```
   cf "/access/policies" | python3 -I -c '
   import json, sys
   d = json.load(sys.stdin)
   assert d.get("success"), [e.get("code") for e in d.get("errors") or []]
   for p in d["result"]:
       keys = sorted({k for r in p.get("include") or [] for k in r})
       print(p["name"], " decision:", p["decision"], " include keys:", keys, " rules:", len(p.get("include") or []))
   '
   ```

   `Smoke tests` (`non_identity`, `['service_token']`, one rule per Client ID in the env file:
   one outside a rotation) and `Testers` (`allow`) appear once each; the other names and their
   counts are the same as before step 4c. The script never reads a rule value of another policy
   back to the terminal either (spec 4.12).
4. **The edge redirects to the login, and the token passes** (after 4c; the gate header exempts
   the request from the WAF challenge, spec 2):

   ```
   h="x-ps-gate: $PS_GATE_SECRET"
   # prints the status, the redirect's host and path, and the first four characters of kid; never the full tag
   where() { sed -nE 's#^HTTP/[0-9.]+ ([0-9]+).*#status \1#p; s#^[Ll]ocation: (https://[^/]+/[^?]*)\?.*kid=([0-9a-fA-F]{4})[0-9a-fA-F]*.*#redirect \1 kid \2...#p; s#^(x-ps-source:.*)#\1#p'; }
   curl -sS -o /dev/null -D - -H "$h" https://portfoliosight.ai/ | where
   # status 302; redirect https://<team>.cloudflareaccess.com/cdn-cgi/access/login/portfoliosight.ai kid <first four of the aud>...
   curl -sS -o /dev/null -D - -H "$h" https://portfoliosight.ai/api/presets | where
   # the same 302 and host, no x-ps-source line
   curl -sS -o /dev/null -D - -H "$h" -H "CF-Access-Client-Id: $PS_ACCESS_CLIENT_ID" -H "CF-Access-Client-Secret: $PS_ACCESS_CLIENT_SECRET" https://portfoliosight.ai/api/presets | grep -iE '^(HTTP|x-ps-source|x-ps-preview)'
   # 200 (or 503 unavailable with x-ps-preview: 1 while the bucket has no generation), x-ps-source present; after step 6 only
   ```

   After a rollback of step 4 (app deleted): the first request answers the Worker directly
   (200 with the header, as in step 7 above; 403 private-preview page without a key and
   without the header once the challenge is passed), never a 302 to `cloudflareaccess.com`.
5. **Which app is enforcing** (`onboard.sh:104-118`; observed behaviour, not documented API):
   the `kid` query parameter in the `location` of check 4 (check 4's `where` prints its first
   four characters) is the `aud` of the Access app that is actually in front of the hostname. It
   must start with the four characters recorded at step 4c. Any other value means another app governs `portfoliosight.ai`: find it in check 1
   (an app whose `domain` is a parent or wildcard of ours) or in the dashboard list, then stop
   and ask the owner, naming it by name, id and hostname as check 1 or the dashboard shows
   them; change nothing, that app or ours. Never type the full value anywhere; compare the
   first four characters by eye.
6. **The deployed Worker matches the commit.** `web/e2e/preview.spec.ts` already compares the
   deployed `PS_PRIVATE_PREVIEW` with the committed one; after plan task 2.2 it does the same
   for `PS_LOGIN`. By hand: `cd web && npx wrangler deployments list` shows the active version;
   the var is visible in the dashboard under Workers & Pages > portfoliosight > Settings >
   Variables.
7. **Who logged in.** Zero Trust > Insights > Logs > Access authentication logs, filter App
   "PortfolioSight": the owner's step 7 login is there with Allow true; a refused address is not
   (no decision). This is the only record of who logged in (spec 4.10); the Worker keeps none.

### Rollback, in full

The login is removed in two layers; either alone is a half state, described so it is recognised:

| State | Edge | Worker | What a visitor gets |
|---|---|---|---|
| Both on (steps 4c and 6 done) | Access login | verifies the assertion | the login, then the site |
| App deleted, `PS_LOGIN` still `access` | nothing | refuses every request (no assertion) | the 401 "Sign in to PortfolioSight" page, no way in |
| App in place, `PS_LOGIN` back to `off` | Access login | preview gate | the login, then the private-preview page unless they hold the key |
| Both off | nothing | preview gate | today's site: `?k=` and the cookie work (until step 9; after it, only the `x-ps-gate` header passes, see step 9) |

To go back to today's site (before step 9; after it, follow the order in step 9 instead: revert
PR E with `"PS_LOGIN": "off"`, deploy, then delete the app):

1. Worker first, so that nobody sees the 401 page: `(cd web && npx wrangler rollback)` to the
   version recorded at step 6, or `"PS_LOGIN": "off"` and `make deploy-frontend`. Check 6.
2. Then the app: Zero Trust > Access controls > Applications > PortfolioSight > Delete. Within a
   minute `?k=<PS_GATE_SECRET>` opens the site again and check 4 shows no 302 to
   `cloudflareaccess.com`.
3. Optional: delete the two policies and the service token (Policies > each > Delete; Service
   Tokens > `portfoliosight-smoke` > Delete) and remove the eight `PS_ACCESS_*` lines from the
   env file. Harmless if left; `scripts/smoke_preview.sh` sends the token headers only while
   the two names are in the file. Coming back later is step 3 and step 4 again
   (`--dry-run`, `--apply`, the new ids and the new AUD into the env file), then step 5.
4. Record the date, the reason, and which of 1 to 3 were done.

Testers' `CF_Authorization` cookies become meaningless once the app is gone; no one has to do
anything. The order matters only in the other direction: never delete the app while
`PS_LOGIN` is `access` and leave it so, which is the second row above.

### Seat count check (before every invite batch, and monthly while testers are active)

Spec 4.1 and the owner's trigger of 2026-12-09. Zero Trust home ("Cloudflare One overview")
shows seats used of 50. A seat is one person who has authenticated to any application of the
team in the current period: SecuritySight's facility users and PortfolioSight's testers share
the 50, and a service token takes none. Confirmed from Cloudflare's seat-management page
(`docs/reviews/2026-12-05-portfoliosight-tester-login-decisions.md`, gap 1): once the 50 are
consumed, the next person to log in is blocked; removing a user frees the seat; revoking a
session does not; seat expiration can remove users automatically after one month to one year of
inactivity. Not confirmed: whether the dashboard warns before the limit, which is why this check
exists.

- **Warning line: 40 used.** A builder's number (ten seats of headroom for a batch of invites and
  for SecuritySight's own growth), not the owner's; the owner may move it. It is not read by any
  code.
- Invite only when seats used plus the size of the batch stays under 40; otherwise split the
  batch or treat it as "at or over 40" below. SecuritySight's users grow without asking this
  file, so the headroom is theirs as much as ours. Record the number with the invite (step 8).
- At or over 40, or when a batch would reach it: do not invite more. First, Zero Trust > Team & Resources > Users, sort by last
  seen, remove users who have stopped testing (frees seats at once), and consider turning on seat
  expiration (Zero Trust > Settings, "Seat expiration", the inactivity period is the owner's
  choice; it applies to SecuritySight's users too). Then tell the owner the number. This is the
  trigger the owner stated when choosing Access: "until we get close to the cap and then we must
  write our own, and probably include passcodes." At that point spec section 5 (the Worker-built
  login) is revisited at the owner's word, with "passcodes" to define then; nothing of it is
  built before.
- At 50: a new tester sees Cloudflare's block page at login (spec 4.9 table). Removing a user
  frees a seat; the owner decides between that, paid seats, and the revisit.

Record each check: date, seats used, action taken.

### Not confirmed from the docs (2026-11-28, updated 2026-12-09)

- The exact labels in the Service Token Duration dropdown (the API examples use `8760h`). The
  Session Duration dropdown no longer matters: the script sets `720h` through the API.
- Whether the WAF rule `ps-challenge-site` (step 6 above) can interfere with Cloudflare's own
  `/cdn-cgi/access/callback` request on `portfoliosight.ai` after the PIN is entered. A browser
  that passed the challenge carries `cf_clearance`, so it should not; step 7 check 2 shows it
  (`docs/reviews/2026-12-05-portfoliosight-tester-login-decisions.md`, gap 4, has the fix if it
  ever does).
- Whether the token's `Access: Apps and Policies Write` and `Zero Trust Write` also cover the
  script's two reads (identity providers, service tokens): Cloudflare's reference pages for those
  list `Access: Organizations, Identity Providers, and Groups Read` and `Access: Service Tokens
  Read`; the application-create page's own permission list could not be read on 2026-12-09
  (the policy-create page lists `Access: Apps and Policies Write` and `Zero Trust Write`). The
  script's first dry run settles it (step 1, item 4).
- Whether the dashboard warns before the 50-seat limit (seat count check above).
- What the account audit log records for an API-made create of an Access policy or application
  (the actor, the source address, the resource id). Step 4c's recovery of lost output needs it;
  until it is read once, that recovery can fail and nothing is recorded.
- That the `kid` parameter of the login redirect still equals the app's `aud` (observed by
  SecuritySight on 2026-08-05 and on three hostnames since; not documented by Cloudflare).

Settled since 2026-11-28: the Free plan's seat count (50, decisions doc gap 1); the logout URL's
scope (spec 4.4 corrected 2026-12-09); the One-time PIN provider's id (the script reads it from
the API, readback check 2).
