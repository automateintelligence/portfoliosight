# Gate change: eight live checks send the test login, and A-PS-68 spreads its posts

Date: 2026-12-30. For the owner and the coordinator.
Approval: Marshal's calls on 2026-12-30, delegated, not the owner's own word: the login for all eight checks, the 25
posts over about 5 seconds, and the new notice text in A-PS-64. The tester login itself is the owner's decision (#231).

## Why

Since the tester login the site's key alone gets no data (302), and `/` is the public landing page for a visitor
without a login. A-PS-54, 56, 57, 59, 60, 62, 63 and 64 still sent the key alone, so they could not pass.

## What changed

- **Sign-in in one place:** `tests/signed_in.py`. It sends the key and the test login. A browser's requests
  also carry the cookie of `/login`, and it comes as a returning visitor, without the welcome of a first visit.
- **The key goes to our own site only.** The five browser checks (54, 57, 62, 63, 64) set the key as a header for every
  address that a page contacts, so also for Cloudflare's statistics address. They did so since they were written
  (f0f565d, 2026-10-13). Since when the page contacts that address was not searched. Cloudflare already handles every
  request to the site, key included. Shown on a page with a script from another address: the old way sent it the key and
  the login, the new way neither. The browser itself holds neither, so another port or a redirect cannot get them.
- **A-PS-62** picks a fund by its ticker. It took AAAC for AAA, because AAAC's name holds "AAA".
- **A-PS-64** demanded the words "private preview". Since #231 the window shows another sentence with the tester login.
  The check reads the mode from the site (`login` of `/api/tier`) and demands that mode's exact sentence; the other
  mode's sentence, or an unknown mode, fails. No loosening: a notice is demanded in both modes.
- **A-PS-68** spreads its two bursts over 5 seconds and has a new part: of 25 posts in the same moment the app accepts
  1 to 5, and more than 5 must have reached the app, so that a stop by Cloudflare does not count as the app's limit.

No other demand changed.

## What was found about the request limit

Posts that arrive in the very same moment pass Cloudflare: it does not count that fast. The app's own limit is what
holds then. Measured live: 25 at once in 0.6 s, none stopped by the edge, 5 accepted, 20 refused by the app. 25 over
4.9 s, three runs: the edge stopped 3, 5 and 5, the app accepted 5. The edge's limit is 20 in 10 seconds, so its count runs
up to 2 posts late; the smallest margin seen for this check is 3 posts.

## Results on 2026-12-30

| Check | On the live site | Shown to fail when |
|---|---|---|
| A-PS-54 | pass | login refused, data refused, data not from storage |
| A-PS-56 | pass | data refused, data not from storage |
| A-PS-57 | pass; its part that reads KS-001 was not run | data refused, old date |
| A-PS-59 | pass | data refused, a tier without symbols |
| A-PS-60 | pass | data refused, build never ready |
| A-PS-62 | pass | data refused, a fund missing |
| A-PS-63 | pass | old date, a fund missing |
| A-PS-64 | **not run: it sends a real mail** | login refused, wrong address accepted, mail fails, wrong or no notice, unknown mode |
| A-PS-68 | pass, four times | no edge limit, polling limited, 0 or more than 5 accepted, only the edge stops, other errors, login refused |

The wrong answers came from a go-between that passes requests to the real site and changes one answer; A-PS-68 ran
against made-up answers only. A-PS-64 passes on a right answer in both modes, with mail answers made up. Its first
live run belongs to the next website release.

## Fingerprint

Replaced in `.frozen`: the nine entries and their files, `signed_in.py` (new, in the eight), and the claims file.

## Known limit of A-PS-64

It sends one mail a day at most. A second run on the same day checks the window but does not press Send, so it does not
see a broken mail path. This was so before; the claims do not say it.
