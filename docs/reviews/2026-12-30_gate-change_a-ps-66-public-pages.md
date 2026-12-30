# Gate change: A-PS-66 leaves the public pages open and names what must stay closed

Date: 2026-12-30. For the owner and the coordinator.

Approval: PS-UI-Q17, answer a (the owner, 2026-12-30): no browser check on `/`, `/pricing` and the two
landing pictures. This change of the locked check: delegated, Marshal.

Why: A-PS-66 demanded the browser check on `/` for everyone, so it failed on the live site.

## What changed

| Part | Before | After |
|---|---|---|
| Must be challenged | `GET /`, `GET /api/presets` | `GET /api/presets`, two app files; `GET /` and `/pricing` with a login cookie (`ps_login`, `ps_session`); `POST` to `/`, `/pricing` and the form's `/request-access` |
| Must be open | nothing | `GET` of the four public addresses, with no app page, no app file and no data |
| With the key, and the rule's own settings | as is | unchanged |

Weaker in one place only: `GET /` without a login, which the owner opened.

## Fingerprint

Replaced in `.frozen`: A-PS-66's entry, its test file, and the claims file. `conductor gate verify`: only
these three reported after the edit, intact after the refreeze. `conductor gate lint`: ok.

## Result (live site, 2026-12-30, from the devbox)

| Part | Before | After |
|---|---|---|
| The rule is on | pass | pass |
| Closed addresses | fail (`/` is open) | pass |
| Public addresses | not there | pass |
| With the key | fail | fail, not changed |

Against a stand-in for the edge, the check fails when any one of the ten closed requests is let through, and
when any one of the four public addresses is challenged or serves the app page.

## Still red: the part with the key

`GET /api/presets` with only the key answers 302 to Cloudflare's login, because the tester login guards
`/api/`. That is another cause, not covered by PS-UI-Q17, so this change leaves it. A-PS-66 as a whole stays
red until it is decided.
