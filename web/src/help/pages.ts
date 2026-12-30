// The intro and Help (docs/specs/2026-12-29-portfoliosight-intro-and-help-design.md, section 4).
// One text serves the welcome, the five steps and Help. `**bold**` marks bold; {n} is the visitor's own limit.

export type HelpSection = "funds" | "stress";
export type Block =
  | { p: string }
  | { ol: (string | { text: string; ul: string[] })[] }
  /** A real button that opens or points out a section of the page. */
  | { open: HelpSection; label: string }
  /** A link that looks like a button, to another page of the site. */
  | { link: string; label: string }
  | { fold: string; blocks: Block[] };
export type Topic = { title: string; blocks: Block[] };

/** The public pricing page with the "Request access" form (web/worker/pricing.ts). */
export const PRICING_PATH = "/pricing";

export const helpWords = {
  help: "Help",
  pricing: "Pricing",
  close: "Close help",
  topics: "All topics",
  back: "Back",
  next: "Next",
  done: "Done",
  show: "Show me how",
  skip: "Skip",
} as const;

export const welcome: Topic = {
  title: "Welcome to PortfolioSight",
  blocks: [
    { p: "Opening a new account, or rethinking an old one? Many people don't know what to choose, so they choose nothing." },
    {
      p: "PortfolioSight is a free website that helps you explore your **allocation**: how your money is split between investments, such as stocks and bonds. See what a mix might gain in a good year, what it might lose in a bad one, and how other mixes of the same investments compare.",
    },
    { p: "Historical math, not investment advice." },
  ],
};

export const steps: Topic[] = [
  {
    title: "Get started! Find a mix that you are comfortable with.",
    blocks: [
      { p: "PortfolioSight starts with an example portfolio. Nothing you do here changes your real accounts. Find a risk level that lets you sleep peacefully at night." },
      {
        ol: [
          "Drag the slider under the chart. Left is less risk. Right is more.",
          {
            text: "Look at **Selected mix**. It shows one year three ways:",
            ul: ["**Bad**: about 1 year in 40 would be worse.", "**Typical**: half of years would be better, half worse.", "**Good**: about 1 year in 40 would be better."],
          },
          "Look at **Bad**. Could you live with that loss? If not, move the slider left.",
        ],
      },
      { p: "These figures come from past prices. The future may be better or worse." },
    ],
  },
  {
    title: "Dig deeper. See how it did in a crisis.",
    blocks: [
      { p: "Click **Stress tests** to show how a mix did in three real crises: 2008, early 2020 and 2022." },
      { ol: ["Find Stress tests, just under Selected mix.", "Compare **Selected mix** with **Your starting mix**.", "Move a slider and look again."] },
      { open: "stress", label: "Show Stress tests" },
      {
        fold: "Does more diversification protect me?",
        blocks: [
          { p: "Sometimes. Move the Diversification slider and watch the Stress tests: some crises get better and others get worse, because each crisis hits different investments." },
          {
            p: "In our research, these differences roughly evened out. At the same level of risk, more diversified mixes did not lose less on average. We tested 19 holdings with history back to 2003, so your portfolio will differ.",
          },
          { p: "If the losses look too big for you, try lowering the risk slider first." },
        ],
      },
    ],
  },
  {
    title: "Customize to you. Use your own portfolio.",
    blocks: [
      {
        p: "Try the three example portfolios at the top, change one, or enter your own. You can use up to **{n}** tickers. A ticker is the short code for a fund or stock, such as VTI. It is usually on your statement. You may enter mutual funds, ETFs, or stocks. We do not support cryptocurrencies, except in the form of ETFs.",
      },
      { open: "funds", label: "Open Funds & amounts" },
      {
        fold: "Type it in",
        blocks: [
          {
            ol: [
              "Click **Start with an empty list**.",
              "Add each ticker.",
              "Choose **Shares**, **%** or **$**, and type how much you have of each.",
              "Click **Recalculate with these funds**.",
            ],
          },
        ],
      },
      {
        fold: "Upload a file",
        blocks: [
          {
            ol: [
              "Click **Download template** and open the file in Excel or another spreadsheet.",
              "Replace the examples with your tickers. Fill in one column: shares, dollars or percent.",
              "Save it as a CSV file.",
              "Click **Upload CSV**, then **Recalculate with these funds**.",
            ],
          },
          { p: "Your file is read in your browser and is not uploaded. If we don't have a ticker, only its name is sent to us, without amounts." },
        ],
      },
      { p: "**Your starting mix** then appears on the chart, so you can compare it with other mixes." },
    ],
  },
  {
    title: "More advanced analysis.",
    blocks: [
      {
        fold: "See all your accounts together",
        blocks: [{ p: "Put your 401(k), IRA and other accounts in one list or one file. If a ticker is in the file more than once, the amounts are added up. Taxes are not included." }],
      },
      {
        fold: "What is the curved line?",
        blocks: [
          {
            p: "The efficient frontier: the best return found at each level of risk, using only the investments in your list. If your starting mix is below it, another mix had a higher estimated return at the same risk.",
          },
        ],
      },
      { fold: "What would have to change?", blocks: [{ p: "**Trades** lists the moves from your starting mix to the selected mix." }] },
      { fold: "Change the years of history", blocks: [{ p: "In **Settings**, use 1 to 10 years of past prices. If the answer changes a lot, trust it less." }] },
      { fold: "Set limits", blocks: [{ p: "In **Settings**, set the least and most any one investment may be." }] },
    ],
  },
  {
    title: "Go further.",
    blocks: [
      { fold: "Share a view", blocks: [{ p: "The share button copies a link. The link includes the amounts you entered." }] },
      {
        fold: "Free and planned versions",
        blocks: [
          { p: "**Free now:** up to 30 tickers." },
          {
            p: "**Planned, $20 a year:** up to 100 tickers, a page that compares the balance of your original portfolio with the mix you chose, and a quarterly email with that comparison and something new to learn.",
          },
          { p: "**Planned, $100 a year:** how long your balance could last in retirement, using your own retirement planning assumptions." },
          { p: "The planned versions are not available yet, and details may change." },
          { link: PRICING_PATH, label: "See pricing" },
        ],
      },
    ],
  },
];

/** What Help lists, in order: the welcome, then the five steps (so a step's place here is its number). */
export const topics: Topic[] = [welcome, ...steps];
export const stepLine = (n: number) => `Step ${n} of ${steps.length}`;
