# Free access after the form: implementation plan

**Goal:** who fills in the form is in the free app after one mailed code.

**Architecture:** the Worker renders the pages and checks sessions; the Durable Object of the access requests also holds codes, tries and
sessions; the app calls `/free/api` when the free cookie is there. Cloudflare's login keeps `/login`, `/api` and
`/admin`.

**Tech stack:** TypeScript Worker, Durable Object with SQLite, vitest, Playwright, MailChannels. No new package.

**Spec:** `docs/specs/2026-12-30-portfoliosight-free-login-design.md`

## Global constraints

- All limits and texts exactly as in the spec, sections 2 and 5.
- Secrets are compared as SHA-256 hashes in constant time and stored only as hashes.
- Any doubt refuses. No log line names an address, code, ticket or session.
- One allow list for the new addresses, in `web/worker/index.ts`.

## Review focus

- Forty tries at the same moment: exactly five are compared.
- Another browser asks for the same address or tries wrong codes: the person's own code still works.
- A browser with both logins, or with an old admin cookie: one login counts, never the admin level.
- An address in other letters (`Ann@Example.com`) is the same person.
- The browser check's clearance ends while the app is open: the page reloads and goes on.
- The owner deletes a request while that person is in the app: the next call is refused and the page leads to Sign In.

### Task 1: the store

**Files:** create `web/worker/freeLogin.ts`; test `web/tests/worker-free-login.test.ts` (SQLite helper as in
`worker-pricing.test.ts`); modify `web/worker/accessRequests.ts` (the tables, delete a whole person).

**Interfaces, produces:**
- `askCode(ns, {email, ip}) -> {result: "sent", code, ticket} | {result: "paused" | "limited" | "failed"}`
- `tryCode(ns, {ticket, code}) -> {result: "in", session, email} | {result: "wrong" | "over" | "failed"}`
- `sessionEmail(ns, session) -> string | null`, `endSession(ns, session)`, `forget(ns, email)` (sessions and open codes)

- [x] Tests first: each limit of the spec at its last allowed and first refused value; forty tries at once; one use;
  another browser's request and wrong tries leave a person's code alone; both daily shares; ticket of another browser; 15 minutes; 30 days; stored rows hold no clear value;
  rows older than their use are removed.
- [x] Implement, pass, commit.

### Task 2: who may come in

**Files:** modify `web/worker/accessRequests.ts` (`hasRequest(ns, email) -> boolean`), `web/worker/admin.ts`
(`isListed(env, email)`), `scripts/cloudflare_access.py` (writes a second secret `PS_TESTER_EMAILS` from
`testers.txt`, beside `PS_FULL_EMAILS`); tests beside each.

**Produces:** `mayEnter(env, email) -> boolean`: a request row, the tester list or the full list. Fail closed.
The owner's Delete removes every row of that address and calls `forget`. A domain in Cloudflare's rule goes into the tester list as `@example.org`.

- [x] Tests first, implement, pass, commit.

### Task 3: pages

**Files:** create `web/worker/signIn.ts`; modify `web/worker/pricing.ts` (after a new or repeated request: code
page), `web/worker/landing.ts` (Sign In goes to `/signin`), `web/worker/index.ts` (allow list, `/logout`).

- [x] Tests first: S1, F1, F2, M2 (same body, status and cookies for a listed and an unknown address, also at a limit and when the mail fails), M4, wrong Origin
  refused, the view of a shared link kept through the sign-in.
- [x] Implement, pass, commit.

### Task 4: the app and its API with a free session

**Interfaces:** the level (`Tier`) is decided once at the entry and passed to every handler in place of the
cookies.

**Files:** modify `web/worker/index.ts` (`/free/api/*` to the same `handleApi`, level from the lists, never admin),
`web/worker/tickerRequests.ts` (no list there), `web/src/api/http.ts` (address base), `web/src/App.tsx` and
`web/src/sections/Settings.tsx` (Sign out address), `scripts/cloudflare_rules.py` (the public home page
only without `ps_session` too; the tensor limit covers `/free/api/tensors`).

- [x] Tests first: M1 with every known address and spelling, M3, M5, recall after a deleted request with a warm browser cache, a new request after it,
  full level, a real admin cookie beside a free session (`?admin=`, list, CSV, delete), mixed cookies, tensor addresses
  returned by the API and polled.
- [x] Implement, pass, commit.

### Task 5: proof and going live

- [ ] Browser tests of the whole way at 390 and 1366 px, with a caught mail.
- [ ] Unit, lint, typecheck, locked checks 38 to 41 and 48, one Codex review of the login code.
- [ ] Deploy with the switch `PS_FREE_LOGIN` off: nothing changes. Call all addresses.
- [ ] Check the tensor limit on the live site. Switch on. Call all addresses again without a login and with a free session of a new test address.
- [ ] The owner signs in on the new page and on his phone.

Way back: `PS_FREE_LOGIN` off and deploy; the landing page's Sign In leads to Cloudflare again.
