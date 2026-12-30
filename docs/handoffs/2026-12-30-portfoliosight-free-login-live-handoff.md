# Handoff: PortfolioSight website, 2026-12-30 03:05 PST

Session: [PS] UI updates 2 -devbox. Orchestrator: Marshal. Main is 47a8658. Nothing is running and no change is
uncommitted.

## Live now

- Website version e5898dbc (02:37 PST), `PS_FREE_LOGIN` "on": who sends the form gets a 6-digit code by mail and
  the free app (#283, #284). Way back: "off" in `web/wrangler.jsonc`, then `make deploy-frontend` from main.
- Spec and plan: `docs/specs/2026-12-30-portfoliosight-free-login-design.md`, `docs/plans/` same name. Runbook: "The
  sign-in with a mailed code" in `docs/plans/2026-10-13-ks001-cloudflare-runbook.md`.
- The selected mix returns to the efficient frontier (#281). The live page checks are right again (#282).
- Checked after the deploy: `smoke_preview.sh` 7 of 7, 11 page checks, closed addresses closed, tensor limit works.

## Do next, in this order

1. **10:45 PST, full Python suite with #280:** worktree `/home/jeff/programming/ps-secrets-guard`, merge main into the
   branch first, run through `~/.local/bin/suite-slot`. Green and no open thread: merge #280 (Marshal authorised it).
   Until it is merged and present on a machine, nobody runs `scripts/ks001_secrets.sh` there: it would cut the
   server's settings file from about 25 settings to 4. The full suite has not run since #265.
2. **Jeff's sign-in tests (open):** did the code arrive in his mailbox; does the support desk's confirmation say
   "Hello" with the requester's address and go to that address. Write the result into #284. No code: read the Worker's
   log for "sign-in: mail service answered".
3. **Mail limits, after his tests:** 20 requests and 20 codes a day for one network now (they were 3 and 10; he met the
   limit while testing). Set a lasting value and tell him. The totals hold: 200 codes a day for all, 200 more for
   browsers that signed in before, 200 form requests, 10 codes an hour for one address. New since #283: a new request
   makes the support desk write to the typed address, so up to 200 more mails a day. Decide whether one address needs
   a daily limit of its own. Places: `web/worker/accessRequests.ts:30`, `web/worker/freeLogin.ts:24`, their tests, both specs.
4. **Locked check A-PS-66:** it fails live, because `/`, `/pricing` and the two pictures have no browser check since
   PS-UI-Q17 (a). Own small PR with a gate-change note that names PS-UI-Q17 and "delegated, Marshal". Change only that;
   the check stays demanded on the closed addresses and on sending the form. Stop if anything else would get weaker.
5. **Locked check A-PS-39:** red on main, because it tests the old key link. Do not change it. Send Marshal one plain
   question for Jeff.
6. **Issue #275:** DoD-01 timed out once after a deploy; the cause is not found. The issue lists what was checked and
   the next two steps.
7. **Sidebar test** `web/e2e/local/app.spec.ts:295`: the Funds sidebar ends at 907 px, the limit is 900. It failed
   before #281 too. The cause was not looked for.
8. **Issue #279:** `ks001_secrets.sh` must change single lines.
9. **Help text:** the app's Help (`web/src/help/pages.ts:145`) still has the old $100 text; the pricing card says
   "Everything with the $20 plan, plus:". Jeff was told; he did not ask for the change.

## Waits on Jeff

- **PS-UI-Q21, starting mix of the TSP example:** a what all TSP savers hold together (April 2026), b the L 2050 fund, c
  20% each. The figures come from a web search: check them at the source before use. Then `data/presets.json`, its
  tests, the live check DoD-11 and one rule of locked check A-PS-31 (own PR, gate-change note). Live only with the next
  server update (`docs/plans/2026-12-24-laptop-sync-and-site-update-runbook.md`, phase 3).
- PS-UI-Q20 is answered: n, the form gets no further question. Do not propose another.
- He copies the new settings file to his laptop (the keys changed on 2026-12-30), deletes his test requests in
  `/admin/requests` (Delete now also ends that person's access), and sends the email to his friend himself.

## Clean up when the work is quiet

From the main checkout: `python3 ~/.claude/scripts/worktree-cleanup.py --prs`, read the list, then `--apply`. Merged
worktrees in `/home/jeff/programming`: ps-free-login, ps-free-on, ps-smoke-signed-in, ps-frontier-snap, ps-public-check,
ps-login-cookie, ps-stress-arrow, ps-page-feedback, ps-sign-out, ps-intro-help, ps-pricing, ps-pricing-build,
ps-gtm-review. The first seven hold an untracked link `web/node_modules` to ps-pricing-build: remove the links first,
ps-pricing-build last. Keep ps-secrets-guard until #280 is merged.

## Rules learned

- A live check or script never prints an error object or headers: a crash printed keys on 2026-12-30.
- The mock server keeps its switches between browser test files: a new file resets it first.
- Jeff's own request for a small site change is his yes to merge and deploy it after tests and review.
