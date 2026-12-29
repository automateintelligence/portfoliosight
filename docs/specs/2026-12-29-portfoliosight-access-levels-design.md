# PortfolioSight access levels by login email: design spec

Status: **approved by the owner on 2026-12-29**. Owner's direction, 2026-12-29: chosen login emails
get the 100-fund limit, and each privilege level has its own file of emails, not a list in
`portfoliosight.env`.

Extends `docs/specs/2026-11-15-portfoliosight-otp-login-design.md` (the tester login; "login spec"
below) and `docs/specs/2026-10-14-portfoliosight-simulation-engines-design.md` 6.2 (30 funds a menu
for the public, 100 for an admin). It replaces the login spec's `PS_ACCESS_EMAILS` setting (4.11,
4.12).

## 1. Today

- Who may log in: the comma-separated `PS_ACCESS_EMAILS` (and `PS_ACCESS_DOMAINS`) in the env
  file, applied to Cloudflare Access by `scripts/cloudflare_access.py`.
- 100 funds a menu: only a browser that opened the admin link, which carries `PS_ADMIN_SECRET`.
  Sharing it also shares the list of requested tickers, and it can be withdrawn only by changing
  the secret for everyone.
- The Worker verifies the login token on every request but does not keep the email.

## 2. Levels and files

| Level | File | May log in | Funds a menu | List of requested tickers |
|---|---|---|---|---|
| Tester | `~/.secrets/portfoliosight-access/testers.txt` | yes | 30 | no |
| Full | `~/.secrets/portfoliosight-access/full.txt` | yes | 100 | no |
| Admin (unchanged) | none: the admin link's cookie | needs a login too | 100 | yes |

- One address a line. Blank lines and lines that start with `#` are ignored. Compared in lower
  case, whole address only.
- An address in `full.txt` need not be in `testers.txt`. An address in both files is refused, so
  that a person's level is never in doubt.
- Both files must exist; either may be empty. The login needs at least one address or domain.
- `PS_ACCESS_DOMAINS` stays in the env file: a domain is not an email list. It gives the tester
  level.
- `PS_ACCESS_EMAILS` is removed. If it is still set the script refuses, so there are never two lists.
- The files are not in the repo and no address is printed, logged or committed.

## 3. Applying the files

`scripts/cloudflare_access.py` stays the one command, with `--dry-run` (default) and `--apply`:

1. Read and check both files. Any bad line refuses before the first write and names the file and
   the line number, never the content.
2. Access: the `Testers` policy allows the domains and the addresses of both files.
3. Worker: the `full.txt` addresses, comma-separated, become the Worker secret `PS_FULL_EMAILS`,
   through `npx wrangler secret put` with the value on stdin only. An empty file writes a single
   comma, which names nobody.

Cloudflare does not return a secret's value, so the script cannot tell whether step 3 changes
anything: `--dry-run` prints the number of addresses, `--apply` always writes. If step 3 fails
after step 2, the exit code is not zero and the message says that the login list was applied and
the full list was not. Running it again is safe.

## 4. The Worker

- `verifyAccess` also returns the verified email, in lower case, or `null` for the smoke tests'
  service token. The email comes from the signed token only, never from a request header.
- The level is full when `PS_LOGIN` is `access` and that email equals an entry of
  `PS_FULL_EMAILS`. A missing or empty secret means nobody is full.
- An admin cookie wins over full; full wins over public.
- Full gets `menu_max` 100 (`PS_MENU_MAX_ADMIN`) wherever the Worker applies the limit: requests
  forwarded to the API, `GET /api/tier` and share.
- The API is not changed or deployed. For a full visitor the Worker sends the header it already
  sends for an admin (`x-ps-tier: admin`), which in the API sets only the menu limit.
- `GET /api/ticker-requests` still needs the admin cookie.
- `GET /api/tier` answers `"tier": "full"`. It never contains an address.

## 5. The page

The page accepts the new tier and uses its `menu_max`. The funds list says "Up to 100 funds." No
"Admin" tag is shown for full.

## 6. Limits to know

- 100 funds means 100 of the funds the site serves. A ticker the site does not serve still goes
  through "request a ticker".
- A large new menu takes longer to build (measured in the engines spec 6.2: 31 s for 100 funds on
  KS-001). The result is cached.
- Moving an address out of `full.txt` lowers the limit once the new secret is live. Removing it
  from both files stops new logins. The login spec 4.3 says how long an open session lasts (one
  month); the runbook's step 4c
  (`docs/plans/2026-10-13-ks001-cloudflare-runbook.md`, "To remove one") says how to end it.

## 7. Expectations

- **S1** An address in `full.txt` logs in and can build a menu of 31 to 100 funds; 101 is refused.
- **S2** An address in `testers.txt` logs in and is refused at 31.
- **S3** The owner changes a level by moving one line and running one command, with no deploy.
- **F1** A visitor sends their own `x-ps-tier`, or an email header that names a full address: they
  stay at 30.
- **F2** The secret is missing, empty or malformed: everybody is at 30 and the site works.
- **F3** An address that contains a listed one (`xa@b.com`, `a@b.com.evil.test`) is not full.
- **M1** Never an address in the repo, a log, an API answer or the script's output.
- **M2** Full never opens the list of requested tickers.

## 8. Rollout and the way back

1. Create the two files from the current list (owner's choice, 2026-12-29: all three current
   testers start at the full level, so `testers.txt` starts empty), remove `PS_ACCESS_EMAILS`, run `--dry-run`, then
   `--apply`. The live Worker does not read the new secret, so nothing changes for a visitor yet.
2. Deploy the website with the owner's yes. The same deploy carries PR #250 (the retired `?k=` link).
3. Run `scripts/smoke_preview.sh` and `scripts/smoke.sh`. A full address signs in and sees
   "Up to 100 funds."

Back: empty `full.txt` and `--apply` returns everybody to 30 without a deploy.
`npx wrangler rollback` returns the previous Worker version; run the script again afterwards.
