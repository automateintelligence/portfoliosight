# PortfolioSight pricing page and "Request access" form: design spec

Status: approved by the owner, 2026-12-29 (PS-UI-Q13). Plan:
`docs/plans/2026-12-29-portfoliosight-pricing-page-plan.md`. Owner's direction, 2026-12-29:
`docs/plans/2026-12-29-portfoliosight-gtm-strategy.md` sections 4 to 6, decisions E and G.

## 1. Why

We build the $20 version only after at least 10 people ask for it; 50 is the goal. Today a person has
no way to ask: every page needs a login, and an address that is not on the list gets no code. This
page shows the versions, says which are not built, and takes the request.

Not in this work: payment, accounts, the paid versions, any automatic access, a newsletter.

## 2. What a person sees

`portfoliosight.ai/pricing`, without a login:

```
PortfolioSight
See how your investments would have behaved, in good years and bad, before you choose.

┌ Free ───────────────┐ ┌ $20 a year ─────────┐ ┌ $100 a year ────────┐
│ In testing now      │ │ Planned, not built  │ │ Planned, not built  │
│ Up to 30 tickers    │ │ Up to 100 tickers   │ │ How long your       │
│ Three crises        │ │ Compare your        │ │ balance could last  │
│ The moves from your │ │ original portfolio  │ │ in retirement, using│
│ mix to another mix  │ │ with the mix you    │ │ your own retirement │
│                     │ │ chose               │ │ planning assumptions│
│                     │ │ A quarterly email   │ │                     │
│ [Request access]    │ │ [Request access]    │ │ [Request access]    │
└─────────────────────┘ └─────────────────────┘ └─────────────────────┘
Prices are planned and may change. Historical math, not investment advice.
```

**Request access** opens the form on the same page, with that version already chosen:

1. Your email
2. Which version: Free, $20 a year, $100 a year
3. Which is closest to you? The five answers of question 1 in the strategy, section 7
4. How did you hear about PortfolioSight? A friend or family member, Jeff, a search, a post, other
5. [Send request]

> Asking costs nothing and is not an order. We use your email only to answer this request. To have it
> deleted, write to support@automateintelligence.ai.

After sending: "Thank you. We read every request and will write to you." The answer is the same for a
new address, a repeated one and one that already has access, so the form tells nobody who is a tester.

Two places on the site open this page once it is live (owner, 2026-12-29): a "Pricing" item in the top
bar, and a "See pricing" button in Help under "Free and planned versions".

## 3. Approaches

- **Our own page and form on the site we have (recommended).** One small page, and the requests are
  kept in the same kind of store as today's ticker requests. No new supplier sees the addresses.
- An outside form service with a link: live sooner, but another company holds the addresses.
- A page inside the app: least work, but it stays behind the login, so no stranger can see it.

## 4. How it works

- **Open to everyone: two addresses only.** `/pricing` and the form's own `POST /api/access-requests`.
  Everything else keeps the login. Two locks change for these exact paths: Cloudflare Access (one
  more application with a bypass rule, set by `scripts/cloudflare_access.py`) and the Worker's gate
  (`web/worker/index.ts`, an exact list of paths, closed for anything not on it).
- **The page stands alone:** the Worker writes one HTML page with its own styles, because the app's
  files stay behind the login. The page has no JavaScript.
- **Stored:** email, version, situation, source and day, in a new Durable Object beside
  `TICKER_REQUESTS`. Not stored: network address, portfolio, browser details. One row for each email
  and version, so a person who asks twice counts once.
- **Refused:** a wrong Origin, an answer that is not on the list, a body over 2 KB, a malformed email.
- **Limits:** 3 requests a day from one network address (held for the day only) and 200 a day in
  total. A hidden field catches simple robots. If robots still get through, Cloudflare Turnstile is
  the next step.
- **Reading them:** the owner opens `/admin/requests`, an admin-only list with the count for each
  version and source, a CSV download and a delete button for each row. Anyone else gets "not found".
  It has its own address because Cloudflare opens a path for every method: a list at the form's own
  address would be outside the login. Friends and strangers are told apart by the source.
- **An email to the owner for each new request:** version, situation, source and a link to the list.
  Not the person's address. A repeated request sends none. If the email fails, the request is still saved.
- **Giving access stays by hand:** the owner adds the address to the login list. The login allows 50 people.

## 5. Limits of this design

- The site would store email addresses for the first time. The owner deletes a row on request.
- A request is a sign of interest, not a sale. Nobody has checked with a lawyer that the paid versions
  need no registration, so the page promises no date.
- Checked on the real account, 2026-12-29, reading only: HearthSight has public paths with a bypass
  rule beside a login for its whole hostname. The same shape is used here. The live check after the
  change proves it for this site.
- Cloudflare's browser check stays in front of `/pricing`, as for every page of the site.

## 6. Expectations

- **S1** A stranger without a login opens `/pricing` on a phone and a desktop and sends a request.
- **S2** The owner sees that request in the list, with its version and source.
- **S3** A second request from the same email for the same version leaves the count as it was.
- **F1** The store cannot be reached: the person is told that the request was not saved.
- **M1** No other path answers without a login. A test tries each known path and variants of the two
  open ones (`/pricing/`, `/PRICING`, `/pricing/../`, encoded forms).
- **M2** No page says or suggests that a planned version can be bought or used today.
- **M3** An email address never appears in a log line, an address bar or another visitor's answer.

## 7. Decided by the owner, 2026-12-29

1. The page opens to everyone as soon as it is built. The owner sees pictures of it first.
2. The owner gets an email for each request, plus the list.
