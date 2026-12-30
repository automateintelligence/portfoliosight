# PortfolioSight free access after the form: design spec

Status: approved by the owner on 2026-12-30, testers use the new Sign In too. Decided before: the free version gets a login of its own with a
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

Testers keep their level: an address on the full list gets 100 tickers. Both address files
and the domain list of Cloudflare's rule count here too.

One browser has one login. The new sign-in ends an old one of Cloudflare in the site's cookies, and `/login`
ends a free session. **Sign out** ends both, and says so when it could not. This is about the app: the owner's
pages ask Cloudflare's login only, so a browser that still holds that login opens them after a free sign-in too.

## 4. Approaches

- **Our own small login after KnowledgeSight's pattern (chosen).** Same rules as a login that is in use, on
  the parts this site has already: Durable Objects, MailChannels, pages without script.
- Better Auth with its email-code plugin: a library, but it needs a database and brings accounts,
  providers and pages that this site does not use. Worth it when the site gets payment and accounts.
- Cloudflare's login for the public: 50 places, shared with SecuritySight. Dropped by the owner's choice.

## 5. How it works

- **Store:** the Durable Object of the access requests, with its own tables, so one step deletes a person's
  requests, codes and sessions. Check and write run without a pause between
  them, so many tries at the same moment cannot pass a limit. (KnowledgeSight had to add such a store because
  its key-value store counts late.)
- **Code:** 6 random digits, valid 15 minutes, works once. It belongs to the browser that asked: another
  browser that asks for the same address cancels nothing.
- **Ticket:** a second random secret in an HttpOnly cookie. The code works only together with it, so a code
  read by someone else opens nothing.
- **Session:** a random 256-bit value in the HttpOnly, Secure cookie `ps_session`, 30 days. The store keeps
  only hashes of the ticket, code and session, with the address the session belongs to.
- **Recall:** every request asks the store. The owner's Delete button removes all requests of that person and
  ends their sessions and open codes, so a later request with that address needs a new code. Answers of
  the API to a free session are `private, no-store`; the app's files are the same for everyone and hold no data. What was already downloaded cannot be called back.
- **Level:** the entry decides once what the request may do (free or full, never admin) and passes it to each
  handler. No handler looks at the admin cookie of a free session.
- **Same answer for everyone:** an unknown address gets the same page, cookies and status. The mail is sent
  after the answer, so its time and its failure show nothing.
- **App and API:** `/api` stays behind Cloudflare. The free version calls the same handlers at
  `/free/api`, where the Worker accepts only `ps_session`. The owner's list of ticker requests is not there,
  and the admin cookie counts for nothing there. The page learns its address base from a second, readable
  cookie that holds no secret; the Worker alone decides what is allowed. Every API address, also those the
  API returns, goes through one function in the page. The limit on tensor requests at Cloudflare covers both.
- **Allow list of new open addresses:** `GET`/`POST /signin`, `POST /signin/code`,
  `/free/api/*` with a session. `/logout` is open already and ends both logins. Everything else as today.
- **The browser check of Cloudflare** stays in front of all of these.

Limits:

| What | Limit |
|---|---|
| Wrong tries for one code | 5, then a new code is needed |
| Codes asked by one visitor | for one address 1 a minute and 5 an hour, 20 a day in total |
| Codes for one address, all visitors | 10 an hour |
| Codes asked for, everyone together | 200 a day, listed or not, so the limit shows nothing |
| Codes asked for in a browser that signed in with that address before | 200 a day more, their own share, so strangers cannot use it up |
| Requests by form | 20 a day from one visitor (3 until 2026-12-30: too few for an office or a test), 200 a day in total |

There is no lock on an address: with one, a stranger could keep a person out. The price: who attacks one
address without pause has at most about 1 chance in 800 a day to guess a code, and wins the free app only.

No log line names an address, a code, a ticket or a session.

## 6. What a stranger can do then

Anyone with a real email address can use the free version of the app. They cannot see the request list, the
tickers others asked for, or anyone's portfolio, and cannot reach SecuritySight.

## 7. Expectations

- **S1** A stranger sends the form, types the code and is in the app. On a phone and a desktop.
- **S2** The same person comes back after a day and is still signed in; after Sign out they are not.
- **S3** A tester on the full list signs in on the new page and has 100 tickers.
- **F1** The store fails: the page says so, and nobody gets in. The mail fails: nobody gets in, and the page
  already says "No mail after a few minutes? Ask for a new code."
- **F2** A sixth try with the right code is refused.
- **M1** Without a session no app file, API answer or data is served. A test calls every address.
- **M2** The sign-in answers the same for a listed and an unknown address: text, status, cookies, and no wait for the mail.
- **M3** A free session never opens `/api`, `/admin/requests` or the admin level.
- **M4** A code works once, in the browser that asked, for its own address only.
- **M6** No stranger can stop a person from signing in with a code they already have.
- **M5** A free session of one new address sees no request, ticker request or portfolio of another.

## 8. Not in this work

Payment, accounts, saved portfolios, a sign-in link in the mail, removing Cloudflare's login.
