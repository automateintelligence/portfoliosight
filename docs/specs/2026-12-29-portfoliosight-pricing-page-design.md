# PortfolioSight pricing page and "Request access" form: design spec

Status: approved by the owner, 2026-12-29 (PS-UI-Q13). Plan:
`docs/plans/2026-12-29-portfoliosight-pricing-page-plan.md`. Owner's direction, 2026-12-29:
`docs/plans/2026-12-29-portfoliosight-gtm-strategy.md` sections 4 to 6, decisions E and G.

## 1. Why

We build the $20 version only after at least 10 people ask for it; 50 is the goal. Today a person has
no way to ask: every page needs a login, and an address that is not on the list gets no code. This
page shows the versions, says how each can be had, and takes the request.

Not in this work: payment, accounts, the paid versions, any automatic access, a newsletter.

## 2. What a person sees

`portfoliosight.ai/pricing`, without a login:

```
PortfolioSight
See how your investments would have behaved, in good years and bad, before you choose.

┌ Free ───────────────┐ ┌ $20 a year ─────────┐ ┌ $100 a year ────────┐
│ In testing now      │ │ Available in some   │ │ Available upon      │
│                     │ │ areas.              │ │ request.            │
│ Up to 30 tickers    │ │ Up to 100 tickers   │ │ How long your       │
│ Three crises        │ │ Compare your        │ │ balance could last  │
│ The moves from your │ │ original portfolio  │ │ in retirement, using│
│ mix to another mix  │ │ with the mix you    │ │ your own retirement │
│                     │ │ chose               │ │ planning assumptions│
│                     │ │ A quarterly email   │ │                     │
│ [Request access]    │ │ [Request access]    │ │ [Request access]    │
└─────────────────────┘ └─────────────────────┘ └─────────────────────┘
Historical math, not investment advice.
```

The logo stands beside the name at the top, and "Back to the main page" is a link of its own (owner,
2026-12-30).

The $20 card says "Available in some areas." and the $100 card "Available upon request."; the line about
planned prices is gone (owner, 2026-12-30).

The $100 card starts with "Everything with the $20 plan, plus:" (owner, 2026-12-30).

**Request access** opens the form on the same page, with that version already chosen:

1. Your email
2. Which version: Free, $20 a year, $100 a year
3. Which is closest to you? The five answers of question 1 in the strategy, section 7
4. How did you hear about PortfolioSight? A friend or family member, email, a search, a post, other
5. [Send request]

> Asking costs nothing and is not an order. We use your email only to answer this request. To have it
> deleted, write to support@automateintelligence.ai.

After sending: "Thank you. We read every request and will write to you." The answer is the same for a
new address, a repeated one and one that already has access, so the form tells nobody who is a tester.

Two places on the site open this page once it is live (owner, 2026-12-29): a "Pricing" item in the top
bar, and a "See pricing" button in Help under "Free and paid versions".

## 3. Approaches

- **Our own page and form on the site we have (recommended).** One small page, and the requests are
  kept in the same kind of store as today's ticker requests. No new supplier sees the addresses.
- An outside form service with a link: live sooner, but another company holds the addresses.
- A page inside the app: least work, but it stays behind the login, so no stranger can see it.

## 4. How it works

- **Open to everyone:** the landing page `/` with its two pictures, `/pricing`, and the form's own
  `POST /request-access` (section 8). Everything else keeps the login: Cloudflare's own login stands in
  front of `/login`, `/api` and `/admin`, and the Worker's gate (`web/worker/index.ts`), closed for
  anything not on its list, guards the pages and files of the app.
- **The page stands alone:** the Worker writes one HTML page with its own styles, because the app's
  files stay behind the login. The page has no JavaScript.
- **Stored:** email, version, situation, source and day, in a new Durable Object beside
  `TICKER_REQUESTS`. Not stored: network address, portfolio, browser details. One row for each email
  and version, so a person who asks twice counts once.
- **Refused:** a wrong Origin, an answer that is not on the list, a body over 2 KB, a malformed email.
- **Limits:** 20 requests a day from one network address (held for the day only) and 200 a day in
  total. A hidden field catches simple robots. Its name and label mean nothing to a browser or a password
  manager, which would otherwise fill it for a person and so lose the request. Of a form it stops, only a
  count for the day is kept. If robots still get through, Cloudflare Turnstile is the next step.
- **Reading them:** the owner opens `/admin/requests`, an admin-only list with the count for each
  version and source, the count of forms the hidden field stopped with its last day, a CSV download and a
  delete button for each row. Anyone else gets "not found".
  It has its own address because Cloudflare opens a path for every method: a list at the form's own
  address would be outside the login. Friends and strangers are told apart by the source.
- **An email to the owner for each new request:** version, situation, source and a link to the list.
  An answer to it goes to the person, so the support desk's confirmation greets them (owner, 2026-12-30);
  the text does not name them. A repeated request sends none. If the email fails, the request is still saved.
- **Giving access stays by hand:** the owner adds the address to the login list. The login allows 50 people.

## 5. Limits of this design

- The site would store email addresses for the first time. The owner deletes a row on request.
- A request is a sign of interest, not a sale. Nobody has checked with a lawyer that the paid versions
  need no registration, so the page promises no date.

## 6. Expectations

- **S1** A stranger without a login opens `/pricing` on a phone and a desktop and sends a request.
- **S2** The owner sees that request in the list, with its version and source.
- **S3** A second request from the same email for the same version leaves the count as it was.
- **F1** The store cannot be reached: the person is told that the request was not saved.
- **M1** No other path answers without a login. A test tries each known path and variants of the two
  open ones (`/pricing/`, `/PRICING`, `/pricing/../`, encoded forms).
- **M2** No page takes payment for a paid version. The words are "Available in some areas." and
  "Available upon request." (owner, 2026-12-31: we build them once enough people ask; before: no page
  suggests that a planned version can be bought or used today).
- **M3** An email address never appears in a log line, an address bar or another visitor's answer.

## 7. Decided by the owner, 2026-12-29

1. The page opens to everyone as soon as it is built. The owner sees pictures of it first.
2. The owner gets an email for each request, plus the list.

## 8. The landing page (owner, 2026-12-30)

Sign In and what follows the form: docs/specs/2026-12-30-portfoliosight-free-login-design.md.

The owner: "Make the public URL landing page at https://portfoliosight.ai/ and put a Sign In and Sign Up
button on it. Sign Up goes to the pricing page too, with the same lead form button. Whip up a landing
page based on the mission and show a static example of the interactive chart. Sign In takes the user to
the app upon login with OTP."

- **`/` without a login** is the landing page: the welcome's own words, Sign In, Sign Up, a picture of
  the chart and three short reasons. With a login it is the app, at the same address.
- **Sign In** goes to `/login`. Cloudflare asks for the email and the code there, and the Worker then
  sends the person to the app, with the view of a shared link kept.
- **Sign Up** goes to `/pricing`.
- **The picture** is a fixed screenshot of the app with its first example portfolio and real prices, without
  the Stress tests. The page calls no API.
- The owner, 2026-12-30, after the first look: the logo beside the name, "PortfolioSight is free to use",
  no caption under the picture, and one Sign Up button.
- **The login's cookie:** Cloudflare passes its signed assertion only at the addresses it guards, and keeps
  its own cookie from the Worker. So `/login` puts the assertion it verified into the site's cookie
  `ps_login` (HttpOnly, Secure), and the Worker reads it there for pages and files, with every check of
  the login spec 4.5. The API and the owner's list never accept the cookie alone.
- **Sign out** goes to `/logout`: the Worker clears that cookie and sends on to Cloudflare's logout.
- **No browser check on the public pages** (owner, 2026-12-30): link previews and search engines can read `/`,
  `/pricing` and the two pictures. The app, the API and the sending of the form keep the check
  (`scripts/cloudflare_rules.py`).
- **Signing everyone out:** raise `PS_LOGIN_NOT_BEFORE` in `web/wrangler.jsonc`, deploy, and revoke the
  application's sessions at Cloudflare. A login made before that moment is refused.
- **M4** Without a login no file or data of the app is served, only what this section names.
