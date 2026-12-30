# Change of three checks: Stress tests starts open

Date: 2026-12-29. For the owner. Part of PR #267.

Approval: the owner, 2026-12-29, in the UI session: approved the intro and Help design (question 1), and
"may I update the two checks that expect Stress tests to start closed, for that section only": yes
(question 2). The two checks are A-PS-41 (locked) and DoD-03 (`web/e2e/smoke.spec.ts`). The third, DoD-20 in the
same file: approved by the owner in the UI session on 2026-12-29 (PS-UI-Q12).

| Check | What changed | Why |
|---|---|---|
| A-PS-41 | `section-stress` must be open on load (it had to be closed), and its cards may show on the first screen. Tables, fund rows and the other three sections as before | Question 2 |
| A-PS-41, A-PS-42 | One setup line: the page opens as a returning visitor | Section 9 of the approved design: the checks of the first screen run as a returning visitor. No size limit and no expected value changes |
| DoD-03 | As A-PS-41. New: Stress tests must end inside the first screen | Question 2 |
| DoD-20 | `section-stress` must be open while the disclaimer shows (it had to be closed). Funds and Settings must be closed, as before | PS-UI-Q12 |

The other locked checks of the page (A-PS-34 to 37 and 43 to 53) pass unchanged, as a new visitor. A-PS-42 still
holds the phone's top bar at 48 px, so the section buttons are a second bar under it.
