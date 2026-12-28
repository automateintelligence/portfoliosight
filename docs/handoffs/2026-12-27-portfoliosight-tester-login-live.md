# Status: tester login live (2026-12-27)

Session: [PS] UI updates 2 -devbox. Replaces `docs/handoffs/2026-12-22-portfoliosight-tester-login-status.md`.

- Live 2026-12-27 09:15 PST: Worker version dcced954, main ca28fc7 (PR D, #249). Access app `PortfolioSight`
  on `portfoliosight.ai` only; policies `Smoke tests` (1 service token) and `Testers` (2 addresses); session 720h.
  Ids, AUD, team domain, token and tester list are in `~/.secrets/portfoliosight.env` (backup `.bak-20261227090813`).
- Service token `portfoliosight-smoke` created by API 2026-12-27, expires 2027-12-27 (rotate before; runbook step 3).
- Worker secrets `PS_ACCESS_TEAM_DOMAIN`, `PS_ACCESS_AUD` set.
- `smoke_preview.sh`: 6/6 passed, including the four login cases. `smoke.sh`: 41 passed, 4 failed; DoD-31 fixed (#252);
  DoD-26, 27, 28 are outdated checks, taken by [PS] RESEARCH: Finish diversification 4.
- Merged today: #249, #251 (issue #234), #252. Open: #250 (PR E, retire `?k=`) waits for the owner to declare the
  rollout done; then task 5.2 (dated notes) and the runbook's `?k=` lines.
- Rollback: `cd web && npx wrangler rollback`, or delete the Access app in the Zero Trust dashboard.
- Runbook record lines for steps 3-6 are not filled in yet.
