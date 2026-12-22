# ruff: noqa: E501
"""A-PS-36 — the URL codec round-trips every state.

Vitest leg run from pytest (stdlib only). The embedded spec runs in vitest's plain node
environment (no jsdom); importing `web/src/state/url.ts` must not need a DOM.

Pinned interface (`web/src/state/url.ts`)
- `encode(state: UrlState) -> string`: the query string with its leading `?`, holding only the
  spec §8.1 keys `u, f, p, unit, c, lb, g, r, d, t, x, nl`, each at most once.
- `decode(search: string, domain?: {s_safe: number, s_max: number}) -> UrlState`: reads only those
  keys, ignores every other key, and clamps `r` into `[s_safe, s_max]` when `domain` is given.
- `UrlState` has exactly these fields:
  `preset: "guide2017" | "tsp" | null` (`u`; `null` = custom menu),
  `funds: {id: string, amount: number | null, price?: number}[]` (`f`, `ID:amount`, amount optional; `[]` with a
  preset; `price` is `p`, `ID:price`, the price per share an uploaded file gave a fund: a positive number,
  present only on a custom menu in the shares unit, and no `price` key at all on a row without one;
  owner decision 2026-12-09),
  `unit: "pct" | "usd" | "shares"` (`unit`; default `pct`),
  `caps: {id: string, min: number | null, max: number | null}[]` (`c`, `ID:min:max`, percent integers, blank = `null`),
  `lookback: "1y" | "2y" | "3y" | "5y" | "10y" | "ew"` (`lb`; default `5y`),
  `ghosts: string[]` (`g`; lookback ids), `r: number | null` (`null` = not in the URL),
  `d: number` in `[0, 1]` (default `0`, the best-return mix; a query with no `d`, and the old `d=auto`,
  decode to `0`; owner direction 2026-11-11), `theme: "ks-dark" | "light" | "hud" | null` (`t`; `null` =
  not in the URL, so stored preference applies), `details: boolean` (`x=1`),
  `noLimitsLine: boolean` (`nl`; `true` = the No allocation limits line is shown, the default,
  written as nothing; `false` = hidden, written as `nl=0`; owner decision 2026-11-17).
- The spec example `?u=guide2017&lb=5y&r=19.25&d=0&t=hud` must re-encode to itself, which fixes
  the key order `u, f, unit, c, lb, g, r, d, t, x, nl`, that `lb` and `d` are written even at their
  defaults, and that `unit=pct`, an empty `f`/`c`/`g`, `x` off and `nl` shown are omitted. `nl=0` is
  written last, after `x`; any `nl` value other than `0` decodes as shown and is not written back.
  `p` is written only for rows that have a price, and only while the unit is `shares` on a custom
  menu; it is read only in the unit `shares`, only as a positive number, and each price goes to the
  fund with its id. Where `p` stands among the keys, the order of its entries and how many decimals
  it is written with are not pinned (a codec must keep six decimals of a price, as it does for `r`
  and `d`).
- `r` and `d` survive a round trip to within 1e-9 (values carry up to six decimals); every other
  field survives exactly, a price with up to six decimals included.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "web"

SPEC_TS = r"""
import fs from "node:fs";
import path from "node:path";
import { beforeAll, describe, expect, it } from "vitest";

const ALLOWED = new Set(["u", "f", "p", "unit", "c", "lb", "g", "r", "d", "t", "x", "nl"]);
const LOOKBACKS = ["1y", "2y", "3y", "5y", "10y", "ew"];
const UNITS = ["pct", "usd", "shares"];
const THEMES = [null, "ks-dark", "light", "hud", "grid"];
const fixturePath = path.resolve(process.cwd(), "fixtures/guide2017_5y.json");
let IDS: string[] = [];
let DOMAIN = { s_safe: 0, s_max: 0 };
let U: any;

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const round = (x: number, places: number) => Math.round(x * 10 ** places) / 10 ** places;

function sample<T>(rnd: () => number, pool: T[], n: number): T[] {
  const copy = pool.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy.slice(0, n);
}

function generate(rnd: () => number) {
  const pick = <T,>(xs: T[]): T => xs[Math.floor(rnd() * xs.length)];
  const state: any = {};
  if (rnd() < 0.4) {
    state.preset = pick(["guide2017", "tsp"]);
    state.funds = [];
  } else {
    state.preset = null;
    const n = 2 + Math.floor(rnd() * (Math.min(30, IDS.length) - 1));
    const blank = rnd() < 0.3;
    state.funds = sample(rnd, IDS, n).map((id) => {
      if (blank || rnd() < 0.15) return { id, amount: null };
      return { id, amount: rnd() < 0.5 ? Math.floor(rnd() * 20000) : round(rnd() * 5000, 2) };
    });
  }
  state.unit = pick(UNITS);
  const capIds = sample(rnd, state.preset ? IDS : state.funds.map((f: any) => f.id), Math.floor(rnd() * 4));
  state.caps = capIds.map((id: string) => {
    const lo = Math.floor(rnd() * 20);
    const hi = lo + 1 + Math.floor(rnd() * (100 - lo));
    const which = rnd();
    if (which < 0.34) return { id, min: lo, max: hi };
    return which < 0.67 ? { id, min: null, max: hi } : { id, min: lo, max: null };
  });
  state.lookback = pick(LOOKBACKS);
  state.ghosts = LOOKBACKS.filter((lb) => lb !== state.lookback && rnd() < 0.3);
  const span = DOMAIN.s_max - DOMAIN.s_safe;
  const kind = rnd();
  if (kind < 0.1) state.r = null;
  else if (kind < 0.4) state.r = Math.min(DOMAIN.s_max, Math.ceil(DOMAIN.s_safe * 8 + rnd() * span * 8) / 8);
  else if (kind < 0.7) state.r = round(DOMAIN.s_safe + (Math.floor(rnd() * 201) * span) / 200, 6);
  else state.r = Math.min(DOMAIN.s_max, Math.max(DOMAIN.s_safe, round(DOMAIN.s_safe + rnd() * span, 4)));
  const dk = rnd();
  state.d = dk < 0.5 ? 0 : dk < 0.6 ? 1 : round(rnd(), 6);
  state.theme = pick(THEMES);
  state.details = rnd() < 0.5;
  state.noLimitsLine = rnd() < 0.5;
  // file prices (`p`): only a custom menu in the shares unit carries any; a price has at most six decimals,
  // and some are large (a fund priced in the hundreds of thousands of dollars a share)
  if (state.unit === "shares" && state.preset === null) {
    for (const fund of state.funds) if (rnd() < 0.6) fund.price = Math.max(1, Math.round(rnd() * (rnd() < 0.2 ? 5e11 : 5e8))) / 1e6;
  }
  return state;
}

function sameState(got: any, want: any): string | null {
  if (got === null || typeof got !== "object") return "decode did not return an object";
  const strip = (s: any) => ({ ...s, r: null, d: null });
  try {
    expect(strip(got)).toEqual(strip(want));
  } catch (err: any) {
    return String(err.message).slice(0, 600);
  }
  if (want.r === null ? got.r !== null : !(typeof got.r === "number" && Math.abs(got.r - want.r) <= 1e-9)) return `r: got ${got.r}, want ${want.r}`;
  if (!(typeof got.d === "number" && Math.abs(got.d - want.d) <= 1e-9)) return `d: got ${got.d}, want ${want.d}`;
  return null;
}

function keysOf(search: string): string[] {
  expect(typeof search).toBe("string");
  return Array.from(new URLSearchParams(search.startsWith("?") ? search.slice(1) : search).keys());
}

describe("A-PS-36", () => {
  beforeAll(async () => {
    expect(fs.existsSync(fixturePath), "web/fixtures/guide2017_5y.json is missing").toBe(true);
    const tensor = JSON.parse(fs.readFileSync(fixturePath, "utf-8"));
    IDS = tensor.universe.funds.map((f: any) => f.id);
    expect(IDS.length, "the fixture universe needs at least two funds").toBeGreaterThanOrEqual(2);
    DOMAIN = { s_safe: tensor.frontier.s_safe, s_max: tensor.frontier.x.length - 1 };
    U = await import("../../src/state/url");
    expect(typeof U.encode, "url.ts must export encode").toBe("function");
    expect(typeof U.decode, "url.ts must export decode").toBe("function");
  });

  it("600 generated states round-trip and encode emits only the 8.1 keys", () => {
    const rnd = mulberry32(8136);
    const bad: string[] = [];
    const seenKeys = new Set<string>();
    const seen = { preset: 0, custom: 0, amounts: 0, shares: 0, caps: 0, ghosts: 0, dNumber: 0, lineHidden: 0, priced: 0, partlyPriced: 0 };
    let cases = 0;
    for (let i = 0; i < 600; i++) {
      const state = generate(rnd);
      const encoded: string = U.encode(structuredClone(state));
      const keys = keysOf(encoded);
      for (const k of keys) {
        seenKeys.add(k);
        if (!ALLOWED.has(k)) bad.push(`case ${i}: encode wrote the key "${k}" (${encoded})`);
      }
      if (new Set(keys).size !== keys.length) bad.push(`case ${i}: a key is repeated (${encoded})`);
      const decoded = i % 2 === 0 ? U.decode(encoded) : U.decode(encoded, DOMAIN);
      const diff = sameState(decoded, state);
      if (diff) bad.push(`case ${i}: ${encoded} -> ${diff}`);
      if (state.preset) seen.preset += 1;
      else seen.custom += 1;
      if (state.funds.some((f: any) => f.amount !== null)) seen.amounts += 1;
      if (state.unit === "shares") seen.shares += 1;
      if (state.caps.length) seen.caps += 1;
      if (state.ghosts.length) seen.ghosts += 1;
      if (state.d > 0) seen.dNumber += 1;
      if (!state.noLimitsLine) seen.lineHidden += 1;
      const prices = state.funds.filter((f: any) => f.price !== undefined).length;
      if (prices > 0) seen.priced += 1;
      if (prices > 0 && prices < state.funds.length) seen.partlyPriced += 1;
      cases += 1;
    }
    expect(bad.slice(0, 6).join("\n")).toBe("");
    expect(cases).toBeGreaterThanOrEqual(500);
    for (const [name, count] of Object.entries(seen)) expect(count, `the generator never produced "${name}"`).toBeGreaterThan(20);
    // every 8.1 key was exercised, and nothing else was ever written
    expect(Array.from(seenKeys).sort()).toEqual(Array.from(ALLOWED).sort());
    expect(Array.from(seenKeys).filter((k) => !ALLOWED.has(k))).toEqual([]);
  });

  it("the spec example decodes to the obvious state and re-encodes to itself", () => {
    const example = "?u=guide2017&lb=5y&r=19.25&d=0&t=hud";
    const state = U.decode(example);
    expect(state).toEqual({
      preset: "guide2017",
      funds: [],
      unit: "pct",
      caps: [],
      lookback: "5y",
      ghosts: [],
      r: 19.25,
      d: 0,
      theme: "hud",
      details: false,
      noLimitsLine: true,
    });
    expect(U.encode(state)).toBe(example);
    // the spec's custom-menu example
    const custom = U.decode("?f=VTI:60,BND:40,VNQ&unit=shares&c=VTI::10,BND:5:&lb=ew&g=1y,10y&d=0.5&x=1");
    expect(custom.preset).toBeNull();
    expect(custom.funds).toEqual([{ id: "VTI", amount: 60 }, { id: "BND", amount: 40 }, { id: "VNQ", amount: null }]);
    expect(custom.unit).toBe("shares");
    expect(custom.caps).toEqual([{ id: "VTI", min: null, max: 10 }, { id: "BND", min: 5, max: null }]);
    expect(custom.lookback).toBe("ew");
    expect(custom.ghosts).toEqual(["1y", "10y"]);
    expect(custom.r).toBeNull();
    expect(custom.d).toBe(0.5);
    expect(custom.theme).toBeNull();
    expect(custom.details).toBe(true);
    expect(custom.noLimitsLine).toBe(true);
  });

  it("nl: absent means the line is shown and writes nothing, nl=0 hides it and is written last, any other value reads as absent", () => {
    expect(U.decode("").noLimitsLine).toBe(true);
    expect(U.decode("?u=guide2017&lb=5y&r=19.25&d=0&t=hud").noLimitsLine).toBe(true);
    expect(keysOf(U.encode(U.decode("?u=guide2017")))).not.toContain("nl");
    const hidden = U.decode("?u=guide2017&lb=5y&r=19.25&d=0&t=hud&x=1&nl=0");
    expect(hidden.noLimitsLine).toBe(false);
    expect(hidden.details).toBe(true);
    expect(U.encode(hidden)).toBe("?u=guide2017&lb=5y&r=19.25&d=0&t=hud&x=1&nl=0");
    // where nl sits in the query does not matter; the written order puts it last
    expect(U.encode(U.decode("?nl=0&x=1&t=hud&d=0&r=19.25&lb=5y&u=guide2017"))).toBe("?u=guide2017&lb=5y&r=19.25&d=0&t=hud&x=1&nl=0");
    // hidden with nothing else set: lb and d are still written, nl follows them
    expect(U.encode(U.decode("?nl=0"))).toBe("?lb=5y&d=0&nl=0");
    for (const value of ["1", "", "off", "false", "00", "0.0", "no"]) {
      const state = U.decode(`?u=guide2017&nl=${value}`);
      expect(state.noLimitsLine, `nl=${value}`).toBe(true);
      expect(U.encode(state), `nl=${value}`).toBe("?u=guide2017&lb=5y&d=0");
    }
  });

  it("p: file prices are written as ID:price, only for rows that have one and only in the shares unit, and are read back only as positive numbers", () => {
    // the place of p among the keys and the order of its entries are not pinned: it is read as ID -> price
    const pricesOf = (search: string): Record<string, number> =>
      Object.fromEntries((new URLSearchParams(search).get("p") ?? "").split(",").filter((entry) => entry !== "").map((entry) => {
        const [id, price] = entry.split(":");
        return [id, Number(price)];
      }));
    const roundTrips = (search: string) => {
      const state = U.decode(search);
      expect(U.decode(U.encode(state)), search).toStrictEqual(state);
      return state;
    };
    const search = "?f=VTI:10,BND:100,VNQ:7&p=VTI:200.5,VNQ:80&unit=shares&lb=5y&d=0";
    const state = roundTrips(search);
    expect(state.funds).toStrictEqual([{ id: "VTI", amount: 10, price: 200.5 }, { id: "BND", amount: 100 }, { id: "VNQ", amount: 7, price: 80 }]);
    expect(Object.keys(state.funds[1])).toEqual(["id", "amount"]);
    expect(keysOf(U.encode(state)).sort()).toEqual(["d", "f", "lb", "p", "unit"]);
    expect(pricesOf(U.encode(state))).toEqual({ VTI: 200.5, VNQ: 80 });
    // a row with a blank amount keeps its price
    const blank = roundTrips("?f=VTI,BND:5&p=VTI:200&unit=shares");
    expect(blank.funds).toStrictEqual([{ id: "VTI", amount: null, price: 200 }, { id: "BND", amount: 5 }]);
    expect(pricesOf(U.encode(blank))).toEqual({ VTI: 200 });
    // where p and unit sit in the query does not matter when reading
    expect(U.decode("?unit=shares&p=VTI:200,BND:10&f=VTI:10,BND:5").funds).toStrictEqual([{ id: "VTI", amount: 10, price: 200 }, { id: "BND", amount: 5, price: 10 }]);
    // a price belongs to its fund by id, not by position: p may list the funds in another order than f, or only some of them
    const swapped = roundTrips("?f=VTI:10,BND:5,VNQ:1&unit=shares&p=VNQ:80,VTI:200");
    expect(swapped.funds).toStrictEqual([{ id: "VTI", amount: 10, price: 200 }, { id: "BND", amount: 5 }, { id: "VNQ", amount: 1, price: 80 }]);
    expect(pricesOf(U.encode(swapped))).toEqual({ VTI: 200, VNQ: 80 });
    // a price for a fund the address does not list is ignored: no listed row picks it up
    const unlisted = U.decode("?f=VTI:10,BND:5&unit=shares&p=VNQ:80");
    expect(unlisted.funds).toStrictEqual([{ id: "VTI", amount: 10 }, { id: "BND", amount: 5 }]);
    expect(keysOf(U.encode(unlisted))).not.toContain("p");
    // a large price is kept whole
    expect(pricesOf(U.encode(roundTrips("?f=VTI:2&p=VTI:612345.678901&unit=shares")))).toEqual({ VTI: 612345.678901 });
    // an address without prices has no p
    expect(keysOf(U.encode(roundTrips("?f=VTI:10,BND:100&unit=shares")))).not.toContain("p");
    // written only in the shares unit, and never with a preset (a preset menu has no funds of its own)
    const shares = (funds: any[]) => ({ ...U.decode(""), unit: "shares", funds });
    const funds = [{ id: "VTI", amount: 10, price: 200 }, { id: "BND", amount: 5, price: 10 }];
    expect(keysOf(U.encode(shares(funds)))).toContain("p");
    expect(keysOf(U.encode({ ...shares(funds), unit: "pct" }))).not.toContain("p");
    expect(keysOf(U.encode({ ...shares(funds), unit: "usd" }))).not.toContain("p");
    const preset = U.decode("?u=tsp&unit=shares&p=VTI:200");
    expect(preset.funds).toEqual([]);
    expect(keysOf(U.encode(preset))).not.toContain("p");
    // read only in the shares unit, wherever unit sits in the query
    for (const unit of ["", "&unit=pct", "&unit=usd", "&unit=bogus"]) {
      expect(U.decode(`?f=VTI:10,BND:5&p=VTI:200,BND:10${unit}`).funds, `unit "${unit}"`).toStrictEqual([{ id: "VTI", amount: 10 }, { id: "BND", amount: 5 }]);
    }
    expect(U.decode("?p=VTI:200&unit=shares&f=VTI:10").funds).toStrictEqual([{ id: "VTI", amount: 10, price: 200 }]);
    // a price that is not a positive number is not a price: the row stays as it was and nothing is written back
    for (const bad of ["VTI:0", "VTI:-3", "VTI:abc", "VTI:", "VTI"]) {
      const read = U.decode(`?f=VTI:10&unit=shares&p=${bad}`);
      expect(read.funds, bad).toStrictEqual([{ id: "VTI", amount: 10 }]);
      expect(keysOf(U.encode(read)), bad).not.toContain("p");
    }
    expect(U.decode("?f=VTI:10,BND:5&unit=shares&p=VTI:abc,BND:10").funds).toStrictEqual([{ id: "VTI", amount: 10 }, { id: "BND", amount: 5, price: 10 }]);
  });

  it("a query with no d, and the old d=auto, open at position 0 and are written back as d=0", () => {
    for (const search of ["?u=guide2017&lb=5y&r=19.25&t=hud", "?u=guide2017&lb=5y&r=19.25&d=auto&t=hud", "", "?lb=3y"]) {
      const state = U.decode(search);
      expect(state.d, search).toBe(0);
      expect(U.encode(state), search).toContain("d=0");
      expect(U.encode(state), search).not.toContain("auto");
    }
    expect(U.encode(U.decode("?u=guide2017&lb=5y&r=19.25&d=auto&t=hud"))).toBe("?u=guide2017&lb=5y&r=19.25&d=0&t=hud");
    // an explicit d is kept, clamped into [0, 1]
    expect(U.decode("?d=0.25").d).toBe(0.25);
    expect(U.decode("?d=1").d).toBe(1);
    expect(U.decode("?d=9").d).toBe(1);
  });

  it("unknown keys zz and k are ignored and never re-encoded", () => {
    const clean = "?u=tsp&lb=3y&r=12.5&d=0.25&t=light&x=1";
    const variants = [
      "?u=tsp&zz=1&k=ZZ-SENTINEL-ZZ&lb=3y&r=12.5&d=0.25&t=light&x=1",
      "?k=ZZ-SENTINEL-ZZ&zz=1&u=tsp&lb=3y&r=12.5&d=0.25&t=light&x=1",
      "?u=tsp&lb=3y&r=12.5&d=0.25&t=light&x=1&zz=1&k=ZZ-SENTINEL-ZZ&utm_source=mail",
    ];
    const want = U.decode(clean);
    expect(want.preset).toBe("tsp");
    for (const dirty of variants) {
      const state = U.decode(dirty);
      expect(state).toEqual(want);
      expect(Object.keys(state)).not.toContain("k");
      expect(Object.keys(state)).not.toContain("zz");
      expect(JSON.stringify(state)).not.toContain("ZZ-SENTINEL-ZZ");
      const again: string = U.encode(state);
      const keys = keysOf(again);
      expect(keys).not.toContain("zz");
      expect(keys).not.toContain("k");
      expect(keys).not.toContain("utm_source");
      expect(keys.filter((key) => !ALLOWED.has(key))).toEqual([]);
      expect(again).not.toContain("ZZ-SENTINEL-ZZ");
      expect(again).toBe(U.encode(want));
      expect(again).toBe(clean);
    }
  });

  it("r is clamped into the domain on load", () => {
    const domain = { s_safe: DOMAIN.s_safe, s_max: DOMAIN.s_max };
    const tight = { s_safe: 7.375, s_max: 47 };
    const cases: Array<[number, any, number]> = [
      [domain.s_safe - 3, domain, domain.s_safe],
      [domain.s_max + 5, domain, domain.s_max],
      [2, tight, 7.375],
      [-1, tight, 7.375],
      [99, tight, 47],
      [47.001, tight, 47],
      [19.25, tight, 19.25],
      [7.375, tight, 7.375],
    ];
    for (const [r, dom, want] of cases) {
      const state = U.decode(`?u=guide2017&lb=5y&r=${r}&d=auto`, dom);
      expect(state.r, `r=${r} in [${dom.s_safe}, ${dom.s_max}]`).toBe(want);
      expect(state.r).not.toBeLessThan(dom.s_safe);
      expect(state.r).not.toBeGreaterThan(dom.s_max);
    }
  });
});
"""
EXPECTED_TITLES = {
    "600 generated states round-trip and encode emits only the 8.1 keys",
    "the spec example decodes to the obvious state and re-encodes to itself",
    "nl: absent means the line is shown and writes nothing, nl=0 hides it and is written last, any other value reads as absent",
    "p: file prices are written as ID:price, only for rows that have one and only in the shares unit, and are read back only as positive numbers",
    "a query with no d, and the old d=auto, open at position 0 and are written back as d=0",
    "unknown keys zz and k are ignored and never re-encoded",
    "r is clamped into the domain on load",
}


def _run_vitest(name: str, source: str, timeout: int = 300) -> dict[str, str]:
    """Run one embedded vitest file inside web/ and return {test title: status}."""
    assert (WEB / "package.json").is_file(), (
        "web/package.json is missing: the front end is not built yet"
    )
    vitest = WEB / "node_modules" / ".bin" / "vitest"
    assert vitest.exists(), "web/node_modules/.bin/vitest is missing: run `npm ci` in web/"
    gate_dir = WEB / "tests" / "__gate__"
    spec = gate_dir / f"{name}.test.ts"
    report = None
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "report.json"
        try:
            gate_dir.mkdir(parents=True, exist_ok=True)
            spec.write_text(source, encoding="utf-8")
            proc = subprocess.run(
                [
                    str(vitest),
                    "run",
                    f"tests/__gate__/{name}.test.ts",
                    "--reporter=json",
                    f"--outputFile={out}",
                ],
                cwd=WEB,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if out.exists():
                report = json.loads(out.read_text(encoding="utf-8"))
        finally:
            spec.unlink(missing_ok=True)
            if gate_dir.is_dir() and not any(gate_dir.iterdir()):
                gate_dir.rmdir()
    tail = proc.stdout[-6000:] + proc.stderr[-3000:]
    assert report is not None, f"vitest wrote no JSON report:\n{tail}"
    statuses: dict[str, str] = {}
    for file_result in report.get("testResults", []):
        for case in file_result.get("assertionResults", []):
            statuses[case["title"]] = case["status"]
            if case["status"] != "passed":
                print(case["title"], "\n".join(case.get("failureMessages") or [])[:3000])
        if file_result.get("status") != "passed":
            print(file_result.get("message", ""))
    print(tail)
    return statuses


def test_a_ps_36_vitest():
    statuses = _run_vitest("a_ps_36", SPEC_TS)
    assert set(statuses) == EXPECTED_TITLES, (
        f"vitest ran a different set of tests: {sorted(statuses)}"
    )
    not_passed = {title: status for title, status in statuses.items() if status != "passed"}
    assert not not_passed, f"vitest legs not passed (failed, skipped or todo): {not_passed}"
