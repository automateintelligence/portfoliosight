# Product interfaces the gate tests assume

The tests under `tests/` are the done-gate for `docs/specs/2026-10-13-portfoliosight-demo-design.md`.
They were written before the product, so they fix some names the spec leaves open. Build to these.
Each test's docstring lists, under "Pinned interface", anything further that the test alone needs;
the docstring is authoritative for that test.

## How the tests run

- Every manifest command is
  `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q --noconftest -p no:cacheprovider <one test file>`.
  Each test file is self-contained (no `conftest.py`, no shared helper) and is frozen with the gate.
- **Virtualenv re-exec rule.** `python3` in that command is whatever is on `PATH`, not the project
  environment. A Python-side test therefore re-runs itself inside `<repo>/.venv/bin/python` (in a
  linked worktree: the main checkout's `.venv`), with the repo root first on `sys.path`. That
  environment must hold `.[api,dev]` (pytest included). With no `.venv` the test runs in the
  calling interpreter.
- Front-end unit assertions write an embedded vitest file to `web/tests/__gate__/` and run
  `web/node_modules/.bin/vitest run tests/__gate__/<name>.test.ts` in vitest's plain node
  environment (no jsdom, no Cloudflare pool). The vitest config must include `tests/**/*.test.ts`.
  `web/worker/index.ts` and `web/worker/share.ts` must import cleanly there.
- UI assertions run `npm run build` in `web/`, serve `web/dist` with `vite preview`, write an
  embedded Playwright spec and its own config to `web/e2e/__gate__/`, and run
  `web/node_modules/.bin/playwright` (projects: chromium 1366x900, and chromium with the
  "iPhone 13" profile). The spec mocks `/api/*` itself with `page.route`; no product mock server
  is used. `web/` needs `@playwright/test`, `vitest` and `vite` installed, with a chromium build.
- Live and production assertions read secrets from the environment only. Load
  `~/.secrets/portfoliosight.env` before `conductor assert run`. Names: `PS_GATE_SECRET`,
  `PS_ACCESS_CLIENT_ID`, `PS_ACCESS_CLIENT_SECRET` (the live checks' test login),
  `TIINGO_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`,
  `CLOUDFLARE_R2_ACCESS_KEY_ID`, `CLOUDFLARE_R2_SECRET_ACCESS_KEY`, `PS_SHARE_TEST_RECIPIENT`.
  A-PS-32 and A-PS-52 also need them, to scan for leaked values. The ssh host is
  `PS_KS001_SSH_HOST` (default `KS-001-jeff`).
- A check that reads a real secret loads the guard `tests/no_secret_printed.py` (`pytest_plugins`) and names
  it first in its manifest command. The guard runs the check in a child process and hides every secret in
  what the child prints. It does not filter a file that a check writes.
- A check that needs the site's data or its app signs in with `tests/signed_in.py` (key, test login and, in a
  browser, the cookie of `/login`; only to the site's own origin) and names it in its manifest command.
- A missing tool, secret, fixture or permission is a failure, never a skip. Messages that start
  with `BLOCKED:` mean an outside dependency, not a product defect; the gate still reads red.
- **ruff and pyright must exclude `assertions/`.** A-PS-01 and A-PS-65 run `ruff check .`,
  `ruff format --check .` and `pyright .` over the whole repo, which contains these frozen tests.
  Exclude `assertions/` in the `ruff` and `pyright` configuration in `pyproject.toml`.

## Python

- **Store** (`portfoliosight/data/store.py`): `LocalStore(root)` with `get(key) -> bytes` (raises
  `KeyError` when absent), `put(key, data: bytes) -> None`, `exists(key) -> bool`,
  `list(prefix="") -> list[str]` (full keys, sorted), `delete(key) -> None`. Key layout as spec
  §5.3. Tests use only these five methods and may wrap the store in a recording proxy.
- **Canonical record** at `prices/{SYMBOL}.parquet`: a parquet frame with columns `date`
  (datetime64[ns], tz-naive), `close`, `tr_index`, `div_cash`, `split_factor`. `tr_index` is 1.0
  on the first row and NaN on price-only rows after `adjusted_through`.
- **Manifest** `meta/manifest.json`: `{"symbols": {"<ID>": {"name", "kind", "tier", "income",
  "source", "first_date", "last_date", "adjusted_through", "status", "reason", "fetched_at"}}}`,
  dates as ISO strings. `meta/symbols.json` is the body of `GET /api/symbols` (spec §6).
  `meta/current.json` is `{"generation": G, "published_at": iso}`. `meta/{G}/generation.json`
  has at least `generation`, `asof`, `engine_version`.
- **Calendar** (`portfoliosight/data/calendar.py`): `generation_date(run_at: datetime) -> date`
  (`run_at` timezone-aware; the rule uses the scheduled start 02:00 America/Los_Angeles on
  `run_at`'s Los Angeles date) and `generation_id(d_g: date, engine_version: str) -> str`.
  The engine version is `portfoliosight.engine.ENGINE_VERSION` (str).
- **Providers**: `portfoliosight.data.providers.tsp.TspProvider()` (the Tiingo adapter was retired
  2026-12-09). It follows the Protocol of spec §5.1: `name`, `fetch_daily(symbol, start, end) ->
  DataFrame` (tz-naive `DatetimeIndex` named `date`, columns `close, adj_close, div_cash,
  split_factor`; an empty frame means no data), `fetch_meta(symbol)`.
- **Recorded fixtures** (spec §10): provider JSON under `tests/fixtures/provider/` (recorded raw
  provider rows; a ticker's file is the first `*.json` whose stem starts with the ticker, case-insensitive),
  a TSP CSV slice (a `*.csv` under `tests/fixtures/` whose name contains `tsp`), the fixture lake
  `tests/fixtures/lake/*.parquet`, `tests/fixtures/synthetic_23.parquet`, and the UI fixture
  `web/fixtures/guide2017_5y.json` (a spec §7 tensor).
- **Tensor build CLI**: `python scripts/build_tensor.py --returns <parquet> --lookback <id>
  --asof YYYY-MM-DD --out <json> [--caps <json file>]`, run from the repo root; exit 0 and a spec
  §7 tensor at `--out`. Returns parquet: `DatetimeIndex` named `date`, one float column per fund id
  of daily simple returns, NaN where the fund has no return. `--caps` file: a JSON list of
  `{"id", "min", "max"}` with `null` for the default rule. "The fixture tensor" in an engine
  assertion is a fresh build from `tests/fixtures/synthetic_23.parquet`, lookback `5y`, `--asof`
  the last date of that parquet's index. N is always `len(tensor["universe"]["funds"])`.
- **API app**: `portfoliosight.api.app.create_app(*, store=None, clock=None, build_fn=None,
  start_worker=True) -> FastAPI`. With all defaults it configures itself from the environment
  (`PS_STORE`, `PS_LOCAL_STORE_DIR`, `PS_GATE_SECRET`). `clock` returns epoch seconds; `build_fn`
  is the callable the queue worker uses to build one tensor; `start_worker=False` pauses the worker.
- When the gate shells out to the product's own `pytest`, it drops
  `PYTEST_DISABLE_PLUGIN_AUTOLOAD`, passes its own empty coverage config, and rejects
  `pragma: no cover` in `portfoliosight/engine/`.

## TypeScript and the page

- **Math** (`web/src/math/portfolio.ts`): `portfolioMath(tensor)` returns an object with
  `stats(w) -> {mu, sigma, enb}`, `yearRange(s, t) -> {low, typical, high}` (the one-year bad,
  typical and good year from `ladder.range`, blended between nodes as `interpolate` blends the
  mixes), `normalRange(mu, sigma) -> {low, mid, high}` (`μ ∓ 1.96σ`, the bell-curve figure shown
  in details only),
  `interpolate(s, t) -> number[]` (walks `ladder.w` with `ladder.hop`, spec 4.11),
  `frontierCurve() -> {sigma: number[], mu: number[]}`, `riskSliderDomain() -> {s_safe, s_max}`
  (`s_safe` is the tensor's `frontier.s_safe`), `tAuto(s) -> number` (from
  `ladder.t_suggested`).
- **Tensor loader**: `parseTensor(json: unknown)` exported from `web/src/api/client.ts` (zod;
  throws on a bad tensor; importing the module has no side effects and needs no DOM).
- **Worker**: `web/worker/index.ts` is the standard module shape, `export default { fetch(request,
  env, ctx) }`, and compares secrets with `crypto.subtle.timingSafeEqual`.
- **DOM**: only the `data-testid`s of spec §10, the copy of spec §3.6 and §3.7,
  `html[data-theme]`, the URL keys of spec §8.1 and standard ARIA. `chart-canvas` is the
  `<canvas>` element. Axes are d3-axis ticks (`g.tick` with a `line` and a percent `text`); the
  UI tests derive the chart scales from them.

## Names pinned by single tests (see each docstring for signatures)

- Data: `portfoliosight.data.returns.build_tr_index`, `build_returns`, `window_sample`;
  `portfoliosight.data.manifest.status_for`, `restatus` and `write_catalog`;
  `scripts/sync_lake.run_sync` (A-PS-03, 04, 07);
  `portfoliosight.data.providers.base.SymbolMeta`;
  `portfoliosight.data.providers.tsp.parse_tsp_csv`; `portfoliosight.data.cache.fetch_into_cache`
  and `evict`; `scripts/r2_backup.sh` and
  `scripts/install_backup_cron.sh` read `PS_ENV_FILE`, else `~/.secrets/portfoliosight.env`.
- Engine: `torsion.min_torsion`, `torsion.effective_number_of_bets`, `optimize.cholesky_factor`,
  `tensor.check_weights`, `tensor.InvariantError`, `tensor.select_window`,
  `tensor.renormalize_allocation`, `suggest.balanced_level`, `suggest.suggested_level`,
  `suggest.DEFAULT_POINT`, `stats.estimate_moments`,
  `stats.ew_weights`, `stats.menu_beta_blend`, `stats.risk_free_rate`, `caps.resolve_bounds`,
  `caps.greedy_fill`, `caps.CapsError`, `stress.stress_returns`; `scripts/make_fixtures.py --out`;
  `portfoliosight/engine/tensor.schema.json` (schema 3) and `tensor.schema.v2.json` (schema 2),
  loaded by `tensor.load_schema(version)` for 2 or 3 (any other version: `ValueError`; A-PS-56
  validates each tensor against the contract its own `schema` names; A-PS-27 and A-PS-30 require
  a freshly built tensor to declare schema 3 and validate against `load_schema(3)`). Engine
  modules counted by A-PS-25: at least six of
  `stats, torsion, optimize, surface, suggest, stress, caps, builder`.
- API and nightly: `portfoliosight.api.queue.build_job` (the default `build_fn`; it writes the
  tensor key itself and never over an existing key), `portfoliosight.api.hashing.universe_hash`,
  `portfoliosight.jobs.nightly.run(*, store, now, build_fn=None)` (no price provider, no network;
  it publishes only behind the lake gate of `meta/lake.json`, A-PS-30, gate change 2026-12-09).
  The gate decision is the return value of `hmac.compare_digest`, called on every `/v1/`
  request. Switch off the FastAPI docs routes (`/docs/oauth2-redirect` contains `auth`).
- Front end: `web/src/math/amounts.ts` (`amountsToWeights`, `percentTotal`, `tradeDeltas`);
  `web/src/state/url.ts` (`encode`, `decode`, the `UrlState` shape); `web/src/state/store.ts`
  (`createStore`); `web/worker/share.ts` (`handleShare`, `shareLimit`); `ShareDialog` props
  `{open, url, privatePreview, onClose}`; `stressReturn` in `web/src/math/portfolio.ts`
  (see A-PS-50); `diversificationLine` in `web/src/copy.ts` (see A-PS-47; until 2026-11-11 it was
  `diversificationWord` in `web/src/math/portfolio.ts`). `web/package.json` scripts `build`,
  `lint`, `typecheck`, `test`. `web/e2e/smoke.spec.ts` declares `test("DoD-NN ...")` with static
  titles.
- Configuration: `[tool.ruff] extend-exclude = ["assertions"]` and `[tool.pyright]
  ignore = ["assertions"]` (pyright `exclude` alone is not enough; the gate runs
  `pyright -p <root> .`). `testpaths = ["tests"]` for pytest. The gate interpreter needs PyYAML
  (A-PS-32). The page must load nothing from third-party origins: the production Playwright
  runs send `x-ps-gate` on every request the page makes.

## Encoding decisions (accepted by the coordinator)

- The gate holds 66 machine assertions, A-PS-01 to A-PS-68 without A-PS-06 and A-PS-14 (retired
  2026-12-09, with the Tiingo code they tested). The real-browser check through
  Cloudflare's human check is not in the gate; it is the owner's manual check H-PS-01 in the
  assertions file.
- A-PS-10 has no exception for deployment or smoke scripts. Every `http(s)://` literal in a
  `*.py`, `*.sh` or shebang file under `portfoliosight/data|engine|api|jobs` and `scripts/` must
  be on one of the four allowed hosts (www.tsp.gov, api.mailchannels.net, FRED, and the R2 suffix),
  comments included; a Tiingo URL is refused (since 2026-12-09). Deployment scripts take API base URLs
  from environment variables or arguments, never from literals.
- Share caps (A-PS-38, A-PS-64): a request carrying a valid `x-ps-gate` header is exempt from the
  per-IP share caps (1 per minute, 3 per day); the global daily cap still applies to it. Per-IP
  caps are asserted for requests without the header. The production send uses the header and
  goes only to `PS_SHARE_TEST_RECIPIENT`.
- A-PS-25 (gate change 2026-12-09, owner decision PS-Div-Q8): engine coverage is measured by
  running only the engine's tests, `tests/engine/` (the check's `ENGINE_TESTS`), still with an
  empty coverage configuration and the same 100% bar. Every engine line must be reached from
  there; the whole suite's pass/fail is A-PS-65's leg.
- A-PS-65: "on main" is read as "on the checked-out revision the gate runs on" (the run branch
  head during a conductor run). The test never looks at the branch name.
- A-PS-64: an absent `PS_SHARE_TEST_RECIPIENT` is a failure, not a skip.
- Repeat safety (the worker runs the whole gate many times a day):
  - A-PS-58 runs `scripts/r2_backup.sh` itself before comparing, and ignores objects written
    since that backup started, so the nightly refresh cannot turn it red.
  - A-PS-60 takes its cap override from the second of the UTC day (`0.24 - k * 1e-6`), so each
    run has a fresh key. Each green run is one real build on KS-001 and one tensor in R2.
  - A-PS-64 sends one real email per UTC day; later runs that day do everything except click
    Send. The marker is `${XDG_STATE_HOME:-~/.local/state}/portfoliosight/gate-share-sent-<date>`.
  - A-PS-68 sends 25 GETs and 25 POSTs, then waits 61 s so the limiters are clear.
- A-PS-66, 67, 68: a withdrawn `Zone WAF Edit` permission fails with a `BLOCKED:` message.
- A-PS-53: "menu of N" accepts N as the included fund count or included plus excluded.
- Owner decision 2026-10-13 (the first sanctioned change of the frozen gate in this run): EFA holds
  FIENX's place in the default menu, so the default 5y tensor (and `web/fixtures/guide2017_5y.json`)
  has 23 included funds and an empty `universe.excluded`. FIENX stays a tier 2 catalog symbol that
  is not served, reason `converted to an ETF; no data since 2024-10-30`; `POST /v1/tensors`
  accepts a menu holding it and the tensor lists it in `universe.excluded`. Excluded-fund handling
  is asserted where a fund is really set aside:
  - A-PS-43: the mock's second menu is the 23 funds plus FIENX and its tensors set FIENX aside,
    with a different reason at 5y and at 10y (reached with `chip-settings` and `lookback-10y`);
    the default view must show no `excluded-note` on any fund row.
  - A-PS-56: production; the default tensor sets nothing aside, and the 23 default funds plus
    FIENX at 5y resolve to a schema-valid tensor that sets exactly FIENX aside with its reason.
    Same key on every run: one real build per generation, then served as stored.
  - A-PS-63: production; besides the default menu, a custom menu loaded with `/?f=…&lb=10y` (two
    of BND, VTI, AGG, VNQ, a served fund too young for the 10y view, SGOV when it qualifies, and
    FIENX as the not-served case) must list the young fund and FIENX in Settings. Same key on
    every run: one real build per generation.
  - A-PS-29: the extra tickers outside the guide menu list FIENX where they listed EFA.
  The record of every changed leg is `docs/reviews/2026-10-13_gate-change_fienx-to-efa.md`.
- Owner decision 2026-10-13 (the second sanctioned change of the frozen gate in this run): the
  default preset is displayed as `Example Portfolio`. Its id `guide2017`, its holdings file, its
  URL value and its universe hash are unchanged. A-PS-31 asserts `presets[0].name ==
  "Example Portfolio"`. The record is the section "Preset display name" of the same review file.
- A-PS-13: the 403 "names the missing scope" leg cannot be forced against the live bucket.
- Owner feedback 1, 2026-10-13 (the third sanctioned change of the frozen gate in this run). The
  owner's design notes on the live site changed these pins; every changed test asserts the new
  truth as strongly as before:
  - **Four themes.** `html[data-theme]` is `ks-dark | light | hud | grid`. `hud` is the new red
    and gold look; the look that was `hud` is now `grid` with the same tokens. `theme-switch` is
    one clickable that cycles ks-dark -> light -> hud -> grid, or a group of exactly four
    `button` / `[role=radio]` segments in that order. Every per-theme assertion (A-PS-41, 42, 44,
    47, 48, 49) runs for all four; A-PS-49 holds both token columns and compares all six pairs of
    canvases. `web/worker/share.ts` accepts exactly the four themes in a mailed link (the
    page's own URL codec decides), and A-PS-38 checks all four and refuses any other.
  - **Funds & amounts.** From 1024 px `section-funds` is an `<aside>` beside the chart (it still
    carries `aria-expanded`, and `chip-funds` still opens it); below 1024 px it is the accordion
    section as before. `use-menu` exists only while the fund list on screen differs from the
    list that is plotted, and reads "Recalculate with these funds".
  - **Copy.** Stress card: "What this mix did: N% (Selected mix)". The diversification and
    "Suggested" explanations behind details were rewritten (spec 3.6). Engine 2: the open circle
    (`point-div`) is named "Optimized" (the tensor's `ladder.default_point`), the slider starts
    there and has no separate Suggested tick (retired 2026-11-11, see below); every range on the
    page is one year (Bad / Typical / Good year), with the bell-curve figure only in details.
  - **New test ids** (asserted by `web/e2e/local/app.spec.ts` and `web/tests/`, free for later
    gate assertions): `funds-toggle` (opens and closes the sidebar; `aria-expanded`),
    `funds-hint`, `amount-head`, `mix-entered-{ID}`, `mix-selected-{ID}`,
    `frontier-label-{lookback id}` (a `<g>` in the overlay holding a `<text>` and, when the label
    was moved, a `path.leader`; `data-end-x` / `data-end-y` are the line end in chart pixels),
    `ghost-tip`, `mix-card` (`data-for` = `selected | current | cell` since 2026-11-11),
    `mix-card-word`, `trades-export`, `details-words`, `details-suggested` (what "Optimized"
    means; both retired 2026-11-11, replaced by `details-tested`, which became `past-data-line` on 2026-11-14), `details-method`, `details-bell` (the one-year range two ways), `key-nolimits` (legend entry of
    the "No limits" curve, drawn when some limit binds), `caps-none` (sets every fund to no
    minimum and a 100% maximum and rebuilds; `caps-reset` reads "Reset limits"). The markers'
    wrappers carry `data-mark` = `selected | current` (`div` until 2026-11-11); `point-*` ids are unchanged and no
    new `point-` id exists.
- Retire Optimized, 2026-11-11 (owner direction; the fourth sanctioned change of the frozen gate in
  this run). Research found that at the same risk the more diversified "Optimized" point did not
  lose less than the best-return mix on any measure tested, so the page implies no point is better
  than the best-return mix. Every changed test asserts the new truth as strongly as before:
  - **Position.** The page opens at diversification position 0, the best-return mix, at every risk
    setting. An address with no `d`, and the old `d=auto`, decodes to `d = 0`; `encode` writes
    `d=0`. `UrlState.d` is `number`. `portfolioMath(tensor).tAuto` stays in the module but the page
    does not use it.
  - **Removed.** The open circle (`point-div`, the `div` mix card and its key), the name
    "Optimized", "Back to Optimized" (the button is removed, not renamed: the slider returns to 0
    by Home or End, the arrow keys and a drag; `div-reset` no longer exists), the `details-words` and
    `details-suggested` entries and the Method sentence on the balanced point. The slider's readout
    at 0 is "Best-return mix". The overlay's markers are `point-selected` and `point-current`;
    `mix-card`'s `data-for` is `selected | current | cell`.
  - **Diversification line.** `div-word` (and `mix-card-word`) hold "This mix spreads risk over the
    equivalent of N independent bets; highest found on this portfolio: M." in place of Good /
    Average / Fair / Poor; `diversificationWord` is removed from `web/src/math/portfolio.ts`; the line is
    `diversificationLine(enb, enbRef)` in `web/src/copy.ts` (A-PS-47's unit leg).
    `details-enb` now holds only the technical name of the measure. The line from our tests on past
    data is `past-data-line` (`details-tested`, in the details, until 2026-11-14; owner direction
    2026-11-14): under the diversification slider, when Details is on and only then, once, not inside
    the details panel (with Details off it is not on the page and the slider has no `aria-describedby`). The colour
    map's legend is unchanged (its ends read "Less" and "More"). "bets" is allowed in default copy only
    inside "independent bets".
- Light ramp, 2026-10-13 (owner direction). The heatmap reads its ramp per theme from the token
  `--heat-ramp` on `html`: `turned` (ks-dark, hud, grid) paints a cell at
  `1 - 0.8 * Z / enb_ref`, `rising` (light) at `Z / enb_ref`, the mapping Light had before owner
  feedback 1 (palest along the frontier, deepest blue for the most spread-out mixes). The legend
  bar is the token `--heat-legend` and runs the same way as the map in each theme. A-PS-44 asserts
  the light position and direction; the other three themes are unchanged.
- UI round 2, 2026-10-13 (owner direction, issue #69). New test ids, asserted by
  `web/e2e/local/app.spec.ts` and `web/tests/` and free for later gate assertions:
  `funds-clear` ("Clear all": empties every amount, keeps the fund list; in every unit, disabled
  while nothing is entered), `funds-scale100` ("Scale to 100%": rescales the entries in proportion
  to exactly 100 at the fields' two decimals, largest remainder, zeros stay zero), `funds-total`
  (now the running total "Total: 92%, 8% to go" beside `funds-scale100`; both exist only in the %
  unit while some entry is above zero and the entries do not add up to exactly 100.00, never in $
  or Shares), `funds-entered` (the "$N entered" / "N shares entered" / "No amounts entered: tickers
  only." line that `funds-total` used to carry), `range-bar` (the strip's bar, `role="img"` with a
  spoken label, `data-lo` / `data-hi` = its fixed scale for the menu and history window as
  fractions; since 2026-10-15 from the shown tensor's own nodes only), `range-mark-low`,
  `range-mark-typical`, `range-mark-high` (the Bad and Good end caps and the typical dot, each
  titled), `x-title` (the risk-axis title, under the tick labels and inside the chart frame).
  Chart margins are 48/16/58/56 (desktop) and 32/12/54/44 (phone); the chart box is 18 px taller
  than before, so the plot keeps its size. The details line "Yearly figures for this mix" no longer
  repeats the standard deviation as a "risk ceiling", and neither does the selected mix's card.
  The family links in `footer-cta` open in a new tab (`target="_blank"`,
  `rel="noopener noreferrer"`) and say so to a screen reader.
  Later the same day: the sections and the chips under the strip run `section-funds`,
  `section-stress`, `section-trades`, `section-settings` (Stress tests above Trades); the No
  limits curve is named "No allocation limits" at its end (`frontier-label-nolimits`) and in its
  legend key (`key-nolimits`: "No allocation limits: same funds, no limit on any one fund";
  `caps-none` still reads "No limits"); the open sidebar is 360 px wide (326 px from 1024 to
  1279 px).
- Menu size by access tier, 2026-10-15 (owner decision "I am good with 30 and 100"; engines spec
  §6.2, demo spec §3.3 and §6). The public limit stays 30 funds, so every gate assertion about a
  31st fund (A-PS-28, A-PS-62, DoD 12) holds for a request or a browser without admin mode. API:
  `PS_MENU_MAX_PUBLIC` (30) and `PS_MENU_MAX_ADMIN` (100); `x-ps-tier: admin` counts only beside
  the gate secret. Worker: `GET /api/tier` answers `{"tier": "public" | "admin", "menu_max": int}`;
  `?admin=<PS_ADMIN_SECRET>` sets the `ps_admin` cookie (HttpOnly, Secure, SameSite=Strict,
  180 days) on a 302 without the parameter, any other value the same 302 with no cookie,
  `?admin=off` clears it. New test ids, asserted by `web/e2e/local/app.spec.ts` and `web/tests/`
  and free for later gate assertions: `funds-limit` (the picker's hint, "Up to {n} funds. Only
  funds and stocks with verified current data are offered."), `link-refused` (above the chart
  when a shared link has more funds than the visitor's limit: "This menu has more funds than this
  site allows ({n})."; the default view opens and nothing is built for the refused menu),
  `admin-tag` (the "Admin" tag in Settings, only in admin mode). Adding a fund past the limit
  shows "A menu holds up to {n} funds." in the funds section's alert.
- Strip in dollars, 2026-10-15 (owner direction). With amounts in $ or Shares, `range-low`,
  `range-typical` and `range-high` each hold the dollar change (`range-low-usd`, ...) and the
  percent beneath it (`range-low-pct`, ...), so a signed percent is still found inside each; each
  figure is a `role="group"` labelled with both values. `strip-sub` is the strip's subtitle ("over
  one year", or "over one year on your $98,900"); `details-no-price` says why the strip stays in
  percent when shares are held in a fund without a last close. The bar's marks carry
  `data-over="low"|"high"` when drawn clamped at an end. Asserted by `web/tests/` and
  `web/e2e/local/app.spec.ts`.
- Pinned card and phone details, 2026-10-16 (owner direction; spec §3.1 "Pinned card", §3.4).
  New test ids, asserted by `web/e2e/local/app.spec.ts` and `web/tests/` and free for later gate
  assertions: `mix-card-pinned` (the selected mix's card pinned by a click or tap on
  `point-selected`; `data-corner` = `top-left` | `top-right` | `bottom-left` | `bottom-right`,
  `data-clear` = whether that corner keeps the point clear; while it is open `point-selected` has
  `aria-describedby="mix-card-pinned"` and `data-pinned`), `chart-legend` (the colour map's key,
  hidden while the pinned card sits on it), `y-title` (the return-axis title), `details-chart`
  (phone, details on: the axes' and the legend's technical lines, under the chart instead of on
  it), `risk-method` (phone, details on: the risk slider's technical paragraph behind a "Method"
  line, a `<details>` element), `fund-label-{ID}` (a fund's ticker on the chart, details on; a
  ticker that would overlap another is not drawn until its dot is hovered or tapped). A press on
  `point-selected` that travels 6 px or more is a drag and never pins; a press elsewhere than the
  chart, `risk-slider`, `div-slider` (and their containers) and `details-toggle` unpins. No gate
  test changes: on a phone with details on, "Standard deviation of yearly return" and "minimum
  torsion" are now read from `details-chart` (still in the page's visible text, A-PS-48).
