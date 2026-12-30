// The sign-in pages with a mailed code (free login spec 2): the address, the code, the app. Written here,
// with their own styles and no script, like the pricing page. A listed and an unknown address get the
// same page, status and cookies, and the mail goes out after the answer.
//
// This module must load in plain Node (unit tests).

import { LOGIN_COOKIE } from "./access";
import { isListed, type AdminEnv } from "./admin";
import { askCode, CODE_S, KNOWN_COOKIE, pendingEmail, SESSION_COOKIE, startCookies, tryCode, type FreeLoginEnv } from "./freeLogin";
import { cookieValues } from "./preview";
import { htmlPage, PAGE_HEADERS, PAGE_STYLE, PRICING_PATH } from "./pricing";
import { escapeHtml, isBareAddress, readBodyLimited, sendMail, SITE_ORIGIN, visitorAddress, type ShareEnv } from "./share";

export type SignInEnv = FreeLoginEnv & AdminEnv & ShareEnv;
type Later = Pick<ExecutionContext, "waitUntil">;

export const SIGNIN_PATH = "/signin";
const CODE_PATH = "/signin/code";
const TICKET_COOKIE = "ps_ticket";
const TICKET = "Path=/signin; Secure; HttpOnly; SameSite=Strict";
const MAX_BODY_BYTES = 4096;
const MAX_VIEW = 2048;

/** The sign-in's addresses that are open to everyone: exact method and exact path, nothing else. */
export function isSignInRoute(method: string, pathname: string): boolean {
  if (pathname === SIGNIN_PATH) return method === "GET" || method === "HEAD" || method === "POST";
  return pathname === CODE_PATH && method === "POST";
}

/** The sign-in's address, with the view a shared link names. */
export const signInAddress = (search: string) => (search ? `${SIGNIN_PATH}?${new URLSearchParams({ view: search })}` : SIGNIN_PATH);

/** A view is only ever a query of the app's own page; anything else is none. */
function viewOf(value: string | null): string {
  return value !== null && value.startsWith("?") && value.length <= MAX_VIEW ? new URL(value, `${SITE_ORIGIN}/`).search : "";
}

const STYLE = `
main{max-width:30rem}
.home{color:inherit;text-decoration:none}
h1{margin-bottom:2rem}
form{margin:1rem 0}
label{display:block;font-weight:600}
input{display:block;width:100%;min-height:44px;margin:.35rem 0 1rem;padding:0 .75rem;border:1px solid #5a5a66;border-radius:8px;background:#141417;color:inherit;font:inherit}
.code{max-width:12rem;font-size:1.5rem;letter-spacing:.2em}
.refused{padding:.6rem .8rem;border:1px solid #e0785c;border-radius:8px}
.plain{min-height:44px;padding:0;border:0;background:none;color:#8fc1ff;font:inherit;text-decoration:underline;cursor:pointer}`;

const THANKS = "<p>Thank you. We read every request and will write to you. You have free access now.</p>";
const PAUSED = "We sent a code less than a minute ago. Use that one, or wait a minute and ask again.";
const LIMITED = "That is too many codes for now. Please try again later.";
const FAILED = "Sign-in is not available right now. Please try again in a few minutes.";
const NOT_FROM_HERE = "Please use the form on this page.";
const OVER = "That code no longer works. Please ask for a new one.";
const WRONG = "That is not the code. Please check the mail and try again.";
const NOT_A_CODE = "Please enter the 6 digits from the mail.";

type Shown = { view: string; thanks?: boolean; refused?: string };

const hidden = (name: string, value: string) => (value ? `<input type="hidden" name="${name}" value="${escapeHtml(value)}">` : "");

function page(status: number, shown: Shown, body: string): Response {
  const refused = shown.refused === undefined ? "" : `<p class="refused" role="alert">${shown.refused}</p>\n`;
  const html = `<h1><a class="home" href="/">PortfolioSight</a></h1>
<h2>Sign In</h2>
${shown.thanks ? `${THANKS}\n` : ""}${refused}${body}`;
  return new Response(htmlPage("Sign in to PortfolioSight", PAGE_STYLE + STYLE, html), { status, headers: PAGE_HEADERS });
}

const emailPage = (status: number, shown: Shown, email = "") =>
  page(
    status,
    shown,
    `<form method="post" action="${SIGNIN_PATH}">
<label for="email">Your email</label>
<input id="email" name="email" type="email" autocomplete="email" maxlength="254" required value="${escapeHtml(email)}">
${hidden("view", shown.view)}<button class="btn" type="submit">Send me a code</button>
</form>
<p class="note">No access yet? <a href="${PRICING_PATH}">Request it</a>. It is free.</p>`,
  );

const codePage = (status: number, shown: Shown, email: string) =>
  page(
    status,
    shown,
    `<p>${shown.thanks ? "We sent a 6-digit code to" : "If this address has access, a 6-digit code is on its way to"} <strong>${escapeHtml(email)}</strong>. It is valid for 15 minutes.</p>
<form method="post" action="${CODE_PATH}">
<label for="code">Your code</label>
<input class="code" id="code" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12" required autofocus>
${hidden("view", shown.view)}<button class="btn" type="submit">Open PortfolioSight</button>
</form>
<form method="post" action="${SIGNIN_PATH}">
${hidden("email", email)}${hidden("view", shown.view)}<p class="note">No mail after a few minutes? Look in your spam folder, or <button class="plain" type="submit">ask for a new code</button>.</p>
</form>
<p class="note"><a href="${escapeHtml(signInAddress(shown.view))}">Use another address</a>.${shown.thanks ? "" : ` No access yet? <a href="${PRICING_PATH}">Request it</a>.`}</p>`,
  );

function mailCode(env: SignInEnv, email: string, code: string): Promise<boolean> {
  const lines = [`Your PortfolioSight code is ${code}.`, "It is valid for 15 minutes and works once, in the browser where you asked for it.", "You did not ask for this? Ignore this mail."];
  return sendMail(
    env,
    {
      to: email,
      subject: `${code} is your PortfolioSight code`,
      headers: { "Auto-Submitted": "auto-generated", "X-Auto-Response-Suppress": "All" },
      text: `${lines.join("\n\n")}\n`,
      html: lines.map((line) => `<p>${line}</p>`).join(""),
    },
    "sign-in",
  );
}

const cookieOf = (request: Request, name: string) => cookieValues(request.headers.get("cookie"), name)[0] as string | undefined;
const ticketOf = (request: Request) => cookieOf(request, TICKET_COOKIE);

/** Makes and mails a code, and leads to the page that asks for it. `email` is one bare address in lower case. */
async function sendCode(request: Request, env: SignInEnv, ctx: Later, email: string, shown: Shown): Promise<Response> {
  const asked = await askCode(env, email, visitorAddress(request), isListed(env, email), cookieOf(request, KNOWN_COOKIE));
  if (asked.result === "paused" && (await pendingEmail(env, ticketOf(request))) === email) return codePage(429, { ...shown, refused: PAUSED }, email);
  if (asked.result !== "sent") return emailPage(asked.result === "failed" ? 503 : 429, { ...shown, refused: { paused: PAUSED, limited: LIMITED, failed: FAILED }[asked.result] }, email);
  if (asked.mail) ctx.waitUntil(mailCode(env, email, asked.code));
  const query = new URLSearchParams({ step: "code", ...(shown.thanks ? { from: "request" } : {}), ...(shown.view ? { view: shown.view } : {}) });
  return new Response(null, {
    status: 303,
    headers: { location: `${SIGNIN_PATH}?${query}`, "cache-control": "no-store", "set-cookie": `${TICKET_COOKIE}=${asked.ticket}; Max-Age=${CODE_S}; ${TICKET}` },
  });
}

/** After a saved access request: the person has free access, and gets the code for it. */
export const codeAfterRequest = (request: Request, env: SignInEnv, ctx: Later) => (email: string) => sendCode(request, env, ctx, email, { view: "", thanks: true });

/** Every request that `isSignInRoute` lets in. */
export async function handleSignIn(request: Request, env: SignInEnv, ctx: Later): Promise<Response> {
  const { pathname, searchParams } = new URL(request.url);
  if (request.method !== "POST") {
    const shown: Shown = { view: viewOf(searchParams.get("view")), thanks: searchParams.get("from") === "request" };
    if (searchParams.get("step") !== "code") return emailPage(200, { view: shown.view });
    const email = await pendingEmail(env, ticketOf(request));
    return email === null ? emailPage(200, { view: shown.view, refused: OVER }) : codePage(200, shown, email);
  }

  if (request.headers.get("origin") !== SITE_ORIGIN) return emailPage(403, { view: "", refused: NOT_FROM_HERE });
  const mediaType = (request.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (mediaType !== "application/x-www-form-urlencoded") return emailPage(415, { view: "", refused: NOT_FROM_HERE });
  const bytes = await readBodyLimited(request, MAX_BODY_BYTES);
  if (bytes === null) return emailPage(413, { view: "", refused: NOT_FROM_HERE });
  const fields = new URLSearchParams(new TextDecoder().decode(bytes));
  const view = viewOf(fields.get("view"));

  if (pathname === SIGNIN_PATH) {
    const typed = fields.get("email") ?? "";
    const email = typed.trim().toLowerCase();
    return isBareAddress(email) ? sendCode(request, env, ctx, email, { view }) : emailPage(400, { view, refused: "Please check your email address." }, typed);
  }

  const code = (fields.get("code") ?? "").replace(/\s/g, "");
  if (!/^\d{6}$/.test(code)) {
    const email = await pendingEmail(env, ticketOf(request));
    return email === null ? emailPage(400, { view, refused: OVER }) : codePage(400, { view, refused: NOT_A_CODE }, email);
  }
  const tried = await tryCode(env, ticketOf(request), code, { session: cookieOf(request, SESSION_COOKIE), known: cookieOf(request, KNOWN_COOKIE) });
  if (tried.result === "wrong") return codePage(400, { view, refused: WRONG }, tried.email);
  if (tried.result !== "in") return emailPage(tried.result === "failed" ? 503 : 400, { view, refused: tried.result === "failed" ? FAILED : OVER });
  const headers = new Headers({ location: `/${view}`, "cache-control": "no-store" });
  startCookies(headers, tried.session, tried.known);
  headers.append("set-cookie", `${TICKET_COOKIE}=; Max-Age=0; ${TICKET}`);
  // One login per browser. The old one of Cloudflare stops counting here; its name stays, so Sign out ends it at Cloudflare too.
  if (cookieOf(request, LOGIN_COOKIE) !== undefined) headers.append("set-cookie", `${LOGIN_COOKIE}=ended; Max-Age=${720 * 3600}; Path=/; Secure; HttpOnly; SameSite=Lax`);
  return new Response(null, { status: 303, headers });
}
