# PortfolioSight access levels by login email: plan

Spec: `docs/specs/2026-12-29-portfoliosight-access-levels-design.md` ("spec"). Status: approved
by the owner on 2026-12-29. One pull request, branch `login/access-levels`, tests first in
every task.

## Task 1: the two files and the script (spec 2, 3)

- [x] `tests/deploy/test_cloudflare_access.py`: comments, blank lines and letter case; a missing
  file, a bad line and an address in both files refuse before any write and print no address;
  `PS_ACCESS_EMAILS` still set refuses; the policy holds the domains and both files' addresses; the
  secret goes to `wrangler` on stdin and never in an argument or the output; an empty `full.txt`
  writes a single comma; `--dry-run` starts no `wrangler`; a failed secret write gives a non-zero
  exit and says what was applied.
- [x] `scripts/cloudflare_access.py`: read the files in place of `PS_ACCESS_EMAILS`; write
  `PS_FULL_EMAILS` after the Access resources.
- [x] `web/e2e/smoke-lib.ts`, `web/e2e/preview.spec.ts` and `scripts/smoke_preview.sh` name the old
  setting: the check of the live Access policy takes its expected rules from the files.

## Task 2: the Worker (spec 4)

- [x] `web/tests/worker-access.test.ts`, `web/tests/worker-admin.test.ts`: spec S1, S2, F1, F2, F3,
  M1, M2; the service token is never full; the admin cookie wins; `PS_LOGIN=off` gives no full;
  every existing admin and public case unchanged.
- [x] `web/worker/access.ts` (return the email), `web/worker/admin.ts` (the tier `full`),
  `web/worker/index.ts` (pass the verified email to the four places that ask for the tier).
- [x] `web/tests/bundle-hygiene.test.ts`: `PS_FULL_EMAILS` never appears in the page bundle.

## Task 3: the page (spec 5)

- [x] Page tests: `full` with 100 shows "Up to 100 funds." and no "Admin" tag.
- [x] `web/src/api/http.ts`: the tier schema and type gain `full`.

## Task 4: documents, in the same pull request

- [x] Login spec 4.11 and 4.12, engines spec 6.2 and the runbook's step 4a point to the two files;
  the runbook gains "change a person's level".

## Task 5: review, merge, rollout (spec 8)

- [x] Codex review, lint, typecheck, the web tests and the targeted Python tests; the full Python
  suite in the machine's shared slot. Merge on the owner's word.
- [x] Rollout steps 1 to 3 of the spec, 2026-12-29 (Worker d92abce8). A sign-in by a person on the full
  list is still to be seen: the smoke tests cannot enter a login code.
