# PortfolioSight go-to-market strategy

Date: 2026-12-29. Status: draft for Jeff. Internal. This document sends, posts and builds nothing.

- **Input:** the podcast review, `/home/jeff/programming/ai-website/docs/reviews/2026-12-29-podcast-gtm-strategies.md`. A number in square brackets, such as [35], is a tactic number in that review and shows only where an idea came from.
- **Request:** `docs/handoffs/2026-12-29-gtm-tactics-from-podcast-prompt.md`. On 2026-12-29 Jeff changed the deliverable from a review of tactics to this strategy, and gave the planned prices in section 4.
- **Rules kept:** no tester names, no promise of returns, no advice wording, no numbers from the podcast, no paid advertising before the site is public.
- **Short names:** ROADMAP is `ROADMAP.md`. Spec is `docs/specs/2026-10-13-portfoliosight-demo-design.md`. Login spec is `docs/specs/2026-11-15-portfoliosight-otp-login-design.md`. Research is `docs/reviews/2026-10-12_research_03_competitive_landscape.md`, dated 2026-10-12 and not rechecked since.

## 1. The strategy

1. **Who:** anyone who is deciding on an allocation, for a new account or to change an old one. An allocation is how money is split between investments, such as stocks, bonds and real estate.
2. **Problem:** they cannot see what each choice has meant in good years and bad years, so they freeze and choose nothing.
3. **Offer:** a free page that takes their own list of funds and shows, from real price history, how mixes of those funds behaved at each level of risk. It is education, not advice.
4. **How they find us:** today only by Jeff's personal invitation. After launch: plain long pages that answer allocation questions, short posts that point to those pages, and one community that Jeff answers by hand. A quarterly email then keeps the name in front of subscribers.
5. **How it earns:** the free page stays free. Two planned yearly versions, $20 and $100, are for people who come back. A pricing page with a "Request access" button shows who wants them before we build.

## 2. Audience

Decided by Jeff, 2026-12-29: we do not single out 401(k) investors. The audience is **anyone deciding on a new account or a new allocation**. Three kinds of people are in it:

| Person | Needs from us | State today |
|---|---|---|
| Is opening an account or choosing from a plan's fund list | A result from their own list, in plain words | The free page does it: 2 to 30 funds (ROADMAP:16-17) |
| Has several accounts, wants one view | More than 30 funds; one file with everything in it | 100 funds: live 2026-12-29 for chosen testers. Broker file formats: parked by Jeff on 2026-12-29; the CSV template works |
| Is near or in retirement | How long the balance lasts | Not built: the $100 version |

**The moment matters more than the person.** All of them arrive when they must decide, so every message speaks to the decision, not to an age, a job or an account type.

**What we give up:** a wide audience is harder to reach with one post than a narrow one. So each short piece takes one situation as its example, such as a first plan at a new job or two old accounts, while the site speaks to everyone.

**How testers can prove this wrong.** The audience is too wide if testers in one situation get a result and come back, and the others do not. Question 1 in section 7 shows which situation each tester is in.

## 3. The message

- **One line:** "See how your investments would have behaved, in good years and bad, before you choose."
- **The feeling behind it** (Jeff's words in the intro): "Find a risk level that lets you sleep peacefully at night."
- **The problem in the customer's words** (a draft; replace it with real answers to question 2): "I had a list of funds. I did not know which to pick, so I picked nothing."

**Proof we can honestly show:**

- Real price history. Cards for the 2008, March 2020 and 2022 falls, with no number for a mix that mostly did not exist (ROADMAP:18-20). A bad year and a typical year at each risk level (ROADMAP:9-11).
- The person's file is read in the browser and is not uploaded (`web/src/copy.ts:100`). No account is linked (spec:158).
- A test that went against us. The page already says that more diversification did not give a better bad year at the same risk (`web/src/copy.ts:33`; `docs/reviews/2026-11-07-fixed-risk-experiment-v3-report.md:7-11`).

**What we never say:**

- "You should", "we recommend", "the best funds for you" (spec:675, spec:692).
- An example split, such as a fixed share of stocks and bonds. A reader could take it as the right one.
- Any promise of a return or of a smaller loss, or that more diversification protects.
- Anything about the reader's age or goals on the page.
- That the trades list is a recommendation (the footer denies it, `web/src/copy.ts:144`).
- In the intro or Help, the name of any other product of Jeff's. Anywhere, a claim to match or beat a named competitor, or a number from the podcast.

## 4. The offer and the ladder

Decided by Jeff, 2026-12-29.

| Version | Price | What | State |
|---|---|---|---|
| Free | $0 | Up to 30 funds, the whole page of today, with Trades | Live for testers (`web/wrangler.jsonc:37`) |
| Planned | $20 a year | Up to 100 funds. A page that compares the balance of the original portfolio with the mix the person chose. A quarterly email with that comparison and something to learn | The 100-fund limit works by login email (PR #266). The page, the email and payment are not built |
| Planned | $100 a year | How the balance lasts through retirement, from the person's own retirement planning assumptions | Not on the website; in Excel and partly in Python |

- The prices are planned, not final.
- **The $20 version never sends trades.** The first idea, an email with what to buy and sell, is dropped. The aim is a version that needs no adviser registration. Trades stays a page that the person opens.
- **The quarterly email has three jobs:** report the comparison, teach one thing, and keep the PortfolioSight name present. It also shows the quarters in which the original portfolio did better.
- **Not confirmed:** we have not checked with a lawyer that a paid report about a person's own portfolio, or the retirement version, needs no registration.
- Emails, payments and accounts are parked on the ROADMAP (ROADMAP:85-86) and forbidden inside the demo (spec:694). Each version needs its own spec and plan. The site would store portfolios and email addresses for the first time.
- Against the research (2026-10-12): the lowest paid prices it lists are about $7 to $8 a month (research:17, 19, 23), so $20 a year is below every published paid price in its table. It also warns that the free audience of the largest tool did not pay (research:59).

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

- A stranger meets the login on every page. An address that is not on the list gets no code and no way to ask (login spec:278). Testers are added by hand.
- The share dialog sends a fixed message to an address the tester types (`web/worker/share.ts:35-37`). The site does not keep that address (`web/worker/share.ts:360-370`), and the person who receives it cannot sign in (login spec:232-233). It captures no lead.
- The ticker request list records which funds people want, not who wants them (`web/worker/tickerRequests.ts:5-9`).

**The lead form we will build (Jeff, 2026-12-29):**

1. A **pricing page** shows the free version and the two planned ones, and says plainly which are not built.
2. A **"Request access"** button on it opens the form.
3. The **form** asks for an email address, which version, the person's situation (question 1), and how they heard of us [1, 2, 36].

The same form gives new testers and the count of people who want the $20 version. It needs its own spec: today the login covers every page of the site, so a stranger cannot open a pricing page until part of the site is public.

## 6. Phases with gates

No dates. A phase ends when its gate is met.

**Now: with the named testers.**

- Goal: learn if a new person gets a result alone, and if anyone would pay.
- Jeff sends the questions of section 7 himself, one tester at a time [2, 3, 41].
- Jeff watches a few testers use the page with their own list and does not help. He notes where each one stops [10, 11].
- Jeff asks each tester for one introduction to a person who is deciding on a new account or a new allocation, and adds that person by hand. Friends and introduced people are counted apart [23, 26].
- Jeff keeps one sheet outside the repository: tester number, situation, who introduced them, got a result alone, came back without a reminder, would subscribe today, their words [5, 25].
- The UI session puts the intro and Help live.
- Gate: testers get a result alone. Jeff has answers from the number of testers he sets.

**Before public launch.**

- Goal: be ready for strangers.
- A session writes the spec for the pricing page and the "Request access" form, then builds them after Jeff's yes [1, 2, 36].
- Jeff writes the first pieces of section 5; a session may draft [35, 41].
- A session checks the 2026-10-12 competitor facts again [8].
- Gate: the pricing page and the form are live and each request has a source. One long piece is ready.

**Launch.**

- Goal: strangers reach a result.
- Jeff opens the site: one setting and a deploy (spec:518, login spec:235-236). Only Jeff does this.
- Jeff publishes the long pieces, then the short pieces that link to them. Each ends at the site or the pricing page [35, 36].
- Jeff picks one community where people ask how to choose investments. He answers real questions by hand, says who he is, follows the group's rules, and links only when it fits [30].
- Jeff counts the measures of section 8 each week [25]. No paid advertising in this phase.
- Gate: strangers, not only friends, get a result and some return. The source is known for most requests.

**After launch.**

- Goal: build the $20 version only when people ask for it.
- **At least 10 people request the $20 version before we build it. The goal is 50** (Jeff, 2026-12-29) [14, 28]. Friends and strangers are counted apart, because friends may be kind [23].
- A session then writes its spec and plan: accounts, payment, the comparison page and the quarterly email.
- Pages per plan provider return from the parked list (ROADMAP:85-86) [42]. Broker file formats return if there is traction (ROADMAP "Next") [48].
- Jeff considers paid advertising only here, with a source recorded for each request [44].
- Each test has an end and a pass mark that Jeff sets before it starts [14, 16].

## 7. Questions for the testers (draft)

Jeff reads, edits and sends this himself, one person at a time, from his own address. No session sends it. Pattern: `/home/jeff/programming/ai-website/docs/marketing/email/waitlist-five-questions.md`.

> Subject: Seven short questions about PortfolioSight
>
> Hi [first name],
>
> Thank you for testing PortfolioSight. I want to make sure it solves a problem people really have. Would you answer seven short questions? One line each is plenty. Just reply to this email.
>
> 1. Which is closest to you? (a) I am choosing investments for a new account. (b) I want to change how an account I already have is invested. (c) I have several accounts and want to see them as one portfolio. (d) I am near or in retirement. (e) Something else.
> 2. What do you want to be able to do with your savings that you cannot do today?
> 3. What have you tried, and where did it go wrong?
> 4. What do you use today to decide: a website, a spreadsheet, a person, nothing? Do you pay for any of it?
> 5. When you opened PortfolioSight, did you get to a result with your own investments? If not, where did you stop?
> 6. I plan a $20 a year version: up to 100 tickers, a page that compares the balance of your original portfolio with the mix you chose, and a report by email every three months. It isn't built yet. If it were ready, would you subscribe today? If not, what is missing? A $100 a year version would also show how long your money could last in retirement. Would you want that one?
> 7. Who told you about PortfolioSight? Do you know one person who is choosing investments now and should see it?
>
> I read every reply myself.
>
> Thanks,
> Jeff

A yes to question 6 is a sign, not a sale. The request count of section 6 is the test.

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
| A visitor asks "what should I pick". An answer is advice | The wording rules of section 3 |
| The paid versions still need an adviser registration, even without trades | The $20 version reports and teaches only (section 4). Not confirmed by a lawyer; the cheapest moment to ask is with a finished sample email, before anyone pays |
| The price data supplier's terms do not allow our use, more so once people pay | Jeff decided on 2026-12-29 that the 2026-11-16 ruling stands: the data is used for analysis and results and is not passed on, so no license step blocks marketing. The terms were not read again |
| A free audience does not pay (research:59) | Keep cost low. Count the requests before the $20 version is built (section 6) |
| The page is too much for a person who freezes | The intro and Help page in design. Jeff watches testers and does not help |
| Testers are friends. Their praise does not show that strangers will come [23] | Count friends and introduced people apart. Ask for an action, not an opinion [12] |
| The login allows 50 people, shared with another application of the team (login spec:136-142) | Check the count before each batch of invitations. The cap ends when the site opens |
| A tester's fund has a wrong price. Symbols with known wrong prices are withheld today (spec:359) | Keep the rule. Tell a tester plainly when a fund is withheld |

## 10. Decisions, all taken by Jeff on 2026-12-29

| | Decision |
|---|---|
| A | The audience is anyone deciding on a new account or a new allocation, not only 401(k) investors |
| B | Jeff sends the tester questions himself |
| C | The 2026-11-16 ruling on price data stands. No license step before marketing |
| D | The $20 version is changed, with the aim that it needs no registration: no trades by email |
| E | A pricing page with a "Request access" button that opens the lead form |
| F | The tester questions name the prices and ask if the person would subscribe today |
| G | At least 10 requests before the $20 version is built; 50 is the goal |

## Not checked

- The Cloudflare dashboard: the login record, and what Cloudflare's own analytics show for this site.
- The terms of the current price data supplier.
- Competitor prices and facts after 2026-10-12.
- Whether a paid report about a person's own portfolio, or the retirement version, needs a registration.
- Podcast speaker names: the transcript has no speaker labels. I checked the quote of tactic [35] at transcript lines 446-449 and 746.
