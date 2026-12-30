# Gate change: A-PS-39, A-PS-61 and A-PS-66 follow the site as it is now

Date: 2026-12-30. For the owner and the coordinator.

Approval: decision board PS-UI-Q22, yes. This is Marshal's call, not the owner's own word on this question.
Marshal's reason: the owner asked on 2026-12-30 to clear the technical questions, and Codex and Marshal agree.
The three follow changes the owner approved himself: the old link was removed (PS-UI-Q6), the tester login went
live (2026-12-27), the front page is public (PS-UI-Q17).

## What changed

| Check | Before | After | Weaker? |
|---|---|---|---|
| A-PS-39 | the link `/?k=<key>` sets a cookie, and that cookie opens the site | the right key in the link, and the cookie the link once gave, are refused at every address: no data, no cookie, no redirect. Only the header opens | No. Two ways in are gone. The compare in constant time is demanded for the header only, because nothing else is compared |
| A-PS-61 | the front page refuses everyone without a key | without a key the front page is the landing page: no app file, no address of data, no script but Cloudflare's own | Only for the front page, which the owner opened |
| A-PS-61, A-PS-66 | the key alone gets the data (the control) | the key and the live checks' test login get the data | No. The control only shows that there is data to protect |

Unchanged: the three data addresses in A-PS-61 refuse no key, a wrong key and a forged cookie; its two parts on
the settings; all other parts of A-PS-66.

## Each check fails when the site answers wrongly

- **A-PS-39:** with the removed code put back, all four parts fail. With only the link accepted again, all four
  fail. With only the old cookie accepted again, the three parts that send it fail.
- **A-PS-61,** against a stand-in for the site: fails when any one data address answers without a key, when a wrong
  key or a forged cookie opens one, when the front page is the app, carries data, names the API or is an error page,
  and when the test login gets no data.
- **A-PS-66, last part,** against the same stand-in: fails when the data request is sent to the login, gets the
  browser check, gets the preview page, or finds no portfolios.
- Without the test login in the environment both live checks fail. They do not skip.

## Fingerprint

Replaced in `.frozen`: the entries and test files of the three checks, and the claims file. `conductor gate
verify`: only these reported after the edit, intact after the refreeze. `conductor gate lint`: ok.

## Result (2026-12-30, devbox; A-PS-61 and A-PS-66 on the live site)

| Check | Before | After |
|---|---|---|
| A-PS-39 | 1 failed (all four parts) | 1 passed |
| A-PS-61 | 1 failed, 2 passed | 3 passed |
| A-PS-66 | 1 failed, 3 passed | 4 passed |
