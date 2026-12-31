// The owner's list of access requests (pricing page spec 4): the page, a CSV and a delete button. It is
// behind the login and the admin cookie; anyone else gets "not found". Its address is not the form's,
// because Cloudflare opens the form's address to everyone for every method.
//
// This module must load in plain Node (unit tests).

import { deleteAccessRequest, listAccessRequests, SITUATIONS, SOURCES, VERSIONS, type AccessRequestRow, type Trapped } from "./accessRequests";
import { isAdmin, type AdminEnv } from "./admin";
import { htmlPage, PAGE_HEADERS, PAGE_STYLE, REQUESTS_LIST_PATH } from "./pricing";
import { escapeHtml, readBodyLimited, SITE_ORIGIN } from "./share";

const CSV_PATH = `${REQUESTS_LIST_PATH}.csv`;
const DELETE_PATH = `${REQUESTS_LIST_PATH}/delete`;

/** True for the list and everything under its address. */
export const isRequestsAdmin = (pathname: string) => pathname === CSV_PATH || pathname === REQUESTS_LIST_PATH || pathname.startsWith(`${REQUESTS_LIST_PATH}/`);

const plain = (status: number, text: string) => new Response(text, { status, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" } });

/** One CSV cell: quoted, and never a formula when a spreadsheet opens the file. */
const cell = (value: string) => `"${(/^[=+\-@\t\r]/.test(value) ? `'${value}` : value).replaceAll('"', '""')}"`;

const STYLE = `
main{max-width:80rem}
.scroll{overflow-x:auto}
table{border-collapse:collapse;margin:1rem 0 2rem}
th,td{padding:.4rem .8rem;border-bottom:1px solid #34343c;text-align:left}
td form{margin:0}`;

function listPage(rows: AccessRequestRow[], trapped: Trapped): Response {
  const versions = Object.keys(VERSIONS) as (keyof typeof VERSIONS)[];
  const sources = Object.keys(SOURCES) as (keyof typeof SOURCES)[];
  const n = (version: string, source?: string) => rows.filter((r) => r.version === version && (source === undefined || r.source === source)).length;
  const counts = versions.map((v) => `<tr><th scope="row">${VERSIONS[v]}</th><td>${n(v)}</td>${sources.map((s) => `<td>${n(v, s)}</td>`).join("")}</tr>`).join("\n");
  const list = rows
    .map(
      (r) =>
        `<tr><td>${escapeHtml(r.day)}</td><td>${escapeHtml(r.email)}</td><td>${VERSIONS[r.version]}</td><td>${SITUATIONS[r.situation]}</td><td>${escapeHtml(SOURCES[r.source] ?? r.source)}</td><td><form method="post" action="${DELETE_PATH}"><input type="hidden" name="id" value="${Number(r.id)}"><button class="btn" type="submit" aria-label="Delete ${escapeHtml(r.email)} and end their access">Delete</button></form></td></tr>`,
    )
    .join("\n");
  const body = `<h1>Access requests</h1>
<p><a href="${CSV_PATH}">Download CSV</a></p>
<p>Stopped by the hidden field: ${Number(trapped.count)}${trapped.last === null ? "" : `, the last on ${escapeHtml(trapped.last)}`}. Nothing else of them is kept. They should be robots; if the number grows while the requests stay away, test the form.</p>
<div class="scroll"><table>
<thead><tr><th>Version</th><th>All</th>${sources.map((s) => `<th>${SOURCES[s]}</th>`).join("")}</tr></thead>
<tbody>
${counts}
</tbody>
</table></div>
<div class="scroll"><table>
<thead><tr><th>Day</th><th>Email</th><th>Version</th><th>Situation</th><th>Heard from</th><th></th></tr></thead>
<tbody>
${list}
</tbody>
</table></div>`;
  return new Response(htmlPage("Access requests", PAGE_STYLE + STYLE, body), { status: 200, headers: PAGE_HEADERS });
}

function csv(rows: AccessRequestRow[]): Response {
  const lines = rows.map((r) => [r.day, VERSIONS[r.version], SITUATIONS[r.situation], SOURCES[r.source] ?? r.source, r.email].map(cell).join(","));
  return new Response(`${["day,version,situation,source,email", ...lines].join("\r\n")}\r\n`, {
    status: 200,
    headers: { "content-type": "text/csv; charset=utf-8", "content-disposition": 'attachment; filename="access-requests.csv"', "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });
}

/**
 * A link in an email comes from another site, and the browser then leaves out the admin cookie
 * (SameSite=Strict, admin.ts). This page asks for the list again from the site itself. It says
 * nothing about the list, so every signed-in visitor may get it.
 */
const again = () => new Response(`<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=${REQUESTS_LIST_PATH}"><title>PortfolioSight</title><a href="${REQUESTS_LIST_PATH}">Open the list</a>`, { status: 200, headers: PAGE_HEADERS });

/** Everything under `/admin/requests`. The caller has checked the login; the admin cookie is checked here, first. */
export async function handleRequestsAdmin(request: Request, env: AdminEnv & { ACCESS_REQUESTS: DurableObjectNamespace }): Promise<Response> {
  const { pathname } = new URL(request.url);
  if (!(await isAdmin(request, env))) {
    const linked = request.method === "GET" && pathname === REQUESTS_LIST_PATH && request.headers.get("sec-fetch-site") === "cross-site";
    return linked ? again() : plain(404, "Not found");
  }
  if (request.method === "POST" && pathname === DELETE_PATH) {
    if (request.headers.get("origin") !== SITE_ORIGIN) return plain(403, "Forbidden");
    const bytes = await readBodyLimited(request, 256);
    const id = bytes === null ? null : new URLSearchParams(new TextDecoder().decode(bytes)).get("id");
    if (id === null || !/^\d{1,12}$/.test(id)) return plain(400, "Bad request");
    if (!(await deleteAccessRequest(env.ACCESS_REQUESTS, Number(id)))) return plain(503, "The request was not deleted. Go back and load the list again.");
    return new Response(null, { status: 303, headers: { location: REQUESTS_LIST_PATH, "cache-control": "no-store" } });
  }
  if (request.method !== "GET" || (pathname !== REQUESTS_LIST_PATH && pathname !== CSV_PATH)) return plain(404, "Not found");
  const found = await listAccessRequests(env.ACCESS_REQUESTS);
  if (found === null) return plain(503, "The list is not available right now");
  return pathname === CSV_PATH ? csv(found.rows) : listPage(found.rows, found.trapped);
}
