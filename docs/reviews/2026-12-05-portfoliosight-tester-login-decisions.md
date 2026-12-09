# PortfolioSight tester login: the owner's open decisions

Date: 2026-12-05. Documentation only. No Cloudflare call was made, no code or secret was
touched. Cloudflare pages were read on 2026-12-05; each one's own "modified" date is given.

Sources cited by line: the spec `docs/specs/2026-11-15-portfoliosight-otp-login-design.md`
("spec"), the plan `docs/plans/2026-11-15-portfoliosight-otp-login-plan.md` ("plan"), the
runbook section in PR #217, `docs/plans/2026-10-13-ks001-cloudflare-runbook.md:753-1296` at
commit `9e8cb27` ("runbook"), and SecuritySight's `~/programming/securitysight/deploy/onboard.sh`
("onboard.sh").

## Bottom line

**1a 2y 3a 4y 6a, merge #218.** The evidence supports every recommended answer of spec
section 11 as written, and the uv.lock PR is ready to merge. Three findings would change how
the work proceeds, not the answers: (1) the free Zero Trust plan allows 50 users and blocks the
51st at login, and SecuritySight's facility users share that count, so the seat check in the
runbook's step 1 is a real gate, not a formality; (2) Cloudflare's sign-out link ends the
person's session on every Access application of the team, SecuritySight included, so spec 4.4
is worded wrong and should say so before the cleanup PR; (3) the WAF challenge on the apex
runs before Access and is not documented as exempting Cloudflare's own `/cdn-cgi/access/`
paths, so the login's return trip relies on the browser's 30-minute clearance cookie, which
the runbook's step 7 check proves and a one-line rule exclusion fixes if it ever fails. Nothing
found favours the Worker-built code (1b) or a script-created app (6b).

## Question 1. Which login?

**Answer: a. Cloudflare Access with the one-time code, as SecuritySight runs it.**

What it costs you:

- Cloudflare's login page, carrying the team name and "PortfolioSight", before the site. You can
  add your organisation name, a logo, a header and footer and a background colour, nothing
  more (Zero Trust > Reusable components > Custom pages; Cloudflare "Login page",
  developers.cloudflare.com/cloudflare-one/applications/login-page/, modified 2026-04-17).
- The code mail comes from Cloudflare's address and cannot be branded (see "Evidence gaps", 3).
- A 50-user ceiling on the free plan, shared with SecuritySight (see "Evidence gaps", 1).
- A service token for the smoke tests (question 4).
- The Worker still verifies Cloudflare's signature on every request so that a deleted or
  hijacked app cannot open the site (spec:159-193). That is one new module plus tests
  (plan PR A, plan:111-283), already specified in detail.

What b (a code built into the Worker, spec section 5, spec:286-343) would cost. The spec's own
figure is "about 600 to 900 lines of security-sensitive code and tests" (spec:340); that is an
estimate, not a count. What would actually have to be written and then owned, from spec 5:

- Three new endpoints (`/api/login/code`, `/api/login/verify`, `/api/logout`) with origin
  checks and body limits (spec:296-300).
- A six-digit code generator with rejection sampling, 10-minute expiry, single use, five
  attempts (spec:301-303).
- Four rate limits: per address, per IP for codes, per IP for attempts, global per day
  (spec:304-307).
- A new SQLite-backed Durable Object `LoginCodes` with a `codes` table and hourly and daily
  counter tables, HMAC-hashed addresses and codes, a Worker migration (spec:308-314).
- A signed session cookie format with a new secret `PS_SESSION_SECRET`, whose rotation logs
  everyone out and whose logout cannot revoke a copied cookie (spec:315-321).
- A `sendMail` refactor of the share mailer and a fixed mail template over MailChannels
  (spec:322-326): the code mail then shares MailChannels deliverability, and a code that lands
  in spam is a locked-out tester (spec:341-342).
- A Worker-served login page (spec:327-330), a three-mode gate (`off`, `worker`, `both`,
  spec:331-333), and the test list of spec:334-338 on top of the Access tests.
- Two PRs instead of one for the Worker side, the first on the highest-care model
  (plan:428-449).

What b gains: a login page in the site's look, no seat ceiling, and a transition mode where
`?k=` and the login both work (spec:342-343). None of those is in the roadmap item
(`ROADMAP.md:49-50`, quoted at spec:6-9), which asks for "a SecuritySight-style login".

Evidence for a: SecuritySight uses exactly this (onboard.sh:325-341 creates the app,
onboard.sh:357 the email rules; the Pages Function verifies the assertion, spec:87-92). The
one known failure of this design, the 2026-08-05 lockout (onboard.sh:363-376), is a
one-hostname rule the runbook applies (runbook:784-808) and the Worker's own check makes
visible (spec:189-193).

## Question 2. Individual addresses beside the domains?

**Answer: y. The policy lists domains and also named addresses.**

Cost: one more rule type to keep up, in one place (the `Testers` policy, runbook:909-935).
Adding or removing a tester is an edit to that policy and takes effect at once
(runbook:928-932). Under n, a friend on a personal mail domain cannot be invited at all.

Evidence: Access include rules are OR'ed, so "Emails ending in" and "Emails" rules coexist in
one policy (runbook:923-927; Cloudflare "Access policies",
developers.cloudflare.com/cloudflare-one/policies/access/, read 2026-12-05). SecuritySight
has used both forms: individual addresses now (onboard.sh:357), a domain rule earlier
(spec:82-84). The list lives in Cloudflare, never in this repo (spec:125-127).

## Question 3. Session length?

**Answer: a. One month, which is your "30 days".**

Cost: none beyond the default. A shorter session (b) mails more codes and shows the login page
more often; nothing else changes.

Evidence: the application session can be set from immediate to one month, the API value is
`720h` (Cloudflare "Session management",
developers.cloudflare.com/cloudflare-one/identity/users/session-management/, read
2026-12-05; spec:145-146). Two things can shorten it without anyone noticing, and the runbook
checks both in step 7 check 3 (runbook:1051-1063): the policy's own session must stay "Same
as application session timeout", and the team's global session (24 hours by default) decides
only whether a new application token is issued without a new login when the application token
ends, so it should not be felt before a month; that check is what proves it. If it is felt,
raising the global session applies to SecuritySight's facilities too, which is why the runbook
leaves that to you.

## Question 4. Service token for the smoke tests?

**Answer: y. One Access service token, admitted by its own policy.**

Cost: two more lines in the laptop env file and a yearly rotation (spec:519-521;
runbook:851-899 has the rotation order). Under n, the smoke tests and the production checks
stop running while the login is on, and the only check of the live site is your own browser
(runbook:838-846).

Evidence: a service token takes no seat ("you can use Access service tokens to allow access to
applications without consuming seats", Cloudflare "Seat management",
developers.cloudflare.com/cloudflare-one/team-and-resources/users/seat-management/,
modified 2026-05-01). Service Auth policies are evaluated before Allow policies, so the token
never reaches the email rules and a browser never matches the token rule (Cloudflare "Access
policies", as above; runbook:926-927). The Worker's check passes the token's `common_name`
claim the same way as a person's `email` (spec:179-180, 220-222).

## Question 6. Who creates the Access app?

**Answer: a. You, in the Zero Trust dashboard, following the runbook; the project's API token
gets read permission only.**

Cost: the clicks of runbook steps 1, 3 and 4 (runbook:810-971), and the same again after a
rollback. The API token gains `Account > Access: Apps and Policies > Read` and nothing else
(runbook:828-834).

What b (a script, like `scripts/cloudflare_rules.py`) would cost: the token gets Edit rights on
every Access app in the account, SecuritySight's facility apps included, and the tester list
(addresses) has to be fed to the script from the env file (spec:529-531). SecuritySight's
script is the precedent for b (onboard.sh:316-341), and its 2026-08-05 incident is the
precedent for what an automated app creation on the wrong hostname does (onboard.sh:363-376).
PortfolioSight creates one app, once; a script is not worth a write-capable token for that.

Evidence: the readback checks of runbook:1141-1251 need only the read permission and verify
the app, its hostname, its two policies, its session and which app is actually enforcing
(onboard.sh:119-121 for the `kid` observation).

## PR #218. Approve the lock file?

**Answer: merge it.** It is independent of the login work and ready.

What changes at deploy: the server image installs the versions and file hashes in `uv.lock`
instead of "the latest of everything"; an out-of-date lock fails the image build before the
running container is touched (`deploy/Dockerfile:7,10-21` on branch `build/uv-lock`, PR body).
`pyproject.toml` is unchanged.

Cost: every future version bump is `uv lock --upgrade-package NAME`, then the byte-exact
fixtures are regenerated if they differ (PR body, "How to bump a version"). `tests/test_lock.py`
needs `uv` on PATH. The image has not been run on KS-001 (PR comment 2026-11-29).

Evidence: the lock pins the 87 packages of the validated `.venv` at their validated versions
(pandas 3.1.1, pyarrow 26.0.1, numpy 2.5.4, scipy 1.18.1, arch 8.0.0), the versions the
committed fixture records; a plain `uv lock` today would move 22 of them and break the two
byte-exact fixture tests, which is the drift this PR stops (PR body). Checks on 2026-11-29 at
head `88fd05f`: the image built, the locked versions import inside it, the full suite passed
2289 with 5 pre-existing skips, 96 percent coverage (PR comment). One Codex round, no P0 or
P1, the one P2 fixed; 0 unresolved threads (PR body; handoff
`docs/handoffs/2026-11-28-portfoliosight-tester-login-and-lock-file-status.md:10`).

## Evidence gaps the runbook listed (runbook:1282-1296)

### 1. How many users the free Zero Trust plan allows, and what happens at the limit

Confirmed: **50 users** on the Free plan ($0), "Teams under 50 users or enterprise
proof-of-concept tests"; Pay-as-you-go is $7 per user per month with no limit; Zero Trust
Network Access is included in Free (Cloudflare SASE plans,
www.cloudflare.com/plans/sase-zero-trust, read 2026-12-05).

Confirmed: a seat is consumed on an authentication event, and "Once the total amount of seats
in the subscription has been consumed, additional users who attempt to log in are blocked"
(Cloudflare "Seat management", modified 2026-05-01). Removing a user frees the seat; revoking
their session does not. Seat expiration can remove users automatically after one month to one
year of inactivity, checked daily. Service tokens take no seat. Inactive users are not billed.

What it means here: SecuritySight's facility users and PortfolioSight's testers draw on the
same 50. The runbook's step 1 (runbook:814-819) reads the remaining count from the dashboard;
do that before inviting, and turn on seat expiration if the count is tight. "A few dozen
testers" (spec:129) fits only if SecuritySight's users leave room.

Not confirmed: whether the dashboard warns before the limit. The docs read say only that the
next user is blocked.

### 2. Whether sign-out ends sessions on every app of the team

Confirmed: visiting `/cdn-cgi/access/logout` on the application domain clears the application
cookie, and "This action revokes the user's session across all applications"; previously issued
tokens stop being accepted within 20 to 30 seconds (Cloudflare "Session management", read
2026-12-05). A tester who also uses a SecuritySight facility app is signed out there too.

What it means here: spec 4.4 ("ends the session on this hostname", spec:154-156) is wrong and
should be corrected in PR #217, which already edits the spec, or in the cleanup PR. For
testers it is harmless; the runbook records it at step 7 check 4 (runbook:1065-1069).

### 3. How the one-time code mail is sent, and whether it can be customised

Confirmed: the mail comes from `noreply@notify.cloudflare.com`; Cloudflare says to allow-list
that address, the domain `notify.cloudflare.com` and its sending addresses 104.30.16.2 to
104.30.16.7; the code expires 10 minutes after the request, is single use, and a new request
voids the old one; "Cloudflare only sends the email if the user is allowed by an Access
policy", while the page still says a code was emailed (Cloudflare "One-time PIN",
developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/,
modified 2026-08-31). An address can also land on a suppression list after earlier delivery
failures (Cloudflare "Access troubleshooting",
developers.cloudflare.com/cloudflare-one/troubleshooting/access/, modified 2026-04-17).

Not confirmed, because no page offers it: a way to change the sender, subject, body or
branding of that mail. The customisation Cloudflare documents is the login page only
(organisation name, logo, header and footer, background colour; "Login page", as above).
Treat the mail as not customisable. The invite mail you send (runbook:1079-1093) is where the
site's own wording goes.

### 4. Whether the WAF challenge on the apex interferes with the Access callback

Confirmed: WAF custom rules run before the Access application check. In Cloudflare's phase
order, `http_request_firewall_custom` (custom rules, where `ps-challenge-site` lives) is phase
9 and "Cloudflare Access application check" is phase 14; a terminating action such as a
Managed Challenge stops the request before later phases (Cloudflare "Phases list",
developers.cloudflare.com/ruleset-engine/reference/phases-list/, modified 2026-11-12; "Rule
phase interactions", developers.cloudflare.com/waf/troubleshooting/phase-interactions/,
modified 2026-11-12). So the return request after the code,
`https://portfoliosight.ai/cdn-cgi/access/callback?...`, is subject to the rule's expression
`http.host in {"portfoliosight.ai" "www.portfoliosight.ai"} and not <gate header>`
(`scripts/cloudflare_rules.py:48-57`) exactly like any other request to the apex.

Confirmed: a browser that passed the challenge carries `cf_clearance`, which bypasses WAF
challenges "on all subsequent requests on the zone", for 30 minutes by default (Challenge
Passage; Cloudflare "Clearance",
developers.cloudflare.com/cloudflare-challenges/concepts/clearance/, modified 2026-10-23;
"Challenge Passage",
developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/challenge-passage/,
modified 2026-05-05). The tester meets the challenge on the first request to the apex, before
Access redirects them, so the callback normally arrives inside that window: the code itself
lasts 10 minutes.

Not confirmed: that Cloudflare exempts its own `/cdn-cgi/access/` paths from custom rules (the
`/cdn-cgi/` reference says the endpoint "is managed and served by Cloudflare" and says nothing
about rule evaluation; developers.cloudflare.com/fundamentals/reference/cdn-cgi-endpoint/,
modified 2026-11-25), and what happens if the callback does get a challenge (whether the
interstitial completes the login or loses the one-time callback). No Cloudflare page read
describes either case.

What it means here: no change before the rollout. The runbook's step 7 checks 1 and 2
(runbook:1044-1050) are the test. If a tester ever sees a challenge page or a dead end after
entering the code, the fix is one clause in the rule, `and not
starts_with(http.request.uri.path, "/cdn-cgi/")`, in `scripts/cloudflare_rules.py:52-54`,
applied with that script (a code change, its own PR), and, if the gap between the challenge
and the code is the cause, a longer Challenge Passage in Security Settings.

## Everything still not confirmed

- A dashboard warning before the 50-seat limit (gap 1).
- Any way to customise the one-time code mail (gap 3): no page offers one; absence is not
  proven.
- `/cdn-cgi/access/*` exemption from WAF custom rules, and the outcome of a challenge on the
  callback (gap 4).
- From the runbook's list, unchanged: the exact labels of the Session Duration and Service
  Token Duration dropdowns; whether the dashboard shows the One-time PIN provider's id for
  readback check 2; that the `kid` parameter of the login redirect still equals the app's
  `aud` (SecuritySight's observation, onboard.sh:106-121, not documented by Cloudflare).
  These are seen in the dashboard at steps 3, 4b and 7; none changes an answer above.
