# Pricing page and "Request access" form: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a stranger opens `portfoliosight.ai/pricing` without a login and sends a request; the owner gets an email and a list.

> **Changed 2026-12-30** (spec section 8): the owner put a landing page at `/`. There is no second Cloudflare application: the login covers `/login`, `/api` and `/admin` only (`scripts/cloudflare_access.py`), the form posts to `/request-access`, and task 4 below was replaced by that. Way back: `scripts/cloudflare_access.py --apply --whole-site`.

**Architecture:** the Worker renders the page and handles the form itself, before its login gate, for two exact paths. A new Durable Object keeps the requests. A second Cloudflare Access application with a bypass rule opens the same two paths at the edge. The owner's list is on a third address that stays behind the login.

**Tech stack:** Cloudflare Worker (TypeScript), SQLite Durable Object, vitest with sql.js, Playwright, Python (`scripts/cloudflare_access.py`). No new dependency.

**Spec:** `docs/specs/2026-12-29-portfoliosight-pricing-page-design.md`

## Global constraints

- Open without a login: `GET`/`HEAD /pricing` and `POST /api/access-requests`, exact path, nothing else.
- Text on the page: spec section 2, word for word. No date, no promise, no "buy".
- Stored: email, version, situation, source, day. Never stored or logged: network address, portfolio, browser details. Never log an email address.
- Limits: body 2 KB; 3 requests a UTC day for one visitor network; 200 a UTC day in total.
- An email address is never in a URL.
- Modules under `web/worker/` load in plain Node: nothing imported from `cloudflare:*`.
- No existing locked check changes. No tester address in the repo.

## Review focus

1. A browser sends `Origin: null` when the page's referrer policy is `no-referrer`: every real form would be refused. The page uses `same-origin` (task 2).
2. An address typed with capitals or a space at the end is the same person (task 1).
3. A person whose request is refused keeps what they typed, and markup in it is shown as text (task 2).
4. The list opened in a spreadsheet: a cell that starts with `=`, `+`, `-` or `@` must not run as a formula (task 3).
5. The page reloaded after sending must not send again (task 2).

## Files

| File | Job |
|---|---|
| Create `web/worker/accessRequests.ts` | field lists, parsing, the `AccessRequests` store |
| Create `web/worker/pricing.ts` | the public page and the form's POST |
| Create `web/worker/requestsAdmin.ts` | list, CSV, delete |
| Modify `web/worker/share.ts` | one `sendMail` used by shares and by the notice |
| Modify `web/worker/index.ts`, `web/wrangler.jsonc` | routes, binding, migration `v3` |
| Modify `scripts/cloudflare_access.py` | the public application and its bypass policy |
| Modify `web/src/help/pages.ts` | link to the page |

---

### Task 1: The store

**Files:** create `web/worker/accessRequests.ts`; test `web/tests/worker-access-requests.test.ts` (SQLite helper as in `worker-ticker-requests.test.ts`).

**Interfaces, produces:**

```ts
export const VERSIONS = { free: "Free", y20: "$20 a year", y100: "$100 a year" } as const;
export const SITUATIONS = { new: "I am choosing investments for a new account", change: "I want to change how an account I already have is invested", several: "I have several accounts and want to see them as one portfolio", retired: "I am near or in retirement", other: "Something else" } as const;
export const SOURCES = { friend: "A friend or family member", jeff: "Jeff", search: "A search", post: "A post", other: "Other" } as const;
export type AccessRequest = { email: string; version: keyof typeof VERSIONS; situation: keyof typeof SITUATIONS; source: keyof typeof SOURCES };
export type AccessRequestRow = AccessRequest & { id: number; day: string };
export type RecordResult = "new" | "repeat" | "limited" | "failed";
export function parseAccessRequest(form: URLSearchParams): AccessRequest | null;
export function recordAccessRequest(ns: DurableObjectNamespace, ip: string, r: AccessRequest): Promise<RecordResult>;
export function listAccessRequests(ns: DurableObjectNamespace): Promise<AccessRequestRow[] | null>;   // null: store not reached
export function deleteAccessRequest(ns: DurableObjectNamespace, id: number): Promise<boolean>;
export class AccessRequests { constructor(state: DurableObjectState, env: unknown); fetch(request: Request): Promise<Response>; }
```

- [ ] **Step 1: failing tests**
  - `parseAccessRequest`: `" Ann@Example.COM "` gives `ann@example.com`; null for a bad address (`isBareAddress` of `share.ts`), an unknown version, situation or source, a missing field, a field sent twice.
  - Store: first request `"new"`; same email and version again `"repeat"` and still one row with its first day; same email, other version: `"new"`, two rows.
  - Limits: the 4th request of one network on one UTC day is `"limited"` and stores nothing, also for two addresses of one IPv6 /64; allowed again the next day. The 201st of a day from anyone is `"limited"`. A repeat counts toward the visitor's 3.
  - After a request of a later day, a dump of all tables holds no hash and no salt of the day before. No dump ever holds the network address.
  - A namespace that throws gives `"failed"`, `null`, `false`; the captured log lines contain no `@`.
  - Delete: true and the row is gone; an unknown id: false.
- [ ] **Step 2:** `cd web && npx vitest run tests/worker-access-requests.test.ts --maxWorkers=2`: FAIL, module missing.
- [ ] **Step 3: implement.** Table `access_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, email, version, situation, source, day, UNIQUE(email, version))`, table `visits (day, visitor)`, table `day_salt`. Use `visitorNetwork` and the salted day hash of `tickerRequests.ts` (export its `sha256Hex`). Check and write without an `await` between them. Rows are listed newest first.
- [ ] **Step 4:** same command: PASS. **Step 5:** commit.

### Task 2: The page, the form and the open door

**Files:** create `web/worker/pricing.ts`; modify `web/worker/index.ts`, `web/worker/share.ts` (split `sendShareMail`), `web/wrangler.jsonc`; test `web/tests/worker-pricing.test.ts`, `web/tests/worker-routing.test.ts` (add only).

**Interfaces:** consumes task 1. Produces:

```ts
export function sendMail(env: ShareEnv, mail: { to: string; subject: string; text: string; html: string }, label: string): Promise<boolean>; // share.ts
export function pricingPage(request: Request): Response;                                                                             // pricing.ts
export function handleAccessRequest(request: Request, env: PricingEnv, ctx: ExecutionContext): Promise<Response>;                     // pricing.ts
export function isOpenRoute(method: string, pathname: string): boolean;                                                            // pricing.ts
```

- [ ] **Step 1: failing tests**
  - `GET /pricing` with no credential, `PS_LOGIN` "access" and also with the preview gate: 200, HTML with the three versions, "Planned, not built" twice, the text of spec section 2; no `<script`; no link or file from `/assets`.
  - Headers: `content-security-policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`, `referrer-policy: same-origin`, `cache-control: no-store`, `x-content-type-options: nosniff`.
  - `/pricing?version=y20`: that version is chosen; an unknown value: Free is chosen and the value is not in the page.
  - A valid POST: 303 to `/pricing?sent=1#request`; that page says "Thank you. We read every request and will write to you." New, repeated and tester addresses give equal status, headers and body.
  - Hidden field `website` filled: the same 303, nothing stored, no email.
  - Refused, each with nothing stored: other, missing or `null` Origin 403; other content type 415; over 2 KB 413; bad field 400 with the form filled in again and `"><b>` shown as text; limit 429 "You have sent 3 requests today, or we have reached today's limit. This one was not saved. Please try again tomorrow."; store failure 503 "Your request was not saved. Please try again later." (F1).
  - Notice: one email to `SHARE_REPLY_TO` for `"new"`, none for `"repeat"`; it holds version, situation, source and `https://portfoliosight.ai/admin/requests`, not the address. Mail failure: still 303, request stored.
  - M1, no credential, each refused exactly as today and never sent to `ASSETS`, the API or R2: `/`, `/pricing/`, `/PRICING`, `/pricing/x`, `/pricing%2F`, `/%70ricing`, `/pricing/../api/presets`, `/assets/x.js`, `/api/presets`, `/api/share`, `/admin/requests`, `POST /pricing`, `GET /api/access-requests`, `POST /api/access-requests/`.
- [ ] **Step 2:** run both files: FAIL.
- [ ] **Step 3: implement.** In `index.ts`, after the host check and before the gate, `isOpenRoute` compares method and raw `url.pathname` with a two-entry list. The notice goes out with `ctx.waitUntil` after the row is stored. Binding `ACCESS_REQUESTS`, class `AccessRequests`, migration `{ "tag": "v3", "new_sqlite_classes": ["AccessRequests"] }`. The page uses the colors and system font of the login refusal page in `access.ts`; three columns, one column under 720 px; buttons and fields at least 44 px high; a label for each field.
- [ ] **Step 4:** both files, `worker-share`, typecheck, lint, then locked checks A-PS-39 and A-PS-40: PASS. **Step 5:** commit.

### Task 3: The owner's list

**Files:** create `web/worker/requestsAdmin.ts`; modify `web/worker/index.ts`; test `web/tests/worker-requests-admin.test.ts`.

**Interfaces, produces:** `export function handleRequestsAdmin(request: Request, env: AdminEnv & { ACCESS_REQUESTS: DurableObjectNamespace }): Promise<Response>` for `/admin/requests`, `/admin/requests.csv` and `POST /admin/requests/delete` (form field `id`).

- [ ] **Step 1: failing tests**
  - Signed in but no admin cookie: 404 for all three, and the store is not asked. No login: refused as every page.
  - Admin: count for each version and each version by source, then the rows; markup in a value is shown as text; store not reached: 503.
  - CSV: header `day,version,situation,source,email`; quotes doubled; a cell that starts with `=`, `+`, `-` or `@` gets a leading `'`; `content-disposition: attachment`; `cache-control: no-store`.
  - Delete: right Origin 303 to the list and the row is gone; wrong Origin 403; GET 404.
- [ ] **Step 2:** FAIL. **Step 3:** implement; routed after the gate and after `adminLink`. **Step 4:** PASS, typecheck, lint. **Step 5:** commit.

### Task 4: The second Cloudflare application

**Files:** create `scripts/cloudflare_public_page.py` (a separate script, so a change to the login list never touches the public page); modify `scripts/cloudflare_access.py` (accepts that one application), `web/e2e/smoke-lib.ts` (the same exception in the live check), `docs/plans/2026-10-13-ks001-cloudflare-runbook.md`; tests `tests/deploy/test_cloudflare_public_page.py`, `web/tests/smoke-lib.test.ts`.

**Interfaces, produces:** application `PortfolioSight public` with exactly the URIs `portfoliosight.ai/pricing` and `portfoliosight.ai/api/access-requests`; policy `PortfolioSight public pages` (`decision: bypass`, include everyone); settings `PS_ACCESS_PUBLIC_APP_ID`, `PS_ACCESS_PUBLIC_POLICY_ID`.

- [ ] **Step 1: failing tests**
  - Dry run prints both new resources and writes nothing. Apply creates policy, then application. A second apply changes nothing. `--close` deletes the application only.
  - `refuse_covering_apps` accepts the application only with the recorded id, our name and exactly the two URIs. It still refuses: a third path, `portfoliosight.ai/*`, the apex, `www.`, `api.`, the right paths under another id.
  - The login application's body is unchanged. A bypass policy linked to the login application is refused.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/deploy/test_cloudflare_public_page.py tests/deploy/test_cloudflare_access.py -q`: FAIL. **Step 3:** implement. **Step 4:** PASS, then ruff and pyright. **Step 5:** runbook text; commit.

### Task 5: Link, browser tests, pictures

**Files:** modify `web/src/help/pages.ts:133-142`, its unit test, `web/e2e/preview.spec.ts` (the live check; the frozen check A-PS-65 allows only DoD-01 to 31 in `smoke.spec.ts`), `README.md`, `ROADMAP.md`; create `web/e2e/local/pricing.spec.ts` (serves the Worker's page HTML, no network).

- [ ] **Step 1: failing tests**
  - "Free and planned versions" in Help has a "See pricing" button that opens `/pricing`.
  - The top bar has a "Pricing" item that opens `/pricing`, at each width and in each look (owner, 2026-12-29). `web/src/App.tsx` changes for it.
  - At 390, 1024 and 1366 px: no sideways scroll; each "Request access" goes to the form with its version chosen; the form can be filled and sent with the keyboard.
  - Live, no login token, once opened: `GET /pricing` 200; a JSON POST 415 with the Worker's own answer (proves the door without storing); `/`, `/api/presets`, `/pricing/x` and `/admin/requests` do not answer 200 (M1).
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS. **Step 5:** pictures at 390 and 1366 px, empty, filled, sent and refused, to the owner. Commit.

### Task 6: Review and go live

- [ ] Codex loop, `make ci-local` or lint, typecheck and tests, full Python suite in a slot from Marshal, bot threads.
- [ ] The owner sees the pictures and says yes to the merge and to opening the door.
- [ ] Merge, `make deploy-frontend`. The login still covers everything.
- [ ] `scripts/cloudflare_public_page.py --dry-run`, then `--apply`; add the two ids it prints to the settings file.
- [ ] `scripts/smoke_preview.sh` and the smoke test. If any other path answers without a login: delete the public application at once, which closes the door, and report.
- [ ] The owner sends one real request from a phone without a login, gets the email, sees it in the list and deletes it (S1, S2).

Way back: `scripts/cloudflare_public_page.py --close` (the page closes, the rows stay), then `npx wrangler rollback`. Cloudflare may refuse a rollback across the new store's migration; then deploy the commit before it with the binding kept.
