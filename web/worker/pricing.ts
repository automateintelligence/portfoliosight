// The public pricing page and its "Request access" form (pricing page spec). With the landing page
// (landing.ts) they are all that the Worker answers without a login. The page is written here, with its own styles and no script,
// because the app's files stay behind the login. A form that is refused comes back filled in.
//
// This module must load in plain Node (unit tests): Workers types are used as ambient types only
// and nothing is imported from `cloudflare:*`.

import { MAX_REQUESTS_PER_VISITOR_DAY, countTrapped, parseAccessRequest, recordAccessRequest, SITUATIONS, SOURCES, VERSIONS, type AccessRequest } from "./accessRequests";
import { escapeHtml, readBodyLimited, sendMail, SITE_ORIGIN, visitorAddress, type ShareEnv } from "./share";

export interface PricingEnv extends ShareEnv {
  ACCESS_REQUESTS: DurableObjectNamespace;
}

export const PRICING_PATH = "/pricing";
export const REQUEST_PATH = "/request-access";
export const REQUESTS_LIST_PATH = "/admin/requests";
const MAX_BODY_BYTES = 2048;
/**
 * A field no person sees; a robot fills it. Its name and label must mean nothing to a browser or a password
 * manager: what one of them fills in for a person would drop that person's request.
 */
const TRAP = "leave_empty";

/** True for the two routes open to everyone: exact method and exact path, nothing else. */
export function isOpenRoute(method: string, pathname: string): boolean {
  if (pathname === PRICING_PATH) return method === "GET" || method === "HEAD";
  return pathname === REQUEST_PATH && method === "POST";
}

/**
 * Headers of every page here. The referrer policy is `same-origin`, not `no-referrer`: with that one
 * a browser sends `Origin: null` with the form, and the form is refused.
 */
export const PAGE_HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "no-store",
  "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
  "referrer-policy": "same-origin",
  "x-content-type-options": "nosniff",
};

export const PAGE_STYLE = `
*{box-sizing:border-box}
body{margin:0;background:#141417;color:#e8e8ea;font:16px/1.5 system-ui,sans-serif}
main{max-width:64rem;margin:0 auto;padding:2rem 1.25rem 3rem}
h1{margin:0;font-size:1.75rem;line-height:1.2}
h2{margin:0;font-size:1.25rem}
a{color:#8fc1ff}
.lead{margin:.5rem 0 1.5rem;color:#b9b9c2}
.note{color:#b9b9c2;font-size:.9rem}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 1.1rem;border:0;border-radius:8px;background:#a54930;color:#fff;font:inherit;font-weight:600;white-space:nowrap;text-decoration:none;cursor:pointer}
.btn:hover{background:#b9563b}
:focus-visible{outline:3px solid #8fc1ff;outline-offset:2px}`;

/** The site's icon, as in `public/favicon.svg`. */
export const LOGO = '<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#141417"/><path d="M5 25C9 12 16 7.5 27 6.5" fill="none" stroke="#EAE6E2" stroke-width="2.2" stroke-linecap="round"/><circle cx="14.5" cy="13" r="3.4" fill="#C76346" stroke="#EAE6E2" stroke-width="1.4"/></svg>';

const PRICING_STYLE = `
.top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0 1rem}
.top a{display:inline-flex;align-items:center;min-height:44px}
.top .home{gap:.5rem}
.home svg{width:1.2em;height:1.2em;flex:none}
.plans{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem}
.plan{display:flex;flex-direction:column;padding:1.25rem;border:1px solid #34343c;border-radius:12px;background:#1c1c21}
.state{margin:.25rem 0 0;color:#b9b9c2;font-size:.9rem}
.also{margin:.9rem 0 0}
.plan ul{flex:1;margin:.9rem 0 1.1rem;padding-left:1.1rem}
.plan .also+ul{margin-top:.2rem}
.plan li{margin-top:.35rem}
form,.done{max-width:36rem;margin-top:2rem;padding:1.25rem;border:1px solid #34343c;border-radius:12px;background:#1c1c21}
label,legend{font-weight:600}
legend{padding:0}
fieldset{margin:1.1rem 0 0;padding:0;border:0}
input[type=email]{display:block;width:100%;min-height:44px;margin-top:.35rem;padding:0 .75rem;border:1px solid #5a5a66;border-radius:8px;background:#141417;color:inherit;font:inherit}
.pick{display:flex;align-items:center;gap:.6rem;min-height:44px;padding:.35rem 0;line-height:1.35;font-weight:400;cursor:pointer}
.pick input{flex:none;accent-color:#c76346;width:20px;height:20px;margin:0}
.home{color:inherit;text-decoration:none}
form h2{margin-bottom:1rem}
form .btn{margin-top:1.1rem}
.refused{margin:0 0 1rem;padding:.75rem;border:1px solid #ff9a8b;border-radius:8px;color:#ffb8ad}
.trap{position:absolute;left:-9999px}
@media (max-width:719px){.plans{grid-template-columns:1fr}}`;

export const htmlPage = (title: string, style: string, body: string) => `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title}</title>
<style>${style}
</style>
</head>
<body>
<main>
${body}
</main>
</body>
</html>
`;

const PLANS: { version: keyof typeof VERSIONS; state: string; also?: string; points: string[] }[] = [
  { version: "free", state: "In testing now", points: ["Up to 30 tickers", "Three crises", "The moves from your mix to another mix"] },
  { version: "y20", state: "Planned, not built", points: ["Up to 100 tickers", "Compare your original portfolio with the mix you chose", "A quarterly email"] },
  { version: "y100", state: "Planned, not built", also: "Everything with the $20 plan, plus:", points: ["How long your balance could last in retirement, using your own retirement planning assumptions"] },
];

type Filled = { email: string; version: string; situation: string; source: string };
const EMPTY: Filled = { email: "", version: "free", situation: "", source: "" };

const radios = (name: string, legend: string, options: Record<string, string>, chosen: string) => `<fieldset>
<legend>${legend}</legend>
${Object.entries(options)
  .map(([value, label]) => `<label class="pick"><input type="radio" name="${name}" value="${value}" required${value === chosen ? " checked" : ""}>${label}</label>`)
  .join("\n")}
</fieldset>`;

/** `free`: who sends the form gets free access by a mailed code. */
const form = (filled: Filled, refused: string | null, free: boolean) => `<form id="request" method="post" action="${REQUEST_PATH}#request">
<h2>Request access</h2>
${refused === null ? "" : `<p class="refused" role="alert">${refused}</p>\n`}<label for="email">Your email</label>
<input id="email" name="email" type="email" autocomplete="email" maxlength="254" required value="${escapeHtml(filled.email)}">
${radios("version", "Which version?", VERSIONS, filled.version)}
${radios("situation", "Which is closest to you?", SITUATIONS, filled.situation)}
${radios("source", "How did you hear about PortfolioSight?", SOURCES, filled.source)}
<div class="trap" aria-hidden="true"><label for="${TRAP}">Leave this empty</label><input id="${TRAP}" name="${TRAP}" tabindex="-1" autocomplete="off"></div>
<button class="btn" type="submit">Send request</button>
<p class="note">Asking costs nothing and is not an order. We use your email only to answer this request${free ? " and to sign you in" : ""}. To have it deleted, write to <a href="mailto:support@automateintelligence.ai">support@automateintelligence.ai</a>.</p>
</form>`;

const THANKS = `<section class="done" id="request" role="status">
<h2>Request access</h2>
<p>Thank you. We read every request and will write to you.</p>
</section>`;

function page(status: number, section: string): Response {
  const plans = PLANS.map(
    ({ version, state, also, points }) => `<section class="plan">
<h2>${VERSIONS[version]}</h2>
<p class="state">${state}</p>
${also === undefined ? "" : `<p class="also">${also}</p>\n`}<ul>${points.map((point) => `<li>${point}</li>`).join("")}</ul>
<a class="btn" href="${PRICING_PATH}?version=${version}#request" aria-label="Request access: ${VERSIONS[version]}">Request access</a>
</section>`,
  ).join("\n");
  const body = `<header class="top"><h1><a class="home" href="/">${LOGO}PortfolioSight</a></h1>
<a href="/">Back to the main page</a></header>
<p class="lead">See how your investments would have behaved, in good years and bad, before you choose.</p>
<div class="plans">
${plans}
</div>
<p class="note">Prices are planned and may change. Historical math, not investment advice.</p>
${section}`;
  return new Response(htmlPage("PortfolioSight: versions and prices", PAGE_STYLE + PRICING_STYLE, body), { status, headers: PAGE_HEADERS });
}

/** `GET /pricing`: `?version=` chooses a version in the form, `?sent=1` shows the thanks in its place. */
export function pricingPage(request: Request, free = false): Response {
  const { searchParams } = new URL(request.url);
  if (searchParams.get("sent") === "1") return page(200, THANKS);
  const version = searchParams.get("version") ?? "";
  return page(200, form({ ...EMPTY, version: Object.hasOwn(VERSIONS, version) ? version : EMPTY.version }, null, free));
}

const LIMITED = `You have sent ${MAX_REQUESTS_PER_VISITOR_DAY} requests today, or we have reached today's limit. This one was not saved. Please try again tomorrow.`;
const FAILED = "Your request was not saved. Please try again later.";

/**
 * Tells the owner of a new request. An answer to it goes to the person: the support desk's own confirmation,
 * which greets the address it answers, and the owner's Reply.
 */
async function notify(env: PricingEnv, r: AccessRequest): Promise<void> {
  const list = `${SITE_ORIGIN}${REQUESTS_LIST_PATH}`;
  const lines = [`Version: ${VERSIONS[r.version]}`, `Situation: ${SITUATIONS[r.situation]}`, `Heard from: ${SOURCES[r.source]}`];
  await sendMail(
    env,
    {
      to: env.SHARE_REPLY_TO ?? "",
      subject: `PortfolioSight access request: ${VERSIONS[r.version]}`,
      replyTo: r.email,
      text: `${lines.join("\n")}\n\nThe list: ${list}\n`,
      html: `${lines.map((line) => `<p>${escapeHtml(line)}</p>`).join("")}<p><a href="${list}">The list</a></p>`,
    },
    "access requests",
  );
}

/**
 * `POST /request-access`, the form itself. A new, a repeated and a tester's address get the
 * same answer, so the form tells nobody who is on the list. The answer is a redirect, so a reload
 * does not send again. `next` answers a saved request with the code for free access, while that is on.
 */
export async function handleAccessRequest(request: Request, env: PricingEnv, ctx: Pick<ExecutionContext, "waitUntil">, next?: (email: string) => Promise<Response>): Promise<Response> {
  const free = next !== undefined;
  if (request.headers.get("origin") !== SITE_ORIGIN) return page(403, form(EMPTY, "Please send the form from this page.", free));
  const mediaType = (request.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (mediaType !== "application/x-www-form-urlencoded") return page(415, form(EMPTY, "Please send the form from this page.", free));
  const bytes = await readBodyLimited(request, MAX_BODY_BYTES);
  if (bytes === null) return page(413, form(EMPTY, "That was too long. Please fill in the form again.", free));

  const fields = new URLSearchParams(new TextDecoder().decode(bytes));
  const sent = new Response(null, { status: 303, headers: { location: `${PRICING_PATH}?sent=1#request`, "cache-control": "no-store" } });
  if (fields.get(TRAP)) {
    ctx.waitUntil(countTrapped(env.ACCESS_REQUESTS));
    return sent;
  }
  const filled: Filled = { email: fields.get("email") ?? "", version: fields.get("version") ?? "", situation: fields.get("situation") ?? "", source: fields.get("source") ?? "" };
  const wanted = parseAccessRequest(fields);
  if (wanted === null) return page(400, form(filled, "Please check your email address and answer each question.", free));

  const result = await recordAccessRequest(env.ACCESS_REQUESTS, visitorAddress(request), wanted);
  if (result === "limited") return page(429, form(filled, LIMITED, free));
  if (result === "failed") return page(503, form(filled, FAILED, free));
  if (result === "new") ctx.waitUntil(notify(env, wanted));
  return next === undefined ? sent : next(wanted.email);
}
