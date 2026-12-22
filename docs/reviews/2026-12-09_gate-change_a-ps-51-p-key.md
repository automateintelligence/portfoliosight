# Gate change: A-PS-51 allows the file-prices key `p` and reproduces a priced page

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q7, answer a, 2026-12-09): "Add the 'p' key to locked
checks A-PS-36 and A-PS-51 in its own PR with priced test pages. Locked-check change on his word."
Background: A-PS-51 checks that the address of a page holds only spec 8.1 keys and that opening it in a
fresh browser context reproduces the view. Its key list (eleven keys since #212) left out `p`, the key
that carries a file's prices (holdings priced from an uploaded file), and its one page is the guide
preset, which never writes `p`, so a link with priced holdings was not tested. This note covers
A-PS-51; A-PS-36 has its own note and commit.

## What changes in the product that the gate reads

Nothing. `web/src/state/url.ts` and `web/src/state/store.ts` already write, read and keep `p` (#197).
Spec 8.1 already lists it; it is not edited.

## Every gate file changed

| Gate file | Assertion, leg | Before | After | Property it protects | Why the new form is not weaker |
|---|---|---|---|---|---|
| `tests/test_a_ps_51_url_reproduces_view.py` | A-PS-51, key list (`URL_KEYS`) | `u f unit c lb g r d t x nl` | `u f p unit c lb g r d t x nl` | An address holds no key outside spec 8.1 | One key added; both existing "outside spec 8.1" checks (first page, fresh context) still run on every key. |
| same | new test "a link with a file's prices reproduces the view in a fresh context" (desktop and phone) | none | A custom menu in Shares (`f=VTI:10,BND:40,VNQ:5`, `p=VTI:200,BND:50`, `unit=shares`) with file prices that differ from the fixture's last closes; VNQ has none. The page's entered mix (`mix-entered-{ID}`) must be 42.4% / 42.4% / 15.2% (shares at the file's price, VNQ at the last close), computed in the test, and must differ from the 43.9% / 36.8% / 19.4% the service's closes give. After a change that makes the page write its own address (details on), `f` and `unit` hold exactly those values and `p`, read as ID to price (the order of its entries and the spelling of a price are not pinned), holds the same prices, no key is outside 8.1, `u` is absent. `share-link` and the clipboard hold the address. In a fresh context (empty storage, same device profile) the readouts, the entered mix and the "55 shares entered" line equal the first context's, and `f`, `p`, `unit`, `r`, `d`, `x` keep their values. There, choosing "$" drops `p` from the address and choosing Shares again does not bring it back (spec 8.1: dropped when the unit changes) | A link with priced holdings reproduces the view | New test; title added to `EXPECTED_TITLES`. The existing test is untouched and still runs on both viewports. |
| same | docstring | six keys, one page | adds the priced page and the `mix-entered-{ID}` and `funds-entered` ids it reads (both listed in `INTERFACES.md`) | Text matches the test | Text only. |

`docs/specs/2026-10-13-portfoliosight-demo-design.assertions.md` (the assertions source for A-PS-51)
carries the priced page in the claim, setup, observation and kind. `manifest.yaml` states no key list for
A-PS-51 and is unchanged.

## Left as they are, on purpose

- No other key is added and nothing is loosened: the first page, its six keys, the clipboard and
  readout comparisons, and the "outside spec 8.1" checks are as before.
- Product code: unchanged. The mock of `/api/*` in the check serves the fixture tensor for any custom
  menu, as before; the priced page therefore tests the address and the starting mix, not a build.
- `.frozen`: the stored hash of the A-PS-51 file already differs from main (#212 did not touch
  `.frozen`); re-freezing is done through the Conductor workflow, not in this PR.

## Check results

- Before (main, 6d912b8): A-PS-36 and A-PS-51 together, 2 passed.
- After: A-PS-51 passes, 1 passed (both tests, desktop and phone).
- Before, the gap: the old A-PS-51 cannot see `p` at all (its page is a preset).
- After, five deliberate breaks of the app, each made A-PS-51 fail, then reverted: `url.ts` never writes
  `p`; `url.ts` never reads `p`; `store.ts` leaves the price out when it builds the address; `store.ts`
  leaves the price out when it reads the address; `store.ts` keeps the prices when the unit leaves
  Shares. For the first and the last break the report shows only the two priced legs (desktop and
  phone) failing, on `p` being absent from the address and on `p` coming back with Shares.
