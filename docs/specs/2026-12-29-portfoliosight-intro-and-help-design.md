# PortfolioSight intro and Help: design spec

Status: draft, the owner is reviewing it. Owner's direction, 2026-12-29. Decided the same day: the
"Start with an empty list" button (section 7), the planned versions (section 4), and an audience that
is not limited to 401(k) investors.

Extends `docs/specs/2026-10-13-portfoliosight-demo-design.md` ("demo spec") 3.1 and 3.4.

## 1. Why, and for whom

PortfolioSight is a free website for anyone who has an IRA or 401(k) or any other investment account and does not know which investments to choose. Many people freeze at that choice and choose nothing. The intro must get a new person past that point without adding to a page that already shows a lot.

An **allocation** is how a person's money is split between investments, such as 60% in stocks and 40%
in bonds. The intro is for anyone who is choosing one: for a new account, or to change an old one.

- **Novice** (the test reader is 78 and finds a bank's website hard): can enter or upload a
  portfolio, reads Good and Bad and the Stress tests, and finds a mix with a loss she could live with.
- **Advanced**: puts all retirement and taxable accounts in one list and explores the whole.

Not in this work: bank and brokerage file formats (parked by the owner), payments, any other
product, any marketing, a video or an animated tour.

## 2. What a new visitor sees

1. The page opens with a short **welcome** at the top, above the chart.
2. The visitor scrolls down to the chart, or presses "Show me how". A **left side panel** opens with
   the first of four short steps. The page moves over to make room. Nothing is covered.
3. The visitor uses the page while reading. "Next" and "Back" move between steps.
4. **Help**, a word in the bar that always stays at the top, opens the same panel at any time.

```
First visit                               After scrolling, or after "Show me how" or Help
┌ PortfolioSight  [preset][Help][⇪][◐] ┐  ┌ PortfolioSight  [preset][Help][⇪][◐] ┐
│ Welcome to PortfolioSight            │  │┌ Help ────── x ┐┌ chart ───────────┐ │
│ Opening a new account, or ...        │  ││ Step 1 of 4   ││                  │ │
│ [Show me how]  [Skip]                │  ││ Find a mix... ││            ●     │ │
│ ┌ chart ───────────────────────────┐ │  ││ 1. ...        ││                  │ │
│ │                                  │ │  ││ 2. ...        │└ risk slider ─────┘ │
│ │                                  │ │  ││ [Back] [Next] │  Bad  Typical  Good │
```

## 3. Approaches

- **Welcome in the page, then a left panel (chosen by the owner).** Never covers a control. The
  chart gets narrower while the panel is open.
- A box in the middle of the screen: easier to notice, but hides the page it explains.
- A separate Help page: more room, but the visitor cannot read and do at the same time.

One panel serves the intro and Help, so there is one text to keep right and no separate Help page.

## 4. The text

Neutral voice. Body text is 16 px (the page uses 14 px). Each step has at most one button that
opens the section it talks about. **{n}** is the visitor's own limit, 30 or 100.

### Welcome

> **Welcome to PortfolioSight**
>
> Opening a new account, or rethinking an old one? Many people don't know what to choose, so they
> choose nothing.
>
> PortfolioSight is a free website that helps you explore your **allocation**: how your money is
> split between investments, such as 60% in stocks and 40% in bonds. See what a mix might gain in a
> good year, what it might lose in a bad one, and how other mixes of the same investments compare.
>
> Historical math, not investment advice.
>
> [Show me how] [Skip]

### Step 1. Find a mix you could live with

> The page starts with an example portfolio. Nothing you do here changes your real accounts.
>
> 1. Drag the slider under the chart. Left is less risk. Right is more.
> 2. Look at **Selected mix**. It shows one year three ways:
>    - **Bad**: about 1 year in 40 would be worse.
>    - **Typical**: half of years would be better, half worse.
>    - **Good**: about 1 year in 40 would be better.
> 3. Look at **Bad**. Could you live with that loss? If not, move the slider left.
>
> These figures come from past prices. The future may be better or worse.

### Step 2. See how it did in a crisis

> **Stress tests** show how a mix did in three real crises: 2008, early 2020 and 2022.
>
> 1. Open Stress tests, below the chart.
> 2. Compare **Selected mix** with **Your starting mix**.
> 3. Move a slider and look again.
>
> [Open Stress tests]
>
> ▸ **Does more diversification protect me?**
>
> > Sometimes. Move the Diversification slider and watch the Stress tests: some crises get better
> > and others get worse, because each crisis hits different investments.
> >
> > In our research, these differences roughly evened out. At the same level of risk, more
> > diversified mixes did not lose less on average. We tested 19 holdings with history back to
> > 2003, so your portfolio will differ.
> >
> > If the losses look too big for you, try lowering the risk slider first.

### Step 3. Use your own portfolio

> Try the three example portfolios at the top, change one, or enter your own. You can use up to
> **{n}** tickers. A ticker is the short code for a fund or stock, such as VTI. It is usually on
> your statement.
>
> [Open Funds & amounts]
>
> ▸ **Type it in**
>
> > 1. Press **Start with an empty list**.
> > 2. Add each ticker.
> > 3. Choose **Shares**, **%** or **$**, and type how much you have of each.
> > 4. Press **Recalculate with these funds**.
>
> ▸ **Upload a file**
>
> > 1. Press **Download template** and open the file in Excel or another spreadsheet.
> > 2. Replace the examples with your tickers. Fill in one column: shares, dollars or percent.
> > 3. Save it as a CSV file.
> > 4. Press **Upload CSV**, then **Recalculate with these funds**.
> >
> > Your file is read in your browser and is not uploaded. If we don't have a ticker, only its name
> > is sent to us, without amounts.
>
> **Your starting mix** then appears on the chart, so you can compare it with other mixes.

### Step 4. Go further

> ▸ **See all your accounts together**: Put your 401(k), IRA and other accounts in one list or one
> file. If a ticker is in the file more than once, the amounts are added up. Taxes are not included.
>
> ▸ **What is the curved line?** The efficient frontier: the best return found at each level of
> risk, using only the investments in your list. If your starting mix is below it, another mix had
> a higher estimated return at the same risk.
>
> ▸ **What would have to change?** **Trades** lists the moves from your starting mix to the
> selected mix.
>
> ▸ **Change the years of history**: In **Settings**, use 1 to 10 years of past prices. If the
> answer changes a lot, trust it less.
>
> ▸ **Set limits**: In **Settings**, set the least and most any one investment may be.
>
> ▸ **Share a view**: The share button copies a link. The link includes the amounts you entered.
>
> ▸ **Free and planned versions**
>
> > **Free now:** up to 30 tickers.
> >
> > **Planned, $20 a year:** up to 100 tickers, a page that compares the balance of your original
> > portfolio with the mix you chose, and an email every three months with that comparison and
> > something new to learn.
> >
> > **Planned, $100 a year:** how long your balance could last in retirement, using your own
> > assumptions.
> >
> > The planned versions are not available yet, and details may change.

## 5. How it behaves

- **New visitor**: a browser without the saved mark `ps.intro`. The mark is saved by "Skip", by
  "Done" on step 4, or by closing the panel. Without one of these the welcome shows again next
  time. If the browser refuses storage, the welcome shows on each visit.
- **The panel opens by itself once per visit**, when the welcome has scrolled past the middle of
  the screen. Closed, it does not open by itself again. It takes no keyboard focus and does not
  move the page up or down. The welcome stays where it is until the next visit, so nothing jumps.
- **"Show me how"** opens step 1 and scrolls to the chart. **"Skip"** removes the welcome.
- **Help** opens a list of the five topics (welcome and the four steps). Pressing it again, the x,
  or Escape inside the panel closes it. Focus goes to the panel's title and back to Help.
- A visitor who opens a shared link for the first time sees the welcome above the shared view.
- The page works the same if the visitor ignores all of this.

## 6. Where the panel goes

- **1440 px and wider**: left panel, 300 px. Funds & amounts can be open on the right as today.
- **1024 to 1439 px**: left panel, 300 px. While it is open, Funds & amounts is a section below the
  chart, because two side panels would leave the chart too narrow. When Help closes it goes back.
- **Under 1024 px (phones, small tablets)**: there is no room at the left. The panel is a strip
  along the bottom, at most 40% of the screen's height, that scrolls inside. The page gets the same
  space added at its end, so every control can be scrolled clear of the strip.
- The panel stays in view while the page scrolls, down to the Stress tests and Settings.
- The bar at the top already stays in view. On a phone Help is an icon button named "Help", like
  the ones beside it.

## 7. A new button: "Start with an empty list"

Today "Clear all" removes amounts but keeps the funds, so typing your own portfolio over an example
means removing up to 23 funds one at a time. The new button in Funds & amounts empties the list.
Nothing on the chart changes until "Recalculate with these funds", which still needs two funds. It
changes only the list being edited; choosing an example at the top brings that example back.

## 8. Changes to earlier rules

- Demo spec 3.1 "One viewport, no scrolling needed to use the product" holds for a returning
  visitor. A new visitor's first screen starts with the welcome.
- The browser tests of the first screen run as a returning visitor. Their limits do not change.
- Demo spec M8 (never advice, never hide the disclaimer) and M10 (no payments or scheduled emails)
  stay. The planned versions are only named.
- The site says that no output is a recommendation to buy or sell. So the planned email reports and
  teaches, and never lists trades. Trades stay on the page, where the visitor opens them.
- The pricing page and its "Request access" form are separate work with their own spec. When they
  exist, "Free and planned versions" links to them.

## 9. Expectations

- **S1** A new visitor sees the welcome first, scrolls, and gets step 1 beside the chart.
- **S2** With the panel open, each slider and section can be used at 1024, 1280, 1440 and 390 px.
- **S3** A returning visitor sees today's page plus Help, and no welcome.
- **S4** A novice puts in a portfolio by typing or with the template, using only step 3. **The
  owner checks this with a real person.**
- **F1** Storage is refused: the page works.
- **F2** The chart cannot load: the welcome and Help still work.
- **F3** The visitor closes the panel and scrolls: it stays closed.
- **M1** The panel never covers a control that cannot be scrolled clear of it.
- **M2** No advice wording, no other product, no claim that a planned version exists.
- **M3** Nothing about the visitor's reading is sent or recorded.
