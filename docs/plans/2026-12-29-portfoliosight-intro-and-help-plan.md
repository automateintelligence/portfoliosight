# PortfolioSight intro and Help: plan

Spec: `docs/specs/2026-12-29-portfoliosight-intro-and-help-design.md` ("spec"). Status: draft; no
code before the owner approves the spec. One pull request, branch `web/intro-help`, tests first in
every task. Website only: the API is not changed or deployed.

## Task 1: the text (spec 4)

- [ ] `web/tests/copy.test.ts`: the forbidden-word and account-word checks also cover every help
  string; the diversification text is exact; the welcome says what an allocation is and no text gives an example split; button names in
  the text are the ones the page uses.
- [ ] `web/src/help/pages.ts`: the welcome and the five steps as data.

## Task 2: "Start with an empty list" (spec 7)

- [ ] `web/tests/funds.test.tsx`: the button empties the draft and leaves the chart alone;
  Recalculate stays off under two funds; the amounts' unit is kept.
- [ ] `web/src/sections/Funds.tsx`, `web/src/copy.ts`.

## Task 3: the panel and Help (spec 2, 5, 6)

- [ ] New `web/tests/help.test.tsx`: Help opens the topics; Back, Next, Done; Escape and focus; the
  section buttons open their sections; {n} is the visitor's limit.
- [ ] `web/src/help/HelpPanel.tsx`; `web/src/App.tsx` (Help button, the panel beside `main` and the
  sections, Funds below the chart from 1024 to 1439 px while the panel is open); `web/src/styles/app.css`.

## Task 4: the welcome (spec 2, 5)

- [ ] `web/tests/help.test.tsx`: new and returning visitor; Skip, Done and close save the mark;
  refused storage; the panel opens by itself once; no focus is taken.
- [ ] `web/src/help/Welcome.tsx`, `web/src/App.tsx`.

## Task 5: the top bar and the Stress tests strip (spec 8)

- [ ] `web/tests/sections.test.ts`, `web/tests/stress.test.ts` and page tests: the four buttons are in the
  bar; the strip shows three crises for both mixes, follows the sliders, marks a partial mix and shows no
  number for a mix that mostly did not exist.
- [ ] `web/src/App.tsx`, `web/src/sections/Stress.tsx`, `web/src/controls/ThemeSwitch.tsx`,
  `web/src/styles/app.css`. The buttons keep their test names (`chip-...`).
- [ ] With the owner's yes only: A-PS-41 and DoD-03 expect Stress tests to start open.

## Task 6: a portfolio keeps its name (spec 9)

- [ ] `web/tests/reducer.test.ts`, `web/tests/url.test.ts` and a Settings test: Reset limits on Example
  Portfolio 2 gives the general rule and keeps the name, also after a reload; "%" on Example Portfolio keeps the name, also after a reload;
  an edited amount or fund still makes a custom portfolio. Existing tests stay as they are.
- [ ] `web/src/sections/Settings.tsx`, `web/src/state/store.ts`, `web/src/state/url.ts`. The Worker reads the
  same address code, so its share tests run too.

## Task 7: in a real browser

- [ ] `web/e2e/local/`: existing tests start as a returning visitor (setup only; no expected value
  changes). New: S1 to S3, S5, S6 and M1 at 1024, 1280, 1440, 1920 and 390 px in all four themes, no sideways
  scroll, touch targets at least 44 px. `web/e2e/smoke.spec.ts` also starts as a returning visitor.
- [ ] Screenshots at each width for the owner.

## Task 8: finish

- [ ] Demo spec 3.1, 3.3, 3.4 and 8.1 point to the spec; `ROADMAP.md` lists the intro.
- [ ] Codex review, lint, typecheck, all web tests, the local browser tests. Merge and deploy on the
  owner's word. Way back: `cd web && npx wrangler rollback`.
