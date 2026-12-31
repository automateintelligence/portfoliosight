// Every user-facing string of spec 3.6 and 3.7. `plain` is what the page shows by default;
// `technical` appears only behind the details toggle. Formatting helpers live in format.ts.
import type { LateFunds } from "./math/lateFunds";

export const plain = {
  wordmark: "PortfolioSight",
  xAxis: "Risk: how much it bounces around in a year",
  yAxis: "Expected return per year",
  heatLegend: "How spread out the risk is",
  heatLess: "Less",
  heatMore: "More",
  riskSlider: "Best-return mix at this risk",
  riskBad: "Bad year",
  riskTypical: "Typical year",
  riskDisabled: "this portfolio has only one sensible risk level",
  /** At the slider's left end when the curve runs on to the left of it (the tensor's frontier.s_safe is above 0). */
  riskLimit: "Less risk here would mean a lower return and a worse bad year",
  resultStrip: "Selected mix",
  resultStripSuffix: "over one year",
  rangeLow: "Bad",
  rangeTypical: "Typical",
  rangeHigh: "Good",
  diversification: "Diversification",
  divMoreReturn: "More return",
  divMoreDiversified: "More diversified",
  divDisabled: "At this risk, the best-return mix is already the most diversified one found.",
  /** The diversification slider's readout at position 0 (owner direction 2026-11-11). */
  divBestReturn: "Best-return mix",
  /**
   * The one line from our research on how spread-out risk did against the best-return mix (owner
   * direction 2026-11-11). Under the diversification slider, with Details on and only then (owner
   * direction 2026-11-14); the only copy of this text.
   */
  testedOnPastData: "In our tests on past data, more diversification did not result in lower \"Bad\" return than the best return (frontier line) at the same risk.",
  frontier: "Best return at each level of risk",
  ghosts: "Same portfolio, different years of history",
  noLimits: "No limits",
  noLimitsLine: "Same funds, no limit on any one fund",
  /** The legend's and the line's name for the No limits curve (owner direction 2026-10-13). */
  noAllocationLimits: "No allocation limits",
  resetLimits: "Reset limits",
  /** The Settings checkbox for the No allocation limits line (owner direction 2026-11-15). */
  showNoLimitsLine: 'Show the "No allocation limits" line',
  /** Beside that checkbox while the limits change nothing, so there is no line to show. */
  noLimitsLineNothing: "Nothing to show: your limits do not change the best-return line.",
  currentMix: "Your starting mix",
  selectedMix: "Selected mix",
  cellMix: "The mix at this spot",
  /** The selected mix's card: how to keep it open, and how to let it go once pinned. */
  pinHint: "Click the point to keep this card open.",
  pinHintPhone: "Tap the point to keep this card open.",
  pinned: "Pinned: click the selected point again, click outside the chart or press Escape to close.",
  pinnedPhone: "Pinned. Tap the point again to close.",
  /** Phone, details on: the chart's technical lines, moved under it so they never crowd the plot. */
  chartNotes: "On the chart",
  method: "Method",
  cardRisk: "Risk",
  cardReturn: "Expected return",
  cardPerYear: "Risk and expected return are per year.",
  cardHoldings: "Largest holdings",
  details: "Details",
  advice: "Historical math, not investment advice.",
  building: "Give us a moment: computing this portfolio (about 30 seconds)",
  buildFailed: "We couldn't compute this portfolio",
  buildFailedFinal: "We couldn't compute this portfolio after three tries. The ready-made portfolios still work:",
  retry: "Retry",
  /** The Retry button's line when the service refused the build for too many requests and no wait could be shown. */
  rateLimited: "Too many charts in a minute. Try again in a moment.",
  /** Read out once while the wait is counted down on screen (the per-second line itself is not read out). */
  rateWaiting: "Too many charts in a minute. Trying again shortly.",
  shareCopy: "Copy link",
  shareEmail: "Send this view by email",
  shareSend: "Send",
  shareSent: "Sent",
  shareBadAddress: "That address doesn't look right",
  shareTooMany: "Too many shares for today",
  shareTooLong: "This view is too long to email; copy the link instead",
  shareFailed: "The message could not be sent. Copy the link instead.",
  sharePreview: "PortfolioSight is in private preview: the link opens for invited testers only until the site is public.",
  /** The share hint while the tester login is on (otp-login spec 8); shown only then. */
  shareLogin: "PortfolioSight is in private testing: the link opens for invited testers after they sign in.",
  /** The top bar's button and Settings' link to Cloudflare's logout while the tester login is on (otp-login spec 4.4); shown only then. */
  signOut: "Sign out",
  custom: "Custom…",
  symbolsHelp: "Only funds and stocks with verified current data are offered.",
  trades: "Moves to get from your starting mix to the selected mix.",
  tradesExport: "Export CSV",
  fundsRecalculate: "Recalculate with these funds",
  fundsAsYouType: "Amounts apply as you type.",
  /** Mix and allocation name the same thing (owner direction 2026-11-07). */
  mixMeans: "A mix, also called an allocation, is how your money is split across funds.",
  fundsChanged: "The fund list has changed: recalculate to see it on the chart.",
  fundsNone: "No amounts entered: tickers only.",
  fundsClear: "Clear all",
  fundsClearHint: "Clear every amount; the funds stay in the list",
  fundsEmpty: "Start with an empty list",
  fundsEmptyHint: "Take every fund out of the list; the chart stays until you recalculate",
  fundsTemplate: "Download template",
  fundsTemplateHint: "A sample CSV file to fill in: a ticker column, then shares, dollars or percent",
  fundsUpload: "Upload CSV",
  fundsUploadHint: "Replace the fund list with the funds in a CSV file",
  /** What leaves the browser when a file is uploaded: nothing of the file, only the tickers we do not have. */
  fundsUploadPrivacy: "Your file is read in this browser and is not uploaded. Tickers we don't have are sent to us, without any amounts, so we can look at adding them.",
  uploadDismiss: "Dismiss",
  fundsScale: "Scale to 100%",
  fundsScaleHint: "Scale the amounts in proportion so they add up to exactly 100%",
  fundsOpen: "Show funds & amounts",
  fundsClose: "Hide funds & amounts",
  colEntered: "Mix entered %",
  colSelected: "Selected mix %",
  /** The "Sort by" choices of Funds & amounts (owner direction 2026-11-11); the two mix choices are named colEntered and colSelected. */
  fundsSort: "Sort by",
  sortEntered: "As entered",
  sortTicker: "Ticker",
  sortName: "Fund name",
  sortAmount: "Amount",
  /** Beside a stress figure that covers only part of a mix, and the button that shows the full sentence. */
  stressPart: "part of the mix",
  stressWhy: "why only part of the mix",
  stressSentinel: "Not enough of this mix existed then to say.",
  notEnoughHistory: "not enough shared history",
  allSetAside: "Your starting mix uses only funds set aside in this view",
  lowRisk: "there is little risk here, but it may all be in one place",
  chips: { funds: "Funds & amounts", trades: "Trades", stress: "Stress tests", settings: "Settings" },
} as const;

export const technical = {
  xAxis: "Standard deviation of yearly return",
  yAxis: "Expected return per year: half each fund's own history, half an estimate from how it moves with an equal-weight mix of all the funds",
  heatLegend: "ENB (minimum torsion) of the most diversified mix found at each risk that earns at least each return",
  riskSlider:
    "2.5th percentile and median of the frontier mix's one-year return over 2,000 one-year paths resampled in blocks from this window's own daily history (stationary block bootstrap, mean block 21 days)",
  resultStrip:
    "Estimated central 95% range of the one-year return: its 2.5th, 50th and 97.5th percentiles over 2,000 one-year paths resampled in blocks from this window's own daily history, at constant weights, compounded (stationary block bootstrap, mean block 21 days)",
  /** The normal figure, shown in the details only. */
  bellCurve: (low: string, mid: string, high: string) => `Textbook bell-curve figure (normal, μ ± 1.96σ): ${low} to ${high} around ${mid}`,
  enbName: "effective number of bets, minimum torsion",
  divSlider:
    "Walks the mixes that keep the risk constant: every step down gives up return for diversification; the bottom end is the most diversified mix found at that risk",
  noLimits: "The same frontier with every fund allowed from 0% to 100%",
  rangePending: "The one-year range of this mix comes from the service and is not available right now.",
  frontier:
    "Long-only mean-variance efficient frontier with caps; drawn as the locus of interpolated frontier mixes' actual risk and return",
  ghosts: "Frontier estimated over the 1y/2y/3y/10y/EW window",
  caps: "Editable default: max = max(0.25, 3/N)",
  cellPlace: (risk: string, floor: string) => `At risk ${risk}, earning at least ${floor}`,
} as const;

export const disclaimer =
  "PortfolioSight is an educational tool. All figures are mathematical results computed from historical prices and are hypothetical; past performance does not predict future results. Nothing here is investment, tax or legal advice, and no output is a recommendation to buy or sell anything. PortfolioSight is not registered with the SEC, FINRA or any other regulator. You remain solely responsible for your decisions.";

export const family = {
  lead: "More from the AutomateIntelligence family",
  newTab: "(opens in a new tab)",
  links: [
    { name: "Option Spread Scanner", href: "https://option-spread-scanner.ingage-bd0.workers.dev" },
    { name: "KnowledgeSight", href: "https://automateintelligence.ai" },
    { name: "SecuritySight", href: "https://securitysight.ai" },
  ],
} as const;

export const lookbackNames: Record<string, string> = {
  "1y": "1 year",
  "2y": "2 years",
  "3y": "3 years",
  "5y": "5 years",
  "10y": "10 years",
  ew: "Weighted toward recent",
};

/** Names of the history windows as they label the frontier lines on the chart. */
export const lookbackLine: Record<string, string> = {
  "1y": "1 year",
  "2y": "2 years",
  "3y": "3 years",
  "5y": "5 years",
  "10y": "10 years",
  ew: "Weighted recent",
  // not a history window: the same menu with every fund allowed 0% to 100% (owner's wording)
  nolimits: "No allocation limits",
};

/**
 * The main frontier line's name: its history window, then the term for the line (owner direction
 * 2026-11-15). Ghost lines and the No limits line keep the plain name above.
 */
export const primaryLineName = (id: string): string => `${lookbackLine[id] ?? id} (Efficient frontier)`;

export const lookbackShort: Record<string, string> = {
  "1y": "1y",
  "2y": "2y",
  "3y": "3y",
  "5y": "5y",
  "10y": "10y",
  ew: "Recent-weighted",
};

/**
 * Words that must never appear in the default (details off) copy. "bets" is allowed only inside
 * "independent bets", the figure that replaced the grade words (owner direction 2026-11-11).
 */
export const forbiddenDefault = [
  "knee", "Sharpe", "tangency", "covariance", "sigma", "quantile", "significant",
  "you should", "we recommend", "Risk Number", "Risk Score",
] as const;

// ── Sentence builders (all default copy) ─────────────────────────────────────
export const capsRule = (maxPct: string, n: number) => `No single fund above ${maxPct}% (portfolio of ${n})`;
export const excludedFund = (fund: string, date: string, window: string) =>
  `${fund}: history starts ${date}, not enough for the ${window} view`;
export const stressLine = (pct: string) => `What this mix did: ${pct} (${plain.selectedMix})`;
export const stressGap = (n: number, m: number, pct: string) =>
  `${n} of ${m} funds (${pct}% of the mix) didn't exist yet; result is for the rest.`;
/** The running total of percentages while it is not exactly 100%: "Total: 92%, 8% to go". */
/** The menu limit of this browser's access tier (engines spec 6.2). */
export const fundsUpTo = (n: number) => `Up to ${n} funds.`;
export const menuFull = (n: number) => `A portfolio holds up to ${n} funds.`;
export const menuNeedsMore = (n: number) => `A portfolio needs at least ${n} funds.`;
/** A shared link with more funds than this browser's tier allows is refused whole, never cut. */
export const linkTooManyFunds = (n: number) => `This portfolio has more funds than this site allows (${n}).`;
/** The service refused the build for too many requests and said how long to wait; the page counts it down and tries once more by itself. */
export const rateWaitLine = (seconds: number) => `Too many charts in a minute. Trying again in ${seconds} s.`;
export const adminTag = "Admin";
export const adminLine = (n: number) => `Admin mode: portfolios of up to ${n} funds.`;
export const fundsTotal = (total: string, gap: string, over: boolean) => `Total: ${total}%, ${gap}% ${over ? "over" : "to go"}`;
/** "2026-12-30", or with late funds "2026-12-30 (10 of 23 funds earlier, oldest 2026-12-29)": true for every fund in use. */
export const pricesThrough = (asof: string, late: LateFunds | null) => (late ? `${asof} (${late.count} of ${late.of} funds earlier, oldest ${late.oldest})` : asof);
export const staleLine = (asof: string, late: LateFunds | null = null) => `Prices through ${pricesThrough(asof, late)}; the nightly refresh has not run since then.`;
/** A fund's own last close day, shown in its row when it is older than the results' date (an ISO date, as `staleLine` shows dates). */
export const pricesAsOf = (date: string) => `prices as of ${date}`;
export const enbLine = (n: string, m: string) =>
  `spreads risk over the equivalent of ${n} independent bets; highest found on this portfolio: ${m}`;
/** What every mix says about its diversification, in place of a grade word (owner direction 2026-11-11). */
export const diversificationLine = (enb: number, enbRef: number) => `This mix ${enbLine(enb.toFixed(1), enbRef.toFixed(1))}.`;
/** The strip's bar, spoken: it is drawn on one scale for every mix of this menu and history window. */
export const rangeBarLabel = (from: string, to: string, low: string, typical: string, high: string) =>
  `One-year range on a fixed scale from ${from} to ${to}, the same for every mix of this portfolio and history window: ${plain.rangeLow} ${low}, ${plain.rangeTypical} ${typical}, ${plain.rangeHigh} ${high}`;
/** The strip's subtitle when its figures are in dollars: "over one year on your $98,900". */
export const stripOnTotal = (total: string) => `${plain.resultStripSuffix} on your ${total}`;
/** A strip figure spoken with both values: "Bad year: −$10,681, −10.8%". */
export const stripFigure = (cap: string, money: string, percent: string) => `${cap} year: ${money}, ${percent}`;
/** Why the strip stays in percent although shares are entered (details). */
export const stripNoPrice = (funds: string[]) =>
  `Shown in percent: ${funds.length === 1 ? `${funds[0]} has` : `${funds.slice(0, -1).join(", ")} and ${funds[funds.length - 1]} have`} no latest price, so the shares entered cannot be valued in dollars.`;

// ── CSV upload in Funds & amounts (owner direction 2026-11-08) ───────────────
/** Why a file is refused whole (nothing is loaded). */
export const uploadNoTicker = "The file needs a column named ticker.";
export const uploadNoFunds = "The file has no funds in it.";
export const uploadUnreadable = "The file could not be read as a CSV.";
export const uploadTooBig = "That file is too big to be a fund list.";
export const uploadCatalogLoading = "The list of funds we have is still loading. Try again in a moment.";
export const uploadTwoColumns = (column: string) => `The file has two columns named ${column}.`;
export const uploadBadNumber = (row: number, ticker: string, column: string, text: string) =>
  `Row ${row} (${ticker}): "${text.length > 24 ? `${text.slice(0, 24)}…` : text}" in the ${column} column is not a number.`;
export const uploadNegative = (row: number, ticker: string, column: string) => `Row ${row} (${ticker}): the ${column} column can't be negative.`;
export const uploadNoTickerOnRow = (row: number) => `Row ${row} has an amount but no ticker.`;
/** A row longer than the header: an unquoted thousands comma (1,000) splits one number into two cells. */
export const uploadTooManyValues = (row: number) =>
  `Row ${row} has more values than the header has columns. Put numbers that contain commas in quotes or remove those commas, and remove any extra comma at the end of a row.`;
/** The funds with amounts share no column: `who` is the sentence naming which fund has which columns. */
export const uploadNoCommonColumn = (who: string) => `Every fund with an amount needs the same column filled in (shares, dollars or percent). ${who}`;
/** After an upload: every ticker that was left out, so no one assumes it made it in. */
export const uploadSkipped = (tickers: string[]) =>
  `${tickers.length} ${tickers.length === 1 ? "ticker not added (no data for it yet)" : "tickers not added (no data for these yet)"}: ${tickers.join(", ")}.`;
const fundsOf = (n: number) => `${n} ${n === 1 ? "fund" : "funds"}`;
/** The top of Funds & amounts: how many funds are in the list on screen, "23 funds", and when the
 * plotted results used fewer of them, how many they used, "3 of 5 funds used". */
export const fundsCount = (n: number, used: number | null = null) => (used === null || used === n ? fundsOf(n) : `${used} of ${fundsOf(n)} used`);
/** A column that was not used because it does not agree with the one that was. */
export const uploadMismatch = {
  percentDollars: (n: number) => `Percent didn't match dollars for ${fundsOf(n)} and was ignored.`,
  dollarsShares: (n: number) => `Dollars didn't match shares at the latest price for ${fundsOf(n)} and were ignored.`,
  percentShares: (n: number) => `Percent didn't match shares at the latest price for ${fundsOf(n)} and was ignored.`,
};
