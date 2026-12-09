# Gate change: A-PS-10 allows FRED's host

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q3, answer b, 2026-12-09 02:31 PST): "Add FRED's
host to A-PS-10's allowed list. That is a locked-check change on his word, in its own commit with
its note."

Why: `scripts/freeze_fixed_risk_inputs.py:93` names FRED's URL
(`https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}`; the research input freezer reads
the series `CPIAUCNS` and `DGS10` with it). A-PS-10 allowed four hosts in code under
`portfoliosight/data|engine|api|jobs` and `scripts/`, comments included, so its static leg failed
on `main` since the fixed-risk experiment PR of 2026-11-11.

## What changed in the check

Allowed hosts of A-PS-10's static leg:

- Before: `api.tiingo.com`, `www.tsp.gov`, `api.mailchannels.net`, and any
  `<name>.r2.cloudflarestorage.com`.
- After: the same four, and `fred.stlouisfed.org`, an exact host name.

## Every gate file changed

| Gate file | Before | After | Why the new form is not weaker |
|---|---|---|---|
| `tests/test_a_ps_10_allowed_hosts_and_redaction.py` | `ALLOWED_HOSTS` has three exact hosts (R2 by suffix); docstring says four allowed hosts | `ALLOWED_HOSTS` adds `fred.stlouisfed.org`; docstring says five; `test_host_parser_examples` also pins the FRED URL as allowed and `fred.stlouisfed.org.evil.example` and `research.stlouisfed.org` as refused | Exact host match as before: no wildcard, no suffix, no pattern. One host more, and two refused look-alikes pinned. |
| `manifest.yaml` (A-PS-10 claim) | names four hosts | names the same four and `fred.stlouisfed.org` | Text matches the test. |
| `docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` (A-PS-10 index line, heading, claim) | "Tiingo, tsp.gov, R2 and MailChannels"; four hosts | "Tiingo, tsp.gov, R2, MailChannels and FRED"; five hosts | Text matches the test. |
| `INTERFACES.md` (encoding decisions, A-PS-10 bullet) | "one of the four allowed hosts" | "one of the five allowed hosts" | Text matches the test. |
| `.frozen` | A-PS-10 entry `ab48b9a8...`, test-file digest `18fce540...` | `11fd01b7...`, `249e6906...` | Tamper evidence. Only the A-PS-10 entry moved; computed with the conductor's own digest functions. |

## Left as they are, on purpose

- A-PS-10's scope (the five directories, the two excluded files), the `yfinance` and `qse.env`
  rules, the exact-host rule, the log leg (no key in Tiingo adapter logs): untouched. Any other
  host in scope still fails (checked with a scratch edit of the freezer: a look-alike of FRED's
  host and `example.org` both fail).
- `tests/test_hygiene.py`: untouched. It keeps three exact hosts plus the R2 suffix, and still
  excludes `scripts/freeze_fixed_risk_inputs.py` from its scan (`EXCLUDED_FILES`, lines 17-21).
  That exclusion is now no longer needed for the host rule; removing it is not part of this
  decision.
- The other 67 `.frozen` entries, and the assertions-source digest: untouched. Before this change
  `conductor gate verify` already reported drift for 14 other assertions (A-PS-30, 31, 35, 36, 38,
  41, 46, 47, 48, 51, 53, 56, 57, 62) and the assertions source, from gate changes made after the
  last re-freeze (2026-11-11). The output is the same 24 lines before and after this change and has no
  A-PS-10 line. A full re-freeze would accept those other changes too; it is a separate owner
  decision.

## Checks run

- Before (`main` at `52c48da`): `pytest assertions/.../test_a_ps_10_allowed_hosts_and_redaction.py
  tests/test_hygiene.py`: 1 failed, 5 passed. The failure is `test_static_scan_of_scoped_modules`:
  `scripts/freeze_fixed_risk_inputs.py:93: host fred.stlouisfed.org`.
- After: the same command: 6 passed. The manifest's own command (inner run, no conftest): 3 passed.
  `conductor gate lint`: ok.
