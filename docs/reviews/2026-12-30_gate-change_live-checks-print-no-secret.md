# Gate change: the live checks print no secret, and A-PS-68 sends the test login

Date: 2026-12-30. For the owner and the coordinator.
Approval: Marshal, 2026-12-30, after #289: fix A-PS-68 the same way, and in one shared place if more than two checks
have the fault. Marshal's call, not the owner's own word.

## The fault

A failed check could print the site's key, the test login or another setting. pytest prints function arguments and
compared values. Playwright prints the headers of a request that failed. The fault is as old as the checks (2026-10-13).

Measured with made-up settings and a stand-in for the network that repeats all it gets (three kinds of answers, nothing
sent out). Before: 14 of the 15 live checks printed at least one setting: A-PS-13, 54 to 64, 67 and 68. Only A-PS-66
was clean. A-PS-61, mended in #289 for the key and the login, still printed the admin key when another program put it
in its output. After: none of the 15 prints a piece of eight characters or more.

## What was exposed

No file on the devbox holds a present secret: session records, archives, test folders and all worktrees were searched.
The git history was searched for the site's key. GitHub Actions has no workflow, run or secret in this repository.
Other machines were not searched. No change of the key is needed on this evidence; that decision is the owner's.

## The change

`tests/no_secret_printed.py` is the guard. When pytest loads it, it starts the same pytest again as a child process,
prints the child's output line by line through a filter, and ends with the child's exit code. So `-s`, exit handlers,
crashes and other programs pass the filter too. A signal to the guard ends the check, and what the check leaves
running ends with it. A setting is hidden by its name; only a list of public names is shown,
so a new setting is hidden until someone lists it. Wrapping each value was the first idea. It cannot stop Playwright,
which prints the header itself. A filter inside pytest was the second; the review found ways around it.

17 checks load it and name it in their command, so the gate locks it with them: the 15 above, A-PS-32 and A-PS-52 (both
search for leaked values). `tests/test_checks_print_no_secret.py` covers both gates: a check that names a secret setting
must load the guard or stand on a list. For the 28 on the list, every line that takes a setting was read: each uses a
made-up value or only names the setting.

A-PS-68 also sends the test login, for the portfolio list and both bursts. Every demand on the request limit is
unchanged. No other check changes in what it demands.

Limits: pieces under eight characters stay visible, and so does a secret that a program has encoded. Files are not
filtered: pytest's own report and log files are refused, and the browser checks write Playwright's report to a temporary
folder that they remove; after a crash it could stay on the disk. A check without the guard that passes all settings on
to another program could show some of them if that start itself fails; to close that, all checks would need the guard.

## Fingerprint

Replaced in `.frozen`: the 17 entries, their test files, the guard, and the claims file (A-PS-68's text).

## State of the live checks (2026-12-30, 13:43 PST)

| Check | Result |
|---|---|
| A-PS-55, 61, 66, 67 | pass |
| A-PS-68 | fails, see below |
| A-PS-56, 59, 60 | fail: they send the key without the test login and get 302 |
| A-PS-54, 57, 62, 63, 64 | not run; by their code they send the key without the test login |
| A-PS-13, 58 | not run |

**A-PS-68:** it sends 25 posts in the same moment, and all 25 passed the edge. The limit itself works: of 40 posts
spread over 7 seconds the edge stopped the 21st and all after it, as the rule says (20 in 10 seconds). The edge does not
count fast enough for posts that arrive together. The app's own limit held in both cases (5 accepted). **Open:** spread
the 25 posts over a few seconds. The claim "25 within 10 s" would stay as it is.
