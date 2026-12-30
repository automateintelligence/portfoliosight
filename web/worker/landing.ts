// The public landing page at `/`, for everyone who is not signed in (pricing page spec 9): what the site
// is for, a picture of the chart, and the two buttons. A signed-in person gets the app at the same
// address. The page has its own styles and no script, and calls no API: the picture is a fixed
// example, a screenshot of the app with its first example portfolio and real prices.
//
// This module must load in plain Node (unit tests).

import { ACCESS_HEADER, LOGIN_COOKIE } from "./access";
import { ADMIN_COOKIE } from "./admin";
import { clearCookies, FREE_COOKIE, SESSION_COOKIE } from "./freeLogin";
import { cookieValues } from "./preview";
import { htmlPage, PAGE_HEADERS, PAGE_STYLE, PRICING_PATH } from "./pricing";
import { escapeHtml } from "./share";
import { signInAddress } from "./signIn";

/** Cloudflare's login stands in front of this address; whoever passes it is sent to the app. */
export const SIGN_IN_PATH = "/login";
export const SIGN_OUT_PATH = "/logout";
const PICTURE = "/landing-chart.png";
const PHONE_PICTURE = "/landing-chart-phone.png";
/** The only files of the site that a visitor without a login gets. */
export const isLandingPicture = (method: string, pathname: string) => (method === "GET" || method === "HEAD") && (pathname === PICTURE || pathname === PHONE_PICTURE);

/** The site's icon, as in `public/favicon.svg`. */
const LOGO = '<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#141417"/><path d="M5 25C9 12 16 7.5 27 6.5" fill="none" stroke="#EAE6E2" stroke-width="2.2" stroke-linecap="round"/><circle cx="14.5" cy="13" r="3.4" fill="#C76346" stroke="#EAE6E2" stroke-width="1.4"/></svg>';

const STYLE = `
.top{display:flex;align-items:center;gap:.75rem;margin-bottom:3rem}
.name{display:flex;align-items:center;gap:.5rem;margin-right:auto;font-size:1.25rem;font-weight:600}
.name svg{width:1.5em;height:1.5em;flex:none}
.quiet{border:1px solid #5a5a66;background:none;color:#e8e8ea}
.quiet:hover{background:#1c1c21}
h1{max-width:22ch;font-size:clamp(1.9rem,5vw,2.9rem);line-height:1.12;text-wrap:balance}
.lead{max-width:44rem;margin:1rem 0 1.5rem;font-size:1.125rem}
figure{margin:2.5rem 0 0}
img{display:block;width:100%;height:auto}
.free{margin:0;font-size:1.25rem;font-weight:600}
.why{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1.5rem 2rem;margin:2.5rem 0 3rem}
.why h2{font-size:1.1rem;line-height:1.3}
.why p{margin:.4rem 0 0;color:#b9b9c2}
@media (max-width:719px){.top{gap:.4rem;margin-bottom:2rem}.top .btn{padding:0 .6rem;font-size:.9rem}.name{gap:.35rem;font-size:1rem}.why{grid-template-columns:1fr}}`;

/** `search` is the view a shared link names: it is kept through the login. `free`: Sign In is the one with a mailed code. */
export function landingPage(search: string, free = false): Response {
  const body = `<header class="top"><span class="name">${LOGO}PortfolioSight</span>
<a class="btn quiet" href="${escapeHtml(free ? signInAddress(search) : SIGN_IN_PATH + search)}">Sign In</a>
<a class="btn" href="${PRICING_PATH}">Sign Up</a></header>
<h1>Opening a new account, or rethinking an old one?</h1>
<p class="lead">Many people don't know what to choose, so they choose nothing. PortfolioSight helps you explore your allocation: how your money is split between investments, such as stocks and bonds.</p>
<p class="free">PortfolioSight is free to use.</p>
<figure>
<picture><source media="(max-width:719px)" srcset="${PHONE_PICTURE}" width="716" height="1430"><img src="${PICTURE}" width="2184" height="1444" alt="The PortfolioSight chart: risk from left to right, expected return from bottom to top, a line for the best return at each level of risk, a slider under it, and a bad, a typical and a good year for the selected mix."></picture>
</figure>
<div class="why">
<section><h2>Find a risk level you are comfortable with</h2><p>See what a mix might gain in a good year and what it might lose in a bad one.</p></section>
<section><h2>See how it did in a crisis</h2><p>2008, early 2020 and 2022, for the mix you select and the mix you start with.</p></section>
<section><h2>Compare other mixes</h2><p>Use the same investments in other amounts, and see what changes.</p></section>
</div>
<p class="note">PortfolioSight is an educational tool. All figures are mathematical results computed from historical prices and are hypothetical; past performance does not predict future results. Nothing here is investment, tax or legal advice, and no output is a recommendation to buy or sell anything.</p>`;
  const headers = { ...PAGE_HEADERS, "content-security-policy": PAGE_HEADERS["content-security-policy"].replace("default-src 'none';", "default-src 'none'; img-src 'self';") };
  return new Response(htmlPage("PortfolioSight", PAGE_STYLE + STYLE, body), { status: 200, headers });
}

const COOKIE = "Path=/; Secure; HttpOnly; SameSite=Lax";
const hasCookie = (request: Request, name: string) => cookieValues(request.headers.get("cookie"), name).length > 0;
const hasFreeLogin = (request: Request) => hasCookie(request, SESSION_COOKIE) || hasCookie(request, FREE_COOKIE);

/**
 * After Cloudflare's login: to the app, with the view the visitor came for. The verified assertion goes
 * into the site's own cookie, for the app's pages; it stops counting when the login's 720 hours end. A
 * login with a mailed code ends here: one browser has one login.
 */
export function signedIn(request: Request, search: string): Response {
  const headers = new Headers({ location: `/${search}`, "cache-control": "no-store" });
  const assertion = request.headers.get(ACCESS_HEADER);
  if (assertion !== null) headers.set("set-cookie", `${LOGIN_COOKIE}=${assertion}; Max-Age=${720 * 3600}; ${COOKIE}`);
  if (hasFreeLogin(request)) clearCookies(headers);
  return new Response(null, { status: 302, headers });
}

/**
 * Sign out: the site's cookies go, and Cloudflare ends its session. Who only has a login with a mailed code goes to the landing page;
 * the owner's browser may have opened the admin pages at Cloudflare without `/login`, so it goes there too.
 */
export function signedOut(request: Request): Response {
  const free = hasFreeLogin(request);
  const headers = new Headers({ location: free && !hasCookie(request, LOGIN_COOKIE) && !hasCookie(request, ADMIN_COOKIE) ? "/" : "/cdn-cgi/access/logout", "cache-control": "no-store" });
  headers.append("set-cookie", `${LOGIN_COOKIE}=; Max-Age=0; ${COOKIE}`);
  if (free) clearCookies(headers);
  return new Response(null, { status: 302, headers });
}
