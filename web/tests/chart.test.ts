import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parseTensor } from "../src/api/client";
import { drawHeatmap, type HeatColors, RAMP_FLOOR, rampPosition } from "../src/chart/Heatmap";
import { CHART_FOOT, clipCurve, DESKTOP_MARGINS, clearOfLegend, makeScales, paddedExtent, PHONE_MARGINS } from "../src/chart/scales";
import { portfolioMath } from "../src/math/portfolio";
import { atNode, ceilingAt, deriveView, frontierMuAt, ladderCollapsedAt, limitsBind, positionOfCeiling } from "../src/math/view";

const TENSOR = parseTensor(JSON.parse(fs.readFileSync(path.resolve(process.cwd(), "fixtures/guide2017_5y.json"), "utf8")));
const math = portfolioMath(TENSOR);
const COLORS: HeatColors = { heat: ["#000000", "#400000", "#800000", "#c00000", "#ff0000"], direction: "turned", frontier: "#ffffff", backdrop: "#101010", gap: 0 };

function recorder() {
  const rects: { style: string; x: number; y: number; w: number; h: number }[] = [];
  const strokes: { style: string; width: number; alpha: number; points: number }[] = [];
  let points = 0;
  const ctx = {
    fillStyle: "", strokeStyle: "", lineWidth: 1, lineJoin: "", lineCap: "", globalAlpha: 1,
    save() {}, restore() { this.globalAlpha = 1; }, closePath() {}, clip() {}, clearRect() {}, setTransform() {}, setLineDash() {},
    beginPath() { points = 0; },
    moveTo() { points += 1; },
    lineTo() { points += 1; },
    fillRect(x: number, y: number, w: number, h: number) { rects.push({ style: String(this.fillStyle), x, y, w, h }); },
    stroke() { strokes.push({ style: String(this.strokeStyle), width: this.lineWidth, alpha: this.globalAlpha, points }); },
  };
  return { ctx, rects, strokes };
}

describe("chart scales (spec 8)", () => {
  it("uses the desktop and phone margins and maps risk right, return up", () => {
    expect(DESKTOP_MARGINS).toEqual({ top: 48, right: 16, bottom: 58, left: 56 });
    expect(PHONE_MARGINS).toEqual({ top: 32, right: 12, bottom: 54, left: 44 });
    const extent = { xMin: 0, xMax: 0.2, yMin: 0, yMax: 0.1 };
    const d = makeScales(1000, 500, extent, false);
    expect([d.x(0), d.x(0.2), d.y(0), d.y(0.1)]).toEqual([56, 984, 442, 48]);
    const p = makeScales(358, 358, extent, true);
    expect([p.x(0), p.x(0.2), p.y(0), p.y(0.1)]).toEqual([44, 346, 304, 32]);
  });

  it("the chart box grows by the foot it adds under the ticks, so the plot keeps its size", () => {
    // The plot of the old 40/36 px bottom margins, in a box CHART_FOOT px taller.
    expect(CHART_FOOT).toBe(18);
    expect(DESKTOP_MARGINS.bottom - CHART_FOOT).toBe(40);
    expect(PHONE_MARGINS.bottom - CHART_FOOT).toBe(36);
    const css = fs.readFileSync(path.resolve(process.cwd(), "src/styles/app.css"), "utf8");
    expect(css).toContain(`--chart-foot: ${CHART_FOOT}px;`);
    expect(css).toMatch(/\.chart \{\s*position: relative;\s*height: calc\(var\(--chart-h\) \+ var\(--chart-foot\)\);/);
  });

  it("starts the risk axis further left when a mark would be behind the legend, and only then", () => {
    const extent = { xMin: 0.02, xMax: 0.22, yMin: -0.05, yMax: 0.15 };
    const legend = { left: 18, top: 4, width: 248, height: 130 };
    const plot = { width: 1180, height: 270 };
    const px = (sigma: number, xMin: number) => ((sigma - xMin) / (extent.xMax - xMin)) * plot.width;
    const beside = [{ sigma: 0.03, mu: 0.08 }, { sigma: 0.05, mu: 0.12 }];
    const xMin = clearOfLegend(extent, beside, legend, plot);
    expect(px(0.03, xMin), "the leftmost mark is just past the legend").toBeCloseTo(18 + 248 + 14, 6);
    expect(px(0.05, xMin)).toBeGreaterThan(18 + 248 + 14);
    expect(clearOfLegend(extent, [{ sigma: 0.03, mu: 0.0 }], legend, plot), "a mark under the legend moves nothing").toBe(0.02);
    expect(clearOfLegend(extent, [{ sigma: 0.12, mu: 0.12 }], legend, plot), "nor does one that is clear already").toBe(0.02);
    const narrow = clearOfLegend(extent, beside, legend, { width: 300, height: 270 });
    expect((0.03 - narrow) / (0.22 - narrow), "a narrow chart keeps half its width").toBeCloseTo(0.5, 6);
  });

  it("pads the extent so no mark touches the frame", () => {
    const e = paddedExtent([{ sigma: 0.03, mu: 0.02 }, { sigma: 0.17, mu: 0.12 }], { dx: 0.001, dy: 0.001 });
    expect(e.xMin).toBeLessThan(0.03);
    expect(e.xMax).toBeGreaterThan(0.17);
    expect(e.yMin).toBeLessThan(0.02);
    expect(e.yMax).toBeGreaterThan(0.12);
  });
});

describe("heatmap drawing", () => {
  const scales = makeScales(1000, 500, { xMin: 0.02, xMax: 0.18, yMin: 0.01, yMax: 0.13 }, false);
  const feasible = TENSOR.grid.z.flat().filter((z) => z !== null).length;

  it("turned (ks-dark, HUD, Grid): puts the least spread-out mix at the bright end of the ramp and stops the most spread-out one short of the dark end", () => {
    expect(rampPosition(0, "turned")).toBe(1);
    expect(rampPosition(0)).toBe(1);
    expect(rampPosition(1)).toBeCloseTo(RAMP_FLOOR, 12);
    expect(rampPosition(0.5)).toBeCloseTo(0.6, 12);
    expect(rampPosition(0.25)).toBeGreaterThan(rampPosition(0.75));
    expect(rampPosition(-1)).toBe(1);
    expect(rampPosition(7)).toBeCloseTo(RAMP_FLOOR, 12);
  });

  it("rising (Light): follows the measure, the least spread-out mix at the pale --heat-0 end and the most spread-out at --heat-4", () => {
    expect(rampPosition(0, "rising")).toBe(0);
    expect(rampPosition(1, "rising")).toBe(1);
    expect(rampPosition(0.5, "rising")).toBeCloseTo(0.5, 12);
    expect(rampPosition(0.25, "rising")).toBeLessThan(rampPosition(0.75, "rising"));
    expect(rampPosition(-1, "rising")).toBe(0);
    expect(rampPosition(7, "rising")).toBe(1);
  });

  it("paints one rectangle per feasible cell, centred on its column and row, coloured by 1 - 0.8 * Z / enb_ref", () => {
    const { ctx, rects } = recorder();
    expect(drawHeatmap(ctx, TENSOR, [], scales, COLORS, 1)).toBe(feasible);
    expect(rects.length).toBe(feasible);
    const j = 20;
    // the row of the column's peak always holds a cell
    const k = TENSOR.grid.k_div[j];
    expect(k).toBeGreaterThanOrEqual(0);
    const cx = scales.x(TENSOR.frontier.x[j]);
    const cy = scales.y(TENSOR.grid.y[k]);
    const hit = rects.filter((r) => r.x <= cx && cx <= r.x + r.w && r.y <= cy && cy <= r.y + r.h);
    expect(hit.length).toBe(1);
    const q = (TENSOR.grid.z[j][k] as number) / TENSOR.enb_ref;
    const red = Number(/rgb\((\d+)/.exec(hit[0].style)?.[1]);
    expect(Math.abs(red - 255 * (1 - 0.8 * q))).toBeLessThan(12);
    // different Z, different colour
    expect(new Set(rects.map((r) => r.style)).size).toBeGreaterThan(10);
  });

  it("with a rising ramp colours the same cell at Z / enb_ref", () => {
    const { ctx, rects } = recorder();
    expect(drawHeatmap(ctx, TENSOR, [], scales, { ...COLORS, direction: "rising" }, 1)).toBe(feasible);
    const j = 20;
    const k = TENSOR.grid.k_div[j];
    const cx = scales.x(TENSOR.frontier.x[j]);
    const cy = scales.y(TENSOR.grid.y[k]);
    const hit = rects.filter((r) => r.x <= cx && cx <= r.x + r.w && r.y <= cy && cy <= r.y + r.h);
    expect(hit.length).toBe(1);
    const q = (TENSOR.grid.z[j][k] as number) / TENSOR.enb_ref;
    const red = Number(/rgb\((\d+)/.exec(hit[0].style)?.[1]);
    expect(Math.abs(red - 255 * q)).toBeLessThan(12);
  });

  it("draws ghosts thin at 40% and the frontier last at 2 px in the frontier colour", () => {
    const { ctx, strokes } = recorder();
    drawHeatmap(ctx, TENSOR, [{ id: "1y", curve: TENSOR.frontier_curve }], scales, COLORS, 2);
    expect(strokes[0]).toMatchObject({ alpha: 0.4, width: 2, style: "#ffffff" });
    const last = strokes[strokes.length - 1];
    expect(last).toMatchObject({ alpha: 1, width: 4, style: "#ffffff", points: TENSOR.frontier_curve.sigma.length });
  });
});

describe("the No limits line is cut at the chart's edges", () => {
  it("keeps the part inside the box and moves the ends onto its edges", () => {
    const curve = { sigma: [0.0, 0.1, 0.2, 0.3], mu: [0.0, 0.05, 0.1, 0.2] };
    const cut = clipCurve(curve, { xMin: 0.05, xMax: 1, yMin: -1, yMax: 0.15 });
    expect(cut.sigma[0]).toBeCloseTo(0.05, 15);
    expect(cut.mu[0]).toBeCloseTo(0.025, 15);
    expect(cut.sigma.slice(1, 3)).toEqual([0.1, 0.2]);
    // it leaves through the top at mu = 0.15, half way along the last segment
    expect(cut.sigma[3]).toBeCloseTo(0.25, 15);
    expect(cut.mu[3]).toBeCloseTo(0.15, 15);
    expect(clipCurve(curve, { xMin: 0, xMax: 1, yMin: 0, yMax: 1 })).toEqual(curve);
    expect(clipCurve(curve, { xMin: 2, xMax: 3, yMin: 0, yMax: 1 }).sigma).toHaveLength(0);
  });

  it("the fixture's uncapped frontier lies on or above the capped one inside the view", () => {
    const u = TENSOR.frontier_uncapped;
    for (let j = 0; j < TENSOR.frontier.x.length; j++) {
      const i = u.sigma.findIndex((s) => s >= TENSOR.frontier.x[j] - 1e-12);
      if (i >= 0) expect(u.mu[i]).toBeGreaterThanOrEqual(TENSOR.frontier.y[j] - 1e-9);
    }
  });

  it("the No limits line is drawn only when the limits change the frontier", () => {
    expect(limitsBind(TENSOR), "the fixture's 25% limits bind").toBe(true);
    // limits that never bind: the frontier with them lifted is the same frontier
    const same = { ...TENSOR, frontier_uncapped: { sigma: [...TENSOR.frontier.x], mu: [...TENSOR.frontier.y] } };
    expect(limitsBind(same)).toBe(false);
    // the same risks, more return at one node
    const higher = { ...same, frontier_uncapped: { sigma: same.frontier_uncapped.sigma, mu: same.frontier_uncapped.mu.map((m, j) => (j === 20 ? m + 0.002 : m)) } };
    expect(limitsBind(higher)).toBe(true);
    // more reach in risk with the limits lifted
    const wider = { ...same, frontier_uncapped: { sigma: [...same.frontier_uncapped.sigma.slice(0, -1), same.frontier_uncapped.sigma.at(-1)! + 0.01], mu: same.frontier_uncapped.mu } };
    expect(limitsBind(wider)).toBe(true);
  });
});

describe("view derivation", () => {
  const domain = math.riskSliderDomain();
  it("the ceiling and its inverse agree, and the dashed line ends on the drawn frontier", () => {
    for (const s of [domain.s_safe, 10.25, 33.5, domain.s_max]) {
      expect(positionOfCeiling(TENSOR, ceilingAt(TENSOR, s))).toBeCloseTo(s, 9);
    }
    const j = 17;
    expect(frontierMuAt(TENSOR.frontier_curve, TENSOR.frontier_curve.sigma[8 * j])).toBeCloseTo(TENSOR.frontier_curve.mu[8 * j], 12);
  });

  it("position 0 is the best-return mix, and the selected mix never passes the ceiling at any position", () => {
    for (const s of [domain.s_safe, 12.5, 30, domain.s_max]) {
      const start = deriveView(TENSOR, math, s, 0);
      expect(start.t).toBe(0);
      expect(start.moved).toBe(false);
      expect(start.selected).toEqual(start.front);
      expect(start.weights).toEqual(math.interpolate(s, 0));
      for (const t of [0, 0.5, 1]) {
        const v = deriveView(TENSOR, math, s, t);
        expect(v.selected.sigma).toBeLessThanOrEqual(v.ceiling + 1e-6);
        expect(v.moved).toBe(t > 0 && !v.disabled);
      }
      expect(deriveView(TENSOR, math, s, 0).selected.mu).toBeCloseTo(start.front.mu, 12);
      expect(deriveView(TENSOR, math, s, 1).selected.enb).toBeCloseTo(start.peak.enb, 12);
    }
  });

  it("readouts come from the frontier mix and the strip from the selected mix, both one-year", () => {
    const v = deriveView(TENSOR, math, 30, 1);
    expect(v.frontRange).toEqual(math.yearRange(30, 0));
    expect(v.frontRange.low).toBe(TENSOR.frontier.range.bad[30]);
    expect(v.range).toEqual(math.yearRange(30, 1));
    expect(v.range.low).toBe(TENSOR.ladder.range.bad[30][TENSOR.ladder.range.bad[30].length - 1]);
    expect(v.normal).toEqual(math.normalRange(v.selected.mu, v.selected.sigma));
    expect(v.range.typical).not.toBe(v.frontRange.typical);
  });

  it("a position on a column and a level needs no answer from the service", () => {
    const L = TENSOR.ladder.w[0].length;
    expect(atNode(TENSOR, 24, 6 / (L - 1))).toBe(true);
    expect(atNode(TENSOR, 24, TENSOR.ladder.t_suggested[24])).toBe(true);
    expect(atNode(TENSOR, 24.5, 6 / (L - 1))).toBe(false);
    expect(atNode(TENSOR, 24, 0.5)).toBe(false);
  });

  it("a position outside the domain is clamped, and a collapsed column disables the second slider", () => {
    expect(deriveView(TENSOR, math, -5, 0).s).toBe(domain.s_safe);
    expect(TENSOR.grid.k_div[0]).toBe(-1);
    expect(ladderCollapsedAt(TENSOR, 0)).toBe(true);
    expect(ladderCollapsedAt(TENSOR, 0.5)).toBe(TENSOR.grid.k_div[1] < 0);
    expect(ladderCollapsedAt(TENSOR, 20)).toBe(false);
  });
});
