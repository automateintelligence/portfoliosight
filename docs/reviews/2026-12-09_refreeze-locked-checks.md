# Re-freeze of locked checks: which drifted checks were frozen and why

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q13, answer a, 2026-12-09): open the small refreeze
PR that lists, for each of the 14 drifted checks, the gate-change note that changed it; merge it
after its checks pass; it is approved now. Why: `conductor gate verify` reports drift for checks
changed after the last re-freeze (2026-11-11), so a new unapproved edit would hide among the known
ones.

Rule applied. A check is frozen only if every change to its test file or its manifest entry since
it was last frozen has an approval that can be pointed to: a gate-change note in `docs/reviews/`, or
a PR whose body records the owner's word. A check with any change that has neither stays drifted.
Nothing was guessed.

Result: 5 of the 14 checks are frozen (A-PS-36, 38, 41, 46, 51). 9 checks and the assertions
source stay drifted because at least one of their changes has no recorded approval.

## Why the baseline is not simply "2026-11-11"

The 2026-11-11 freeze (#190, `c870a84`) recorded the hashes of A-PS-27, 30, 50, 56 and of the
assertions source from the #190 branch (commits `70dd7bd` and `99a31f8`, never on `main`).
#194 (`dc71369`) had merged to `main` two hours earlier and edited the same files, so the squash
result on `main` differs from what #190 froze. A-PS-30, A-PS-56 and the source were drifted from the
moment #190 landed. For each check the changes below are counted from the state its current
`.frozen` hash describes, checked by hashing the file (and the manifest entry, with conductor's own
`_entry_digest`) at every commit on `main`'s first-parent history.

## Every change since each check was last frozen

Approval column: the note or the PR body that records the owner's word. "none found" means no note
in `docs/reviews/`, no PR body with the owner's word for that gate change, and no direct record.

| Check | Commit, date, PR | Approval | What changed |
|---|---|---|---|
| A-PS-30 (entry, test) | `dc71369` 2026-11-11 #194 | none found: body says "Gate counts 12 to 18 tensors, 2 to 3 presets" and ".frozen not regenerated (owner step)"; no owner word on the gate change | claim 12 to 18 keys; test builds the third preset research2003 (18 tensors, 3 presets) |
| A-PS-30 | `c870a84` 2026-11-11 #190 | `docs/reviews/2026-10-16_gate-change_engine-garch.md` (A-PS-30 rows) | each real preset tensor must declare schema 3 and validate against `load_schema(3)` |
| A-PS-30 | `f882b9e` 2026-11-14 #198 | none found: body names A-PS-30 as covering the new key; no owner word | adds `last_close_date == D_G` check on each fund |
| A-PS-31 (entry, test) | `dc71369` 2026-11-11 #194 | none found (as above) | presets endpoint: two presets to three; research2003 "Example Portfolio 2", 19 holdings, limits, equal percent mix, hash of its requested policy |
| A-PS-35 (test) | `b00cc86` 2026-11-11, no PR | none found: direct commit to `main`, no note | docstring and one comment: "menus" to "portfolios" (text only) |
| A-PS-36 (entry, test) | `d75b915` 2026-11-14 #201 | PR #201 body: "Gate ... edited on the owner's direction" (owner direction 2026-11-11) | `d` is a number, default 0; no `d` and `d=auto` decode to 0; example link `d=0`; claim text |
| A-PS-36 | `47f30a4` 2026-11-25 #212 | PR #212 body: "owner approved on 2026-11-17 via the orchestrator" | allowed key set gains `nl`; generator makes hidden-line states; one new test |
| A-PS-38 (test) | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | canonical shared link `d=auto` to `d=0` |
| A-PS-41 (entry, test) | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | markers are exactly `point-selected` and `point-current` (open circle retired); claim text |
| A-PS-46 (entry, test) | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | opens at 0; ENB read from `div-word`; `div-reset` and any "Back to" button absent at 0, after a move, after Home or End; claim text |
| A-PS-47 (entry, test) | `60c66f3` 2026-11-11, no PR | none found: direct commit to `main`, no note | "highest found on this menu" to "this portfolio" in docstring and pattern |
| A-PS-47 | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | word thresholds replaced by the "spreads risk over the equivalent of N independent bets" line; unit leg calls `diversificationLine`; claim text |
| A-PS-48 (entry, test) | `7aa6fb1` 2026-11-07 #188 | none found: body lists the A-PS-48 edit; no owner word | plain-label list: "The mix you entered" to "Your starting mix" |
| A-PS-48 | `60c66f3` 2026-11-11, no PR | none found (as above) | "Same menu, different years" to "Same portfolio, different years" |
| A-PS-48 | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | "bets" allowed only inside "independent bets"; "Optimized", "Average", "Fair", "Poor" forbidden; claim text |
| A-PS-51 (test) | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | `d` moves above 0 (not from `auto` to a decimal); the diversification line template |
| A-PS-51 | `47f30a4` 2026-11-25 #212 | PR #212 body (owner approved 2026-11-17) | key list gains `nl` (one token) |
| A-PS-53 (test) | `60c66f3` 2026-11-11, no PR | none found: direct commit to `main`, no note | "(menu of N)" to "(portfolio of N)" in the expected sentence and pattern |
| A-PS-56 (entry, test) | `dc71369` 2026-11-11 #194 | none found (as above) | claim: three presets; test expects preset ids guide2017, research2003, tsp and 18 tensor URLs |
| A-PS-56 | `c870a84` 2026-11-11 #190 | `docs/reviews/2026-10-16_gate-change_engine-garch.md` (A-PS-56 rows) | each tensor validated against the contract its own `schema` names |
| A-PS-57 (entry, test) | `dc71369` 2026-11-11 #194 | none found (as above) | claim and test: 12 to 18 preset tensors |
| A-PS-62 (test) | `b00cc86` 2026-11-11, no PR | none found: direct commit to `main`, no note | two failure messages: "31-fund menu" to "31-fund portfolio" (text only) |
| Assertions source | `dc71369` 2026-11-11 #194 | none found (as above) | counts 12 to 18, 2 to 3 presets (21 lines) |
| Assertions source | `b00cc86` 2026-11-11, no PR | none found (as above) | "N-fund portfolio" wording (4 lines) |
| Assertions source | `c870a84` 2026-11-11 #190 | `docs/reviews/2026-10-16_gate-change_engine-garch.md` | A-PS-56 claim and setup name the contract chosen by the document's `schema` (8 lines) |
| Assertions source | `d75b915` 2026-11-14 #201 | PR #201 body (owner direction 2026-11-11) | A-PS-36, 38, 41, 46, 47, 48, 51 text (101 lines) |
| Assertions source | `4fa6dad` 2026-11-14 #200 | PR #200 body: "owner direction 2026-11-11" for the Funds "Sort by" drop-down | adds assertion A-PS-70 (index and section); it has no manifest entry or test yet |
| Assertions source | `47f30a4` 2026-11-25 #212 | PR #212 body (owner approved 2026-11-17) | A-PS-36 key set and `nl` meaning (8 lines) |
| Assertions source | `1c69f27` 2026-12-09 #222 | `docs/reviews/2026-12-09_gate-change_a-ps-10-fred-host.md` (PS-Div-Q3 b) | A-PS-10 allows `fred.stlouisfed.org` |

## Frozen in this change

Only these entries of `.frozen` changed (lines 214, 216, 228, 244, 246, 274, 276, 306):

| Check | Why every change is approved | `.frozen` entry before | after | test-file digest before | after |
|---|---|---|---|---|---|
| A-PS-36 | #201 and #212, both on the owner's word | `5d465cf8...` | `2b2425ff...` | `b08bee66...` | `9f1eee13...` |
| A-PS-38 | #201 | unchanged `99cac40d...` | | `71ed306d...` | `2f99dd0b...` |
| A-PS-41 | #201 | `bd2ef3a1...` | `8d8fb4f8...` | `45ba1104...` | `bd9a105d...` |
| A-PS-46 | #201 | `bbff7e80...` | `58613eca...` | `c9d5ccca...` | `48fb8d7a...` |
| A-PS-51 | #201 and #212 | unchanged `299a46c9...` | | `7bfe013f...` | `135cd6b3...` |

The new digests were computed with conductor's own `freeze.gate_state` (the same functions
`conductor gate freeze` uses) and equal what a full `conductor gate freeze` writes for these five.
No test, manifest, INTERFACES or spec text was changed.

## Not frozen: no approval found

These stay drifted on purpose. Each line names the change that has no recorded approval.

| Check | Unapproved change | What would free it |
|---|---|---|
| A-PS-30 | #194 `dc71369`, #198 `f882b9e` | the owner's word on both |
| A-PS-31 | #194 `dc71369` | the owner's word on #194's gate edits |
| A-PS-35 | `b00cc86` (direct commit) | the owner's word on the "menu to portfolio" wording sweep |
| A-PS-47 | `60c66f3` (direct commit) | the same wording word (its #201 change is approved) |
| A-PS-48 | #188 `7aa6fb1`, `60c66f3` | the owner's word on #188 and on the wording sweep |
| A-PS-53 | `60c66f3` (direct commit) | the wording word |
| A-PS-56 | #194 `dc71369` | the owner's word on #194 (its #190 change is covered by the engine-garch note) |
| A-PS-57 | #194 `dc71369` | the owner's word on #194 |
| A-PS-62 | `b00cc86` (direct commit) | the wording word |
| Assertions source | #194 `dc71369`, `b00cc86` | the words above; the digest can be frozen only when every change to the file is approved |

The wording sweep (`b00cc86`, `60c66f3`) is by the owner's git identity and follows his own
`96b3e12` ("Changed some 'fund menu' to 'portfolio'", which touches no locked file). It is not a
gate-change note and not a PR, so it is not counted as an approval here.

## Open PRs that change locked checks again

#221 (A-PS-07, A-PS-59), #223 (A-PS-36, A-PS-51), #224 (A-PS-30), #225 (A-PS-25, A-PS-65) change
locked checks beyond this freeze. Each must re-freeze its own entries, or a later refreeze covers
them. #223 changes A-PS-36 and A-PS-51, which this change freezes at their current `main` state; its
own diff will make them drift again until it re-freezes them.

## Commands run

All from `/home/jeff/programming/portfoliosight/.worktrees/refreeze-locked-checks` with
`CONDUCTOR_GATE_SLUG=2026-10-13-portfoliosight-demo-design` and the conductor at
`/home/jeff/.claude/plugins/cache/automateintelligence/conductor/0.10.0/bin/conductor`:

1. `conductor gate verify` (before; output below)
2. `conductor gate lint`: `[LINT] ok: manifest commands pinned; test files pass the mechanical rules`
3. History scan: for every first-parent commit on `main`, the sha256 of each drifted test file and
   the `_entry_digest` of each drifted manifest entry, compared with the `.frozen` values; cross-checked
   with `git log 070814d..HEAD -- <file>` for the five frozen checks; PR bodies read with `gh pr view`.
4. A small script outside the repo (conductor's `freeze.gate_state`, round-trip checked so the rest of
   `.frozen` is written back byte for byte) rewrote the five entries. `conductor gate freeze` was not
   used on this tree because it freezes every drifted check.
5. `conductor gate verify` (after; output below), `conductor gate lint` again (ok)

No test suite was run: this change touches only `.frozen` and this note.

### `conductor gate verify` before (24 lines, exit 1)

```
[GATE] TAMPERED: A-PS-30: entry-changed
[GATE] TAMPERED: A-PS-30: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_30_generation_publish_atomic.py)
[GATE] TAMPERED: A-PS-31: entry-changed
[GATE] TAMPERED: A-PS-31: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_31_presets_health_bodies.py)
[GATE] TAMPERED: A-PS-35: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_35_amounts_weights_trades.py)
[GATE] TAMPERED: A-PS-36: entry-changed
[GATE] TAMPERED: A-PS-36: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_36_url_codec_roundtrip.py)
[GATE] TAMPERED: A-PS-38: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_38_share_validators_template_caps.py)
[GATE] TAMPERED: A-PS-41: entry-changed
[GATE] TAMPERED: A-PS-41: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_41_first_screen.py)
[GATE] TAMPERED: A-PS-46: entry-changed
[GATE] TAMPERED: A-PS-46: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_46_div_slider_point.py)
[GATE] TAMPERED: A-PS-47: entry-changed
[GATE] TAMPERED: A-PS-47: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_47_diversification_word.py)
[GATE] TAMPERED: A-PS-48: entry-changed
[GATE] TAMPERED: A-PS-48: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_48_plain_language_disclaimer.py)
[GATE] TAMPERED: A-PS-51: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_51_url_reproduces_view.py)
[GATE] TAMPERED: A-PS-53: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_53_caps_inline_validation.py)
[GATE] TAMPERED: A-PS-56: entry-changed
[GATE] TAMPERED: A-PS-56: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_56_presets_tensors_from_r2.py)
[GATE] TAMPERED: A-PS-57: entry-changed
[GATE] TAMPERED: A-PS-57: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_57_nightly_fresh.py)
[GATE] TAMPERED: A-PS-62: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_62_tsp_and_custom_menu_prod.py)
[GATE] TAMPERED: assertions-source-changed (docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md)
```

### `conductor gate verify` after (16 lines, exit 1)

```
[GATE] TAMPERED: A-PS-30: entry-changed
[GATE] TAMPERED: A-PS-30: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_30_generation_publish_atomic.py)
[GATE] TAMPERED: A-PS-31: entry-changed
[GATE] TAMPERED: A-PS-31: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_31_presets_health_bodies.py)
[GATE] TAMPERED: A-PS-35: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_35_amounts_weights_trades.py)
[GATE] TAMPERED: A-PS-47: entry-changed
[GATE] TAMPERED: A-PS-47: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_47_diversification_word.py)
[GATE] TAMPERED: A-PS-48: entry-changed
[GATE] TAMPERED: A-PS-48: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_48_plain_language_disclaimer.py)
[GATE] TAMPERED: A-PS-53: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_53_caps_inline_validation.py)
[GATE] TAMPERED: A-PS-56: entry-changed
[GATE] TAMPERED: A-PS-56: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_56_presets_tensors_from_r2.py)
[GATE] TAMPERED: A-PS-57: entry-changed
[GATE] TAMPERED: A-PS-57: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_57_nightly_fresh.py)
[GATE] TAMPERED: A-PS-62: test-file-changed (assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_62_tsp_and_custom_menu_prod.py)
[GATE] TAMPERED: assertions-source-changed (docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md)
```

The after output is exactly the before output minus the eight lines of the five frozen checks.
Every line left is one of the checks listed under "Not frozen".
