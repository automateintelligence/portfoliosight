# Gate change: the TSP example starts with the mix of the L 2050 fund

Date: 2026-12-30. For the owner and the coordinator.
Approval: the owner's choice PS-UI-Q21 = b on the Decision Board, 2026-12-30 15:34 PST ("The mix of the 2050 retirement
fund"), relayed by Marshal. Two locked checks demanded the opposite, so they are locked again to his choice.

**DRAFT. The numbers are placeholders and must not go live** unless the owner says so. They are from TSP's booklet
"Fund Information" of May 2026 (tsp.gov/publications/tsplf14.pdf, page 2): G 11, F 7, C 43, S 11, I 29, as of
December 31, 2025. These are rounded and add up to 101, so they are scaled to 100 (I takes the last hundredth).

## Before the release

1. The owner looks at tsp.gov, Lifecycle Funds, L 2050, and sends the five numbers and their date.
2. The session puts them into `data/presets.json`: the lines `allocation` and `allocation_note` of `tsp`.
3. Server update (the server builds the list of examples), then website release (the page shows the date). In this order
   or the other, nothing breaks: an old page ignores the note, a new page shows none while the server sends none.
4. The new list is there only after the next nightly run (02:00 PT) on the new server version: the server hands out the
   list that a nightly run stored, and a run does not replace the list of a day that is already published. Check
   A-PS-62 after that run, not before.

**Who renews it, and when:** TSP changes the mix every quarter. The owner reads the numbers, at each server release and at
least once a quarter; the session that prepares the release changes the two lines. The page shows the date, but does
not warn when it gets old. Do not read tsp.gov by program: it refused that on 2026-12-30.

## What changed in the checks

- **A-PS-31:** it demanded that the TSP example has no starting mix. Now: a positive percent for each of the five funds,
  equal to `data/presets.json`, adding up to 100, with a sentence that names the L 2050 fund and a real date.
- **A-PS-62:** it forbade a current mix and the trades section after the TSP click. Now both must be there, the unit is
  percent, the five rows show the percents that the service sends, and the page shows the dated sentence.

The numbers are not written into the checks, because they change every quarter.

| State | A-PS-31 | A-PS-62 |
|---|---|---|
| Before the change | fails: "the TSP mix is None" | fails on the live site: no starting mix |
| After the change | passes | passes with the new page and the new list, the rest from the live site |
| No mix, or a sentence without a date | - | fails |

A-PS-62 stays red on the live site until both releases are done.

## Fingerprint

Replaced in `.frozen`: A-PS-31 and A-PS-62 with their test files, and the claims file.
