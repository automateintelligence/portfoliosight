# Gate change: the TSP example starts with the mix of the L 2050 fund

Date: 2026-12-30. For the owner and the coordinator.
Approval: the owner's choice PS-UI-Q21 = b on the Decision Board, 2026-12-30 15:34 PST ("The mix of the 2050 retirement
fund"), relayed by Marshal. Two locked checks demanded the opposite, so they are locked again to his choice.

**The numbers:** G 11.50, F 6.75, C 42.51, S 10.63, I 28.61, TSP's target mix for the October 2026 quarter. The owner
approved them on 2026-12-30, with the January 2027 numbers to replace them on release day if they are out.

- **Source:** fedratecalc.com/tsp-funds/l-2050/, a private site. It says that it read them from tsp.gov on October 24,
  2026, so that is the date on the page. They were not compared with tsp.gov itself, which refuses programs there.
- **Second check:** TSP resets the fund to its target mix every day, so the daily prices show the mix. A least squares fit
  on 60 trading days (2026-10-02 to 2026-12-30, prices from tsptalk.com) gives G 11.77 +- 0.45, F 6.58 +- 0.41,
  C 42.33 +- 0.23, S 10.69 +- 0.19, I 28.63 +- 0.22. All five numbers are inside. This confirms tenths, not hundredths.

## Before the release

1. The session looks up the numbers of the January 2027 quarter at the same source.
2. If they are out, it puts them into `data/presets.json`: the lines `allocation` and `allocation_note` of `tsp`.
3. Server update (the server builds the list of examples), then website release (the page shows the date). In this order
   or the other, nothing breaks: an old page ignores the note, a new page shows none while the server sends none.
4. The new list is there only after the next nightly run (02:00 PT) on the new server version: the server hands out the
   list that a nightly run stored, and a run does not replace the list of a day that is already published. Check
   A-PS-62 after that run, not before.

**Who renews it, and when:** TSP changes the mix every quarter. The session that prepares a server release looks up the
numbers and changes the two lines. While the example is live this is due at least once a quarter, and the owner starts
it. The page shows the date, but does not warn when it gets old. Do not read tsp.gov's fund pages by program: it refused
that on 2026-12-30.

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
