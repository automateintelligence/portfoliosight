# PortfolioSight free access after the form: design spec

Status: draft, waits for the owner's yes. Decided so far: the free version gets a login of its own with a
code by mail (PS-UI-Q18, a), after KnowledgeSight's pattern (owner, 2026-12-30). Plan:
`docs/plans/2026-12-30-portfoliosight-free-login-plan.md`. Builds on
`docs/specs/2026-12-29-portfoliosight-pricing-page-design.md` (landing page, form) and
`docs/specs/2026-11-15-portfoliosight-otp-login-design.md` (today's login).

## 1. Why

The owner: "If someone asks for $20 or $100 access, after 'Thank you. We read every request and will write
to you.', give them free access and take them to the app with free access." All who fill in the form get in,
also those who ask for Free. Cloudflare's login has 50 places, shared with SecuritySight, so it cannot carry
the public.

## 2. What a person sees

1. They send the form. The page says: "Thank you. We read every request and will write to you. You have free
   access now. We sent a 6-digit code to ann@example.com." with a field for the code and **Open PortfolioSight**.
2. The right code opens the app, free version (30 tickers). They stay signed in for 30 days.
3. Next time: **Sign In** on the landing page, their email, the code, the app.
4. An address without a request gets the same page and no mail: "If this address has access, a code is on its
   way. No access yet? Request it." So the page tells nobody who is on the list.
5. **Sign out** ends it at once.

The mail: subject "123456 is your PortfolioSight code", the code, "valid for 15 minutes, works once", and
"You did not ask for this? Ignore this mail."

## 3. Who signs in where

| Who | Sign-in |
|---|---|
| Everyone, today's testers too | The new Sign In page |
| The owner's pages: `/admin/requests` and the admin link | Cloudflare's login, as today, at `/login` |

Testers keep their level: an address on the full list gets 100 tickers. Their present sessions stay valid.

## 4. Approaches

- **Our own small login after KnowledgeSight's pattern (chosen).** Same rules as a login that is in use, on
  the parts this site has already: Durable Objects, MailChannels, pages without script.
- Better Auth with its email-code plugin: a library, but it needs a database and brings accounts,
  providers and pages that this site does not use. Worth it when the site gets payment and accounts.
- Cloudflare's login for the public: 50 places, shared with SecuritySight. Dropped by the owner's choice.

## 5. How it works

- **Store:** a new Durable Object `FREE_LOGIN`, one instance. Check and write run without a pause between
  them, so many tries at the same moment cannot pass a limit. (KnowledgeSight had to add such a store because
  its key-value store counts late.)
- **Code:** 6 random digits, valid 15 minutes, works once. A new code cancels the old one.
- **Ticket:** a second random secret in an HttpOnly cookie. The code works only in the browser that asked, so
  a code read by someone else opens nothing.
- **Session:** a random 256-bit value in the HttpOnly, Secure cookie `ps_session`, 30 days. The store keeps
  only hashes of the ticket, code and session, with the address the session belongs to.
- **Recall:** every request asks the store. Access ends at once when the person signs out, or when the owner
  deletes their request and they are on no list.
- **App and API:** `/api` stays behind Cloudflare. The free version calls the same handlers at
  `/free/api`, where the Worker accepts only `ps_session`. The owner's list of ticker requests is not there,
  and the admin cookie counts for nothing there. The page learns its address base from a second, readable
  cookie that holds no secret.
- **Allow list of new open addresses:** `GET`/`POST /signin`, `POST /signin/code`, `GET /signout`,
  `/free/api/*` with a session. Everything else as today.
- **The browser check of Cloudflare** stays in front of all of these.

Limits:

| What | Limit |
|---|---|
| Wrong tries for one code | 5, then a new code is needed |
| Wrong tries for one address in 24 hours | 20 |
| Codes for one address | 1 a minute, 5 an hour |
| Codes asked by one visitor | 10 a day |
| Codes sent in total | 300 a day |
| Requests by form | 3 a day from one visitor, 200 a day in total, as today |

No log line names an address, a code, a ticket or a session.

## 6. What a stranger can do then

Anyone with a real email address can use the free version of the app. They cannot see the request list, the
tickers others asked for, or anyone's portfolio, and cannot reach SecuritySight.

## 7. Expectations

- **S1** A stranger sends the form, types the code and is in the app. On a phone and a desktop.
- **S2** The same person comes back after a day and is still signed in; after Sign out they are not.
- **S3** A tester on the full list signs in on the new page and has 100 tickers.
- **F1** The mail service or the store fails: the page says so, and nobody gets in.
- **F2** A sixth try with the right code is refused.
- **M1** Without a session no app file, API answer or data is served. A test calls every address.
- **M2** The sign-in page answers the same, in text and status, for a listed and an unknown address.
- **M3** A free session never opens `/api`, `/admin/requests` or the admin level.
- **M4** A code works once, in the browser that asked, for its own address only.
- **M5** A free session of one new address sees no request, ticker request or portfolio of another.

## 8. Not in this work

Payment, accounts, saved portfolios, a sign-in link in the mail, removing Cloudflare's login.
