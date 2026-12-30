// The public landing page at `/`, for everyone who is not signed in (pricing page spec 9): what the site
// is for, a picture of the chart, and the two buttons. A signed-in person gets the app at the same
// address. The page has its own styles and no script, and shows no data of the site: the picture is
// drawn with made-up prices.
//
// This module must load in plain Node (unit tests).

import { ACCESS_HEADER, accessCookie } from "./access";
import { htmlPage, PAGE_HEADERS, PAGE_STYLE, PRICING_PATH } from "./pricing";
import { escapeHtml } from "./share";

/** Cloudflare's login stands in front of this address; whoever passes it is sent to the app. */
export const SIGN_IN_PATH = "/login";
const PICTURE = "/landing-chart.png";
const PHONE_PICTURE = "/landing-chart-phone.png";
/** The only files of the site that a visitor without a login gets. */
export const isLandingPicture = (method: string, pathname: string) => (method === "GET" || method === "HEAD") && (pathname === PICTURE || pathname === PHONE_PICTURE);

const STYLE = `
.top{display:flex;align-items:center;gap:.75rem;margin-bottom:3rem}
.name{margin-right:auto;font-size:1.25rem;font-weight:600}
.quiet{border:1px solid #5a5a66;background:none;color:#e8e8ea}
.quiet:hover{background:#1c1c21}
h1{max-width:22ch;font-size:clamp(1.9rem,5vw,2.9rem);line-height:1.12;text-wrap:balance}
.lead{max-width:44rem;margin:1rem 0 1.5rem;font-size:1.125rem}
figure{margin:2.5rem 0 0}
img{display:block;width:100%;height:auto}
figcaption{margin-top:.6rem;color:#b9b9c2;font-size:.9rem}
.why{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1.5rem 2rem;margin:2.5rem 0 3rem}
.why h2{font-size:1.1rem;line-height:1.3}
.why p{margin:.4rem 0 0;color:#b9b9c2}
@media (max-width:719px){.top{gap:.5rem;margin-bottom:2rem}.top .btn{padding:0 .75rem}.name{font-size:1.1rem}.why{grid-template-columns:1fr}}`;

/** `search` is the view a shared link names: it is kept through the login. */
export function landingPage(search: string): Response {
  const body = `<header class="top"><span class="name">PortfolioSight</span>
<a class="btn quiet" href="${escapeHtml(SIGN_IN_PATH + search)}">Sign In</a>
<a class="btn" href="${PRICING_PATH}">Sign Up</a></header>
<h1>Opening a new account, or rethinking an old one?</h1>
<p class="lead">Many people don't know what to choose, so they choose nothing. PortfolioSight helps you explore your allocation: how your money is split between investments, such as stocks and bonds.</p>
<a class="btn" href="${PRICING_PATH}">Sign Up</a>
<figure>
<picture><source media="(max-width:719px)" srcset="${PHONE_PICTURE}" width="716" height="1430"><img src="${PICTURE}" width="2184" height="1444" alt="The PortfolioSight chart: risk from left to right, expected return from bottom to top, a line for the best return at each level of risk, a slider under it, and a bad, a typical and a good year for the selected mix."></picture>
<figcaption>An example, drawn with made-up prices. In PortfolioSight you move the sliders and the figures follow.</figcaption>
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

/**
 * After Cloudflare's login: to the app, with the view the visitor came for. The app's pages need the
 * login's cookie. Cloudflare sets it for a person and not for a service token, so when it is not there
 * the verified assertion of this request goes into it, under Cloudflare's own name: its logout clears it.
 */
export function signedIn(request: Request, search: string): Response {
  const headers = new Headers({ location: `/${search}`, "cache-control": "no-store" });
  const assertion = request.headers.get(ACCESS_HEADER);
  if (assertion !== null && accessCookie(request) !== assertion) headers.set("set-cookie", `CF_Authorization=${assertion}; Path=/; Secure; HttpOnly; SameSite=Lax`);
  return new Response(null, { status: 302, headers });
}
