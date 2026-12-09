# Gate change: A-PS-36 allows the file-prices key `p` and round-trips priced states

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q7, answer a, 2026-12-09): "Add the 'p' key to locked
checks A-PS-36 and A-PS-51 in its own PR with priced test pages. Locked-check change on his word."
Background: spec 8.1 lists `p` (file prices, `ID:price`, from an uploaded file with shares and
dollars) and `web/src/state/url.ts` writes and reads it since #197, but A-PS-36 allowed ten keys
(eleven since #212 added `nl`) without `p`, and its generator never gave a fund a price, so pages with
priced holdings were not tested. This note covers A-PS-36; A-PS-51 has its own note and commit.

## What changes in the product that the gate reads

Nothing. `web/src/state/url.ts` already writes `p` only for rows with a price, only in the shares unit
and never with a preset, and reads it only in the shares unit and only as a positive number. Spec 8.1
says `p` is written only while the unit is `shares` and dropped when the unit changes; it is not edited.

## Every gate file changed

| Gate file | Assertion, leg | Before | After | Property it protects | Why the new form is not weaker |
|---|---|---|---|---|---|
| `tests/test_a_ps_36_url_codec_roundtrip.py` | A-PS-36, key set (`ALLOWED`, docstring) | `u f unit c lb g r d t x nl` | `u f p unit c lb g r d t x nl` | `encode` writes only spec 8.1 keys, each once | One key added; every other key and the "only 8.1 keys, none repeated" rule are as before. The "every key was exercised" check now requires `p` to appear. |
| same | generator, 600 states | funds are `{id, amount}` only | shares-unit custom states also give about 60% of their funds a `price` (at most six decimals, at least `0.000001`, one in five up to 500,000); counters `priced` and `partlyPriced` must each exceed 20 | Round trip holds for every reachable state | Still 600 states and at least 500 cases, a different sample (the added draws shift the later states) that now includes priced ones; `toEqual` still compares every field exactly, prices included. A codec must keep six decimals of a price, as it does for `r` and `d`; the check does not pin how it writes more. |
| same | new test "p: file prices are written as ID:price ..." | none | `p` read as ID to price, so the check does not depend on where `p` stands or how its entries are ordered: rows without a price have no `price` key, a blank amount keeps its price, a price goes to its fund by id whatever order `p` lists the funds in, a price for a fund the address does not list is ignored, a large price is kept whole, not written outside `shares` or with a preset, read only in `shares` wherever `unit` sits, `0`, `-3`, `abc`, empty and missing prices read as no price | `p` means what spec 8.1 says | New test; title added to `EXPECTED_TITLES`. No existing test changed. |
| same | docstring | `funds: {id, amount}[]`, ten-key order | `price?` on a fund, order `u f p unit ...`, the `p` rules | Text matches the test | Text only. |

`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` (the assertions source for A-PS-36)
carries the same key list and the `p` rules in the claim and observation. `manifest.yaml` states no key
list for A-PS-36 and is unchanged.

## Not pinned

Where `p` stands among the keys of the written address, the order of its entries, and how many decimals a
price is written with: spec 8.1 states none of them, and A-PS-36 does not pin the place of `f`, `unit`,
`c` or `g` either. A codec that wrote `p` after `unit` passes. (An earlier draft pinned `p` between `f` and
`unit`; a review pointed out that the spec does not require it, and the assertion was removed.) The
generator's prices have at most six decimals, so a codec must keep six decimals of a price, as it does for
`r` and `d`.

## Left as they are, on purpose

- No other key is added and nothing is loosened: the `nl` rules, the `d` rules, unknown keys, the
  clamp of `r` and the spec example are untouched.
- Product code: unchanged.
- `web/tests/url.test.ts` (not a locked check) still lists eleven keys in its `KEYS` constant; it
  passes and is not part of this change.
- `.frozen`: the stored hash of the A-PS-36 file already differs from main (it matches the file as of
  b04c6fd, before #201 and #212, which did not touch `.frozen`); re-freezing is done through the
  Conductor workflow, not in this PR.

## Check results

- Before (main, 6d912b8): A-PS-36 and A-PS-51, 2 passed.
- Before, the gap: with `url.ts` changed so that `p` is never written, the old A-PS-36 still passed.
- After: A-PS-36 passes (1 passed).
- After, twelve deliberate breaks of `url.ts`, each made the new A-PS-36 fail, then reverted: `p` never
  written; `p` never read; `p` written in every unit; price written at three decimals; a zero price
  accepted; `p` read in any unit; unpriced rows given a `price` key; a price given to the row at the
  same position in `f` instead of the row with its id; a price for an unlisted fund given to an unpriced
  row; prices above 500 not written; prices above 500 not read; `p` written as one key per entry.
  A break that writes `p` after `unit` passes, as intended (see Not pinned).
