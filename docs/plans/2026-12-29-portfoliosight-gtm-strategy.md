# PortfolioSight go-to-market strategy

Date: 2026-12-29. Status: draft for Jeff. Internal. This document sends, posts and builds nothing.

- **Input:** the podcast review, `/home/jeff/programming/ai-website/docs/reviews/2026-12-29-podcast-gtm-strategies.md`. A number in square brackets, such as [35], is a tactic number in that review and shows only where an idea came from.
- **Request:** `docs/handoffs/2026-12-29-gtm-tactics-from-podcast-prompt.md`. On 2026-12-29 Jeff changed the deliverable from a review of tactics to this strategy, and gave the planned prices in section 4.
- **Rules kept:** no tester names, no promise of returns, no advice wording, no numbers from the podcast, no paid advertising before the site is public.
- **Short names:** ROADMAP is `ROADMAP.md`. Spec is `docs/specs/2026-10-13-portfoliosight-demo-design.md`. Login spec is `docs/specs/2026-11-15-portfoliosight-otp-login-design.md`. Research is `docs/reviews/2026-10-12_research_03_competitive_landscape.md`, dated 2026-10-12 and not rechecked since.

## 1. The strategy

1. **Who first:** the person who has a new 401(k) or IRA, sees a list of funds, and chooses nothing.
2. **Problem:** they cannot see what each choice has meant in good years and bad years, so they freeze.
3. **Offer:** a free page that takes their own fund list and shows, from real price history, how mixes of those funds behaved at each level of risk. It is education, not advice.
4. **How they find us:** today only by Jeff's personal invitation. After the launch gate: plain long pages that answer fund-list questions, short posts that point to those pages, and one community that Jeff answers by hand.
5. **How it earns:** the free page stays free. Two planned yearly tiers, $20 and $100, neither built, are for the people who come back with more accounts or with retirement questions.

## 2. First audience

| | Person | Needs from us | State today |
|---|---|---|---|
| A | Starts a job, gets a 401(k) with a limited fund list, freezes | A result from their own fund list, in plain words | The free page does it: a list of 2 to 30 funds (ROADMAP:16-17) |
| B | Has several retirement and taxable accounts, wants one view | More than 30 funds, files from each broker | Broker file formats: parked by Jeff on 2026-12-29 (listed at ROADMAP:52-53). More than 30 funds: the paid tier (ROADMAP:54-55) |
| C | Older saver, needs large plain steps | How long the balance lasts | Not built. A pension planner is parked (ROADMAP:85) |

**Lead with A.** Reasons:

- It is the mission in Jeff's words: a free website for anyone with an IRA or 401(k) who is unsure which options to choose.
- A needs nothing that is parked or unbuilt. B and C do.
- The research found this place empty: the one consumer product for 401(k) fund lists closed its consumer service in November 2022 (research:31). B competes with a free tool that links accounts (research:14).
- C needs wording about age and goals, which the spec lists as a failure because it reads as personal advice (spec:675).

**What we give up:** early income, because A needs only the free page (that A pays least is my assumption, not a measurement). B, the likely buyer of the $20 tier, comes second. C waits for the $100 tier. The investing hobbyist, whom the spec named (spec:10), is not addressed; the research says that group avoids fees (research:59).

**How testers can prove this wrong.** Question 1 in section 7 asks each tester which person they are. The choice is wrong if:

- testers who say they are A cannot get a result from their own fund list without help, even with the new intro; or
- the testers who return without a reminder are mostly B or C; or
- A testers say the page did not help them choose.

The spec's first testers were friends with the federal retirement plan (spec:10), so the group may hold few A people. If so, each tester introduces one (section 6). Jeff sets the count that decides.

## 3. The message

- **One line:** "See how the funds in your 401(k) behaved, in good years and bad, before you choose."
- **The problem in the customer's words** (a draft; replace it with real answers to question 2): "My plan gave me a list of funds. I did not know which to pick, so I picked nothing."

**Proof we can honestly show:**

- Real price history. Cards for the 2008, March 2020 and 2022 falls, with no number for a mix that mostly did not exist (ROADMAP:18-20). A bad year and a typical year at each risk level (ROADMAP:9-11).
- The person's file is read in the browser and is not uploaded (`web/src/copy.ts:100`). No account is linked (spec:158).
- A test that went against us. The page already says that more diversification did not give a better bad year at the same risk (`web/src/copy.ts:33`; `docs/reviews/2026-11-07-fixed-risk-experiment-v3-report.md:7-11`).

**What we never say:**

- "You should", "we recommend", "the best funds for you" (spec:675, spec:692).
- Any promise of a return or of a smaller loss, or that more diversification protects.
- Anything about the reader's age or goals on the page.
- That the trades list is a recommendation (the footer denies it, `web/src/copy.ts:144`).
- The name of any other product of Jeff's, a claim to match or beat a named competitor, or a number from the podcast.

## 4. The offer and the ladder

| Tier | Price | What | State |
|---|---|---|---|
| Free | $0 | Up to 30 funds, the whole page of today | Live for testers (`web/wrangler.jsonc:37`) |
| Planned | $20 a year | Up to 100 funds. A quarterly email with the trades that rebalance the portfolio. Original against new portfolio performance | Not built. The 100-fund limit exists for the admin only (`web/wrangler.jsonc:38`); PR #266 is a draft spec that gives it by login email |
| Planned | $100 a year | How the balance lasts through retirement | Not built |

- The prices are Jeff's, given 2026-12-29. They are planned, not final.
- The ladder follows one person over time: first plan (A, free), several accounts (B, $20), retirement (C, $100).
- **Legal flag.** The quarterly email tells a paying person which funds to buy and sell. That may count as investment advice. The footer says PortfolioSight gives no recommendation and is not registered with a regulator (`web/src/copy.ts:144`). A lawyer must check the email before it is sold. The $100 tier needs the same check, because it is about a person's age and goals.
- Emails, payments and accounts are parked on the ROADMAP (ROADMAP:85-86) and forbidden inside the demo (spec:694). Each tier needs its own spec and plan. The ROADMAP's paid tier (ROADMAP:54-55) lists other content and needs an update then.
- Against the research (2026-10-12): the lowest paid prices it lists are about $7 to $8 a month (research:17, 19, 23), so $20 a year is below every published paid price in its table. It also warns that the free audience of the largest tool did not pay (research:59). Jeff's standing view: one customer is a win (`docs/reviews/2026-10-12_addendum_user_feedback_and_decisions.md:20`).

## 5. Short form, long form, lead form

Source: tactic [35]. Short form gets attention. Long form builds trust. Lead form is an easy way for a person to signal interest.

**Short form** tells a person the page exists. Public posts wait for the launch gate. First pieces, in Jeff's own words [39, 41]:

1. One picture of the three crisis cards for the five funds of the federal plan, with one line: the same funds in three different falls.
2. A short screen recording: the risk slider moves, and the bad year and the typical year change.
3. A short note on why Jeff built it [40].

**Long form** lets a person judge whether to trust the page. First pieces:

1. The intro and the Help page, in design today.
2. "What we tested and what we found": the diversification tests in plain words, with the result that went against us.
3. One worked example: a fund list entered, step by step, to a result.

Pages for each plan provider are parked on the ROADMAP (ROADMAP:85-86). They are a later long form, not a new idea.

**Lead form today: there is none.**

- A stranger gets a page that says the site is open to invited testers (`web/worker/access.ts:233`). An address that is not on the list gets no code and no way to ask (login spec:278). Testers are added by hand.
- The share dialog sends a fixed message to an address the tester types (`web/worker/share.ts:35-37`). The site does not keep that address (`web/worker/share.ts:360-370`), and the person who receives it cannot sign in (login spec:232-233). It captures no lead.
- The ticker request list records which funds people want, not who wants them (`web/worker/tickerRequests.ts:5-9`).

Proposed lead forms: "Request access" now (decision 5), "Tell me when it is ready" after launch (decision 8) [1, 36].

## 6. Phases with gates

No dates. A phase ends when its gate is met. Public marketing stays blocked until the price data terms are in place (decision 3).

**Now: with the named testers.** Not blocked.

- Goal: learn if A is the right first audience, and if a new person gets a result alone.
- Jeff sends the questions of section 7 himself, one tester at a time [2, 3, 41].
- Jeff watches a few testers use the page with their own fund list and does not help. He notes where each one stops [10, 11].
- Jeff asks each tester for one introduction to a person with a new 401(k) or IRA, and adds that person by hand. Friends and introduced people are counted apart [23, 26].
- Jeff keeps one sheet outside the repository: tester number, which person (A, B, C), who introduced them, got a result alone, came back without a reminder, their words [5, 25].
- The UI session puts the intro and the Help page live.
- Gate: answers from the number of testers Jeff sets. The first audience is confirmed or changed. A tester of that audience gets a result alone.

**Before public launch.**

- Goal: be ready for strangers.
- Jeff settles the terms for the price data (decision 3).
- Jeff has a lawyer check the quarterly trades email and the retirement tier (decision 4).
- A session builds the lead form and the source question from a spec and plan, after Jeff's yes (decision 5) [2, 36].
- Jeff writes the first pieces of section 5; a session may draft. Nothing is published [35, 41].
- A session checks the 2026-10-12 competitor facts again [8].
- Gate: the price data terms are in place. The lead form is live and each new sign-up has a source. The lawyer's answer is in hand. One long piece is ready.

**Launch.**

- Goal: strangers of the first audience reach a result.
- Jeff opens the site: one setting and a deploy (spec:518, login spec:235-236). Only Jeff does this.
- Jeff publishes the long pieces, then the short pieces that link to them. Each ends at the site or the lead form [35, 36].
- Jeff picks one community where people ask about their 401(k) choices. He answers real questions by hand, says who he is, follows the group's rules, and links only when it fits [30].
- Jeff counts the measures of section 8 each week [25]. No paid advertising in this phase.
- Gate: strangers, not only friends, get a result and some return. The source is known for most sign-ups. Jeff sets the numbers.

**After launch.**

- Goal: learn if anyone will pay before a tier is built.
- A session builds a "Tell me when it is ready" button beside each planned tier. It says plainly that the tier is not built. No false checkout [1, 12].
- The $20 tier is built only after the count Jeff sets (decision 8), from a new spec and plan [14, 28].
- Pages per plan provider return from the parked list (ROADMAP:85-86) [42]. For audience B, broker file formats come back (parked by Jeff on 2026-12-29; ROADMAP:52-53) [48].
- Jeff considers paid advertising only here, with a source recorded for each sign-up [44].
- Gate: none. Each test has an end and a pass mark that Jeff sets before it starts [14, 16].

## 7. Questions for the testers (draft)

Jeff reads, edits and sends this himself, one person at a time, from his own address. No session sends it. Pattern: `/home/jeff/programming/ai-website/docs/marketing/email/waitlist-five-questions.md`.

> Subject: Six short questions about PortfolioSight
>
> Hi [first name],
>
> Thank you for testing PortfolioSight. I want to make sure it solves a problem people really have. Would you answer six short questions? One line each is plenty. Just reply to this email.
>
> 1. Which is closest to you? (a) I have a 401(k) or IRA with a list of funds and I am not sure what to choose. (b) I have several accounts and want to see them as one portfolio. (c) I am near or in retirement and want plain steps. (d) Something else.
> 2. What do you want to be able to do with your savings that you cannot do today?
> 3. What have you tried, and where did it go wrong?
> 4. What do you use today to decide: a website, a spreadsheet, a person, nothing? Do you pay for any of it?
> 5. When you opened PortfolioSight, did you get to a result with your own funds? If not, where did you stop?
> 6. Who told you about PortfolioSight? Do you know one person with a new 401(k) or IRA who should see it?
>
> I read every reply myself.
>
> Thanks,
> Jeff

Question 4 asks what they use and pay for today in place of a price question (decision 7).

## 8. What we measure

| Measure | Does the site measure it today? |
|---|---|
| Invited | No. Jeff's own list, outside the repository (login spec:133-134) |
| Signed in | Not in the site. Cloudflare keeps a login record in its dashboard (login spec:292-294). The Worker keeps nothing from the login (`web/worker/access.ts:6-8`) |
| Got a result from their own fund list | No. The service uses the visitor's address only for a rate limit held in memory (`portfoliosight/api/app.py:102-104`, `portfoliosight/api/limiter.py:16-25`) |
| Came back without a reminder | No |
| Shared a view | No lasting count. Only the day's counts per sender address, for the limit, deleted when the day changes (`web/worker/share.ts:286-287`) |
| Asked about a paid tier | No. There is no lead form |
| Funds people want that we lack | Yes. A count per ticker, by file upload or picker, with first and last day (`web/worker/tickerRequests.ts:138`). The admin reads the list (`web/worker/index.ts:240`) |
| Where a visitor or tester came from | **No. Nothing is recorded** |

**Where a visitor came from, checked in the code.** I searched `web/worker`, `web/src`, `web/index.html`, `web/wrangler.jsonc` and `portfoliosight/api` for a referrer, a campaign tag and an analytics script. No code reads or stores any of them.

- The only two matches stop a referrer from being passed on: `web/worker/admin.ts:81` and `web/src/App.tsx:596`.
- The page reads only its own twelve address keys and rewrites the address (`web/src/state/url.ts:1-2`, `web/src/state/url.ts:150`), so a campaign tag on a link is dropped.
- `web/wrangler.jsonc:1-40` sets no logging or analytics. The spec allows "no tracking beyond Cloudflare's own analytics" (spec:158).

**Missing:** the source, the count of people who got a result, return visits, a lasting share count, a lead list.

**Without code, now:** Jeff's sheet (section 6) and questions 5 and 6 give the source, the result and the introductions for the testers.

**Targets:** none are set, and I give none. Proposal: Jeff sets one number for each gate in section 6 before that phase starts.

## 9. Risks

| Risk | What we do |
|---|---|
| The first audience asks "what should I pick". An answer is advice | The wording rules of section 3. The lawyer's check (decision 4) |
| The launch gate is unclear. The ROADMAP wants a data license before marketing (ROADMAP:56-59). The spec says that license step retired on 2026-12-09 (spec:513), yet still says the site opens after the license is bought (spec:518, spec:686) | Decision 3. No public step before it is settled |
| A free audience does not pay (research:59) | Keep cost low. Test with the button before a tier is built (decision 8) |
| The page is too much for a person who freezes | The intro and Help page in design. Jeff watches testers and does not help |
| Testers are friends. Their praise does not show that strangers will come [23] | Count friends and introduced people apart. Ask for an action, not an opinion [12] |
| The login allows 50 people, shared with another application of the team (login spec:136-142) | Check the count before each batch of invitations. The cap ends when the site opens |
| The footer names three other products (`web/src/copy.ts:146-152`). Jeff ruled on 2026-12-29 that none is named to users | Decision 6 |
| A tester's fund has a wrong price. Symbols with known wrong prices are withheld today (spec:359) | Keep the rule. Tell a tester plainly when a fund is withheld |

## 10. Decisions for Jeff

1. **Which person do we speak to first?**
   - a (recommended): the person with a new 401(k) fund list who freezes. Cost: little income at first, because this person needs only the free page.
   - b: the person with several accounts who wants one view. Cost: needs broker file formats and more than 30 funds, both not built, and competes with free tools that link accounts.
   - c: the older saver. Cost: needs the retirement tier, not built, and wording about age that reads as advice.
2. **May Jeff send the six questions in section 7 to the testers, by his own hand?**
   - y (recommended). Cost: Jeff's time for each email and each reply.
   - n. Cost: the first audience stays a guess.
3. **What must be in place before any public marketing?** The ROADMAP and the spec disagree (section 9).
   - a (recommended): written terms from the price data supplier that allow results computed from its prices on a public site, and later on a paid one. Then the ROADMAP is corrected. Cost: time, and perhaps a higher data price.
   - b: the 2026-11-16 ruling is enough (the data is used for analysis and results and is not passed on). The ROADMAP item is removed. Cost: no wait, but a risk if the supplier's terms disagree, more so once a tier is sold.
4. **Lawyer's check before any page describes the quarterly trades email?**
   - y (recommended). Until the answer comes, the intro names the tier and the price and describes the email in general words. Cost: a lawyer's fee and a wait.
   - n. Cost: the page may offer something that needs a registration PortfolioSight does not have.
5. **Add a "Request access" form to the page that strangers see today?** It asks for an email address, which person they are (question 1), and how they heard.
   - y (recommended). Cost: a spec, a plan and a small build. The site would store email addresses for the first time, so it needs a privacy line.
   - n. Cost: no lead form and no source until launch. Jeff keeps both by hand.
6. **Remove the footer line that names three other products?**
   - y (recommended). It follows the 2026-12-29 ruling. Cost: a small change, plus a recorded change to a frozen check that expects those links (spec:552; `assertions/2026-10-13-portfoliosight-demo-design/tests/test_a_ps_48_plain_language_disclaimer.py:440`).
   - n. Cost: the page keeps naming other products against the ruling.
7. **Do the tester questions name the planned prices?**
   - a (recommended): no. Ask what they use and pay for today. Cost: no price signal from testers until the button of decision 8 exists.
   - b: yes, name $20 and $100. Cost: friends say yes to be kind, and it looks like demand.
8. **Build the $20 tier only after a set number of people press "Tell me when it is ready"?** Jeff sets the number.
   - y (recommended). Cost: the tier comes later. The button itself needs a small build after launch.
   - n. Cost: the tier may be built for nobody.

## Not checked

- The Cloudflare dashboard: the login record, and what Cloudflare's own analytics show for this site.
- The terms of the current price data supplier.
- Competitor prices and facts after 2026-10-12.
- Whether the quarterly email is investment advice. That is the lawyer's question.
- Podcast speaker names: the transcript has no speaker labels. I checked the quote of tactic [35] at transcript lines 446-449 and 746.
