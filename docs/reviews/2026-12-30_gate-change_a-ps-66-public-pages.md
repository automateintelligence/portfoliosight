# Gate change: A-PS-66 leaves the public pages open and names what must stay closed

Date: 2026-12-30. For the owner and the coordinator.

Approval: PS-UI-Q17, answer a (the owner, 2026-12-30): no browser check on `/`, `/pricing` and the two
landing pictures. This change of the locked check: delegated, Marshal.

Why: A-PS-66 demanded the browser check on `/` for everyone, so it failed on the live site.

## What changed

| Part | Before | After |
|---|---|---|
| Must be challenged | `GET /`, `GET /api/presets` | 16 requests: `GET /api/presets` and two app files; `POST` to the form's `/request-access` and to the four public addresses; `GET` of those four with a login cookie (`ps_login`, `ps_session`) |
| Must be open | nothing | `GET` and `HEAD` of the four public addresses: the right page or picture, no app, no API address, no script but Cloudflare's own |
| The rule at Cloudflare | on, a browser check, tests the key | also: its text is exactly the approved one |
| With the key | as is | unchanged |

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

Against a stand-in for the edge, the check fails when any one of the 16 closed requests is let through, when
any one of the 8 public requests is challenged, when a page is the app, an error page or names the API, when a
picture is another one, and when the rule is wider than approved.

## Still red: the part with the key

`GET /api/presets` with only the key answers 302 to Cloudflare's login, because the tester login guards
`/api/`. That is another cause, not covered by PS-UI-Q17, so this change leaves it. A-PS-66 as a whole stays
red until it is decided.

## Another locked check with the same conflict: A-PS-61

It demands 403 on `/` without a key, which PS-UI-Q17 opened. The approval of this change does not name it, so
it is not changed. It needs its own decision. (Read in its code; not run for this change.)
