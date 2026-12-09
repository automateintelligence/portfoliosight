# Gate change: A-PS-06 (the provider budget ledger) is retired

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note; "keeping every leg that still describes live behavior". This note covers A-PS-06 only.

## Why

A-PS-06 pinned the Tiingo downloader's request budget: limits read from
`meta/provider_limits.json` (else 45/900/450 from the environment), requests counted per UTC hour
and day and unique symbols per month in `meta/budget.json`, a sleep to the next hour, a clean stop
at the daily or monthly limit, a resume, and the `measure-limits` probe.

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md`, section 1
decisions 1 and 2; section 9 P5; plan D3 table) ends the server's price fetching: "KS-001 fetches
no prices" and "Tiingo stops being a source". P5.1 removes `portfoliosight/data/budget.py`,
`portfoliosight/data/limits.py` and the Tiingo part of `portfoliosight/data/download.py`.

## Every leg, and what became of it

| A-PS-06 leg | Describes live behavior after P5? | Result |
|---|---|---|
| 1. hourly limit: sleep to the top of the next hour before the next call | no: no provider call is made on the server | retired |
| 2. daily limit: exit 0 with "daily budget spent", ledger shows the count | no | retired |
| 3. rerun the same day makes no call; next day continues at the 26th symbol | no | retired |
| 4. monthly unique-symbol limit | no | retired |
| 5. no limits file: env fallbacks 45/900/450 recorded | no | retired |
| 6. `measure-limits` probe writes `meta/provider_limits.json` | no | retired |
| must-not: a provider call beyond any limit | no provider calls exist | retired; the stronger rule, "the nightly opens no internet socket and takes no provider", is pinned in A-PS-30 (#224) |

No leg is kept, so the check cannot be kept in any form. Its manifest entry, its test file
(`test_a_ps_06_budget_ledger.py`, deleted) and its `.frozen` entry are removed. The assertions
source keeps a short "retired" stub under the same id and the id is not reused. The manifest
header and `INTERFACES.md` (the assertion count 68 becomes 67; the `meta/budget.json` shape and
`RateLimited` pins) say so.

## Not changed

- No stored data. `meta/budget.json` and `meta/provider_limits.json` stay in R2 as they are; no
  code reads or writes them after P5.1, and nothing deletes them.
- `portfoliosight/data/providers/base.py` (including `RateLimited`) stays, per plan P5.1.
- Every other check. A-PS-07 still calls `download.run`; its own gate change is the last commit
  of this PR.

Result: `conductor gate lint`: ok. `conductor gate verify` no longer lists A-PS-06 (entry
removed); the drift it already reported for other ids is unchanged.
