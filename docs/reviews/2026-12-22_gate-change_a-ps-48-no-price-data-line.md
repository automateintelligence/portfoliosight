# Gate change: A-PS-48's disclaimer drops the price-data sentence

Date: 2026-12-22. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q20, own answer, 2026-12-22 12:12 PST): "Remove price
data footer. We don't need it." The question was what the footer should say about where prices come
from now that Tiingo is gone (spec amendment note, `docs/specs/2026-10-13-portfoliosight-demo-design.md`
§10, data licence row). The answer removes the sentence "Price data: Tiingo and tsp.gov." from the
footer disclaimer; the rest of the disclaimer and the footer stay.

## Every gate file changed

| Gate file | Part | Before | After | Why the new form is not weaker |
|---|---|---|---|---|
| `tests/test_a_ps_48_plain_language_disclaimer.py:357-358` | `DISCLAIMER`, the expected footer text | ends "... solely responsible for your decisions. Price data: Tiingo and tsp.gov." | ends "... solely responsible for your decisions." | Only the owner-removed sentence goes. The check still requires the whole remaining paragraph verbatim, exactly once, visible, outside any collapsed or collapsible section, on every preset and state it checked before. |

The claim ("the `disclaimer` element's text equals the spec 3.7 paragraph verbatim") is unchanged:
the spec paragraph (§3.6/3.7, line 158) drops the same sentence in the product commit, so the claim
still points at the spec's words. `manifest.yaml`, `INTERFACES.md` and the assertions source do not
quote the sentence.

## Product side (separate commit)

`web/src/copy.ts` (`disclaimer`), `web/e2e/smoke.spec.ts` (DoD-20's expected text) and the spec
paragraph drop the sentence; the spec's §10 note that said the line waited on a gate change is updated.

## Fingerprint

A-PS-48 is re-frozen with this PR's other approved check changes when it merges.
