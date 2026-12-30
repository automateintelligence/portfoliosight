import { axisBottom, axisLeft } from "d3-axis";
import { select } from "d3-selection";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FocusEvent, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { plain } from "../copy";
import { useHold } from "../state/interaction";
import { avoidPinned, type Box, type PinEvent } from "./pin";
import type { ChartScales } from "./scales";

export type Mark = { sigma: number; mu: number };

export type MarkId = "selected" | "current";

/** One frontier line to name at its right end: the primary line or a ghost. */
export type LineEnd = { id: string; label: string; primary: boolean; sigma: number; mu: number };

type Props = {
  scales: ChartScales;
  phone: boolean;
  /** The selected risk ceiling X(s) and the frontier's return there (top of the dashed line). */
  ceiling: Mark;
  selected: Mark;
  current: Mark | null;
  /** Fund dots with ticker labels: details only. */
  funds: (Mark & { id: string })[] | null;
  selectedLabel: string;
  /** What a screen reader hears on the starting mix's marker. */
  currentLabel: string;
  /** The risk position and its domain, for the point's slider semantics. */
  position: { s: number; min: number; max: number };
  /** A tensor is loading: the point does not move. */
  busy: boolean;
  /** The information card of each marker. */
  cards: Record<MarkId, ReactNode>;
  /** The frontier lines to label, the primary one included. */
  lines: LineEnd[];
  /** Where the legend is, once it is measured. */
  legend: Box | null;
  /** Width of one character of a line's name in this theme (`labelCharWidth`). */
  lineCharW: number;
  /** The ghost line under the pointer, redrawn at full strength. */
  hot: { id: string; path: string } | null;
  /** Horizontal drag: the pixel x the ceiling should move to. */
  onRiskPixel: (px: number) => void;
  /** Vertical drag: pixels moved down since the drag began (`start` is true on its first call). */
  onDivDrag: (dy: number, start: boolean) => void;
  /** Keyboard on the point: arrows step the two sliders. */
  onNudge: (ds: number, dt: number) => void;
  /** The selected mix's card is pinned open (Chart draws it): the hover card for the point gives way. */
  pinned: boolean;
  /** Where the pinned card is, so a marker's hover card never sits on it. */
  pinnedBox: Box | null;
  /** The id of the pinned card, which then describes the point. */
  pinnedId: string;
  /** Presses, moves and keys on the selected point, for the pin state machine (pin.ts). */
  onPin: (e: PinEvent) => void;
};

const fmtTick = (v: number) => `${Number((v * 100).toFixed(1))}%`;
const HIT = 22; // 44 px touch target around a point drawn much smaller (spec 3.4)
const AXIS_LOCK = 6; // px of travel before a drag commits to one direction
const LABEL_STEP = 14; // px between two line labels that would otherwise touch
const CARD_ID = "mix-card-tip"; // the open card describes the marker it belongs to
const CARD_W = { desktop: 260, phone: 224 };

/** A fund's ticker beside its dot: to the right, to the left, or hidden (null) when both would touch another. */
export type FundLabel = { id: string; px: number; py: number; side: "right" | "left" | null };

const FUND_CHAR_W = 6; // 9.5 px monospace, as measured
const FUND_LABEL_H = 13;
const FUND_GAP = 5; // px between a dot and its ticker

/**
 * Fund tickers that would overlap are not drawn on top of each other: each label goes to the right
 * of its dot, else to its left, else it is hidden (its dot stays, and hovering or tapping the dot
 * names it). `taken` holds the boxes of the lines' names and the legend, which a ticker never covers.
 * Funds are placed in menu order, so the result is the same on every render.
 */
export function placeFundLabels(funds: { id: string; px: number; py: number }[], width: number, taken: { x0: number; x1: number; y0: number; y1: number }[] = []): FundLabel[] {
  const boxes = [...taken];
  const hit = (b: { x0: number; x1: number; y0: number; y1: number }) => boxes.some((o) => b.x0 < o.x1 + 2 && o.x0 < b.x1 + 2 && b.y0 < o.y1 + 1 && o.y0 < b.y1 + 1);
  return funds.map((f) => {
    const w = f.id.length * FUND_CHAR_W;
    const y0 = f.py - FUND_LABEL_H / 2;
    const y1 = f.py + FUND_LABEL_H / 2;
    const right = { x0: f.px + FUND_GAP, x1: f.px + FUND_GAP + w, y0, y1 };
    const left = { x0: f.px - FUND_GAP - w, x1: f.px - FUND_GAP, y0, y1 };
    const side = right.x1 <= width - 2 && !hit(right) ? "right" : left.x0 >= 2 && !hit(left) ? "left" : null;
    if (side) boxes.push(side === "right" ? right : left);
    return { ...f, side };
  });
}

/**
 * The width one character of a frontier name is taken to have, in px. The HUD theme sets the
 * names in capitals with wide tracking, so its characters are wider than the other themes'.
 */
export const labelCharWidth = (theme: string | null | undefined, phone: boolean): number => (theme === "hud" ? (phone ? 6.0 : 7.0) : phone ? 5.7 : 6.3);

export type PlacedLabel = LineEnd & { ex: number; ey: number; x: number; y: number; anchor: "start" | "end"; leader: string | null; w: number };

/** The box a line's name takes on the chart; `y` is its baseline. */
export const labelBox = (l: PlacedLabel) => ({ x0: l.anchor === "start" ? l.x : l.x - l.w, x1: l.anchor === "start" ? l.x + l.w : l.x, y0: l.y - 10, y1: l.y + 3 });

/**
 * Where each frontier label goes: to the right of its line's end where there is room, otherwise
 * above the end. Labels that would touch are stepped apart and joined to their line by a short
 * elbow, the primary line keeping its place.
 */
export function placeLabels(lines: LineEnd[], scales: ChartScales, phone: boolean, charW = labelCharWidth(null, phone)): PlacedLabel[] {
  const placed: PlacedLabel[] = [];
  const ordered = [...lines].sort((a, b) => Number(b.primary) - Number(a.primary) || scales.y(a.mu) - scales.y(b.mu));
  for (const line of ordered) {
    const ex = scales.x(line.sigma);
    const ey = scales.y(line.mu);
    const w = line.label.length * charW;
    const right = !phone && ex + 10 + w <= scales.width - 4;
    const anchor = right ? ("start" as const) : ("end" as const);
    const x = right ? ex + 10 : Math.max(scales.plot.left + w + 2, ex - 2);
    const y0 = right ? ey + 4 : ey - 9;
    const span = (lx: number, a: "start" | "end", lw: number) => (a === "start" ? [lx, lx + lw] : [lx - lw, lx]);
    const clash = (y: number) =>
      placed.some((p) => {
        const [a0, a1] = span(x, anchor, w);
        const [b0, b1] = span(p.x, p.anchor, p.w);
        return Math.abs(p.y - y) < LABEL_STEP && a0 < b1 + 6 && b0 < a1 + 6;
      });
    let y = y0;
    for (let n = 1; clash(y) && n <= 2 * lines.length + 2; n++) {
      const step = Math.ceil(n / 2) * LABEL_STEP * (n % 2 === 1 ? -1 : 1);
      const cand = y0 + step;
      if (cand < 12 || cand > scales.plot.bottom - 4) continue;
      y = cand;
    }
    const moved = Math.abs(y - y0) > 1;
    const leader = !moved ? null : right ? `M${ex + 1} ${ey}L${ex + 4} ${ey}L${ex + 8} ${y - 4}` : `M${ex} ${ey - 1}L${ex} ${ey - 4}L${ex - 3} ${y + 3}`;
    placed.push({ ...line, ex, ey, x, y, anchor, leader, w });
  }
  return placed;
}

/**
 * SVG layer over the canvas: axes (d3-axis ticks), the dashed risk-ceiling line, the names of the
 * frontier lines and the markers, each drawn at its mix's actual risk and return. Updates on
 * every slider tick.
 */
export function Overlay({ scales, phone, ceiling, selected, current, funds, selectedLabel, currentLabel, position, busy, cards, lines, legend, lineCharW, hot, onRiskPixel, onDivDrag, onNudge, pinned, pinnedBox, pinnedId, onPin }: Props) {
  const xAxisRef = useRef<SVGGElement>(null);
  const yAxisRef = useRef<SVGGElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  // `fromMark`: the press began on the square, so it is a tap on that marker unless it moves far
  // enough to be a drag of the selected point.
  const drag = useRef<{ x0: number; y0: number; grabDx: number; axis: "x" | "y" | null; fromMark: boolean } | null>(null);
  // When a tap on the selected point last pinned or unpinned (event time): the focus it brings opens
  // no card. -Infinity means never tapped, so a focus early in the page's life still opens the card.
  const tapped = useRef(-Infinity);
  const [dragging, setDragging] = useState(false);
  // A drag of the point, or a key held on it, is an interaction in progress for the whole app.
  const hold = useHold();
  const [tip, setTip] = useState<MarkId | null>(null);
  const [cardH, setCardH] = useState(250);
  const [fundShown, setFundShown] = useState<string | null>(null);
  const { x, y, plot } = scales;

  useEffect(() => {
    if (!xAxisRef.current || !yAxisRef.current) return;
    // offset(0): ticks sit exactly on the scale, so the markers, the canvas and the axes agree.
    select(xAxisRef.current).call(axisBottom(x).tickValues(x.ticks(phone ? 5 : 9).filter((v) => v >= 0)).tickFormat((v) => fmtTick(Number(v))).tickSize(4).tickPadding(4).offset(0));
    select(yAxisRef.current).call(axisLeft(y).ticks(phone ? 5 : 7).tickFormat((v) => fmtTick(Number(v))).tickSize(4).tickPadding(4).offset(0));
    select(yAxisRef.current).select(".domain").remove();
  }, [x, y, phone]);

  // A ticker named by a tap stays until the next press anywhere but on a fund's dot.
  useEffect(() => {
    if (fundShown === null) return;
    const away = (e: PointerEvent) => {
      if (!(e.target instanceof Element) || !e.target.closest("[data-fund]")) setFundShown(null);
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, [fundShown]);
  // A card opened by a tap stays until the next press anywhere else.
  useEffect(() => {
    if (tip === null) return;
    const away = (e: PointerEvent) => {
      if (!(e.target instanceof Element) || !e.target.closest("[data-mark]")) setTip(null);
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, [tip]);
  // The card's real height, measured whenever its content could have changed.
  useLayoutEffect(() => {
    const h = cardRef.current?.offsetHeight;
    if (h) setCardH((was) => (Math.abs(h - was) > 1 ? h : was));
  }, [tip, cards]);

  const labels = useMemo(() => placeLabels(lines, scales, phone, lineCharW), [lines, scales, phone, lineCharW]);
  const fundLabels = useMemo(() => (funds ? placeFundLabels(funds.map((f) => ({ id: f.id, px: x(f.sigma), py: y(f.mu) })), scales.width, [...labels.map(labelBox), ...(legend ? [{ x0: legend.left, x1: legend.left + legend.width, y0: legend.top, y1: legend.top + legend.height }] : [])]) : []), [funds, x, y, scales.width, labels, legend]);

  const sx = x(selected.sigma);
  const sy = y(selected.mu);
  const cx = x(ceiling.sigma);
  const cTop = Math.min(plot.bottom, y(ceiling.mu));
  const at: Record<MarkId, { px: number; py: number } | null> = {
    selected: { px: sx, py: sy },
    current: current ? { px: x(current.sigma), py: y(current.mu) } : null,
  };

  const local = (e: ReactPointerEvent) => {
    const r = svgRef.current?.getBoundingClientRect();
    return { px: e.clientX - (r?.left ?? 0), py: e.clientY - (r?.top ?? 0) };
  };
  const startDrag = (e: ReactPointerEvent<SVGGElement>, fromMark: boolean) => {
    if (busy || (e.pointerType === "mouse" && e.button !== 0)) return;
    const p = local(e);
    // Remember where the pointer grabbed, so the ceiling and the point do not jump under it.
    drag.current = { x0: p.px, y0: p.py, grabDx: cx - p.px, axis: null, fromMark };
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // capture is a convenience only
    }
    if (fromMark) return; // a tap opens the marker's own card; only a real move drags
    setDragging(true);
    hold.pointer(e.pointerId);
    setTip("selected");
  };
  // The selected point: a press that comes back up without travelling is a click (pin or unpin
  // its card); one that travels is a drag of the point (pin.ts decides which).
  // While a tensor loads the point is disabled, and so is its pin.
  const onPointerDown = (e: ReactPointerEvent<SVGGElement>) => {
    if (!busy && (e.pointerType !== "mouse" || e.button === 0)) onPin({ type: "press", id: e.pointerId, x: e.clientX, y: e.clientY });
    startDrag(e, false);
  };
  const onSelectedMove = (e: ReactPointerEvent<SVGGElement>) => {
    onPin({ type: "move", id: e.pointerId, x: e.clientX, y: e.clientY });
    onPointerMove(e);
  };
  const onSelectedUp = (e: ReactPointerEvent<SVGGElement>) => {
    // a tap that pins or unpins is not also a tap that opens the ordinary card beside the point
    if (e.pointerType === "touch" && drag.current && drag.current.axis === null) {
      tapped.current = e.timeStamp;
      setTip(null);
    }
    onPin({ type: "release", id: e.pointerId });
    endDrag();
  };
  const onSelectedCancel = (e: ReactPointerEvent<SVGGElement>) => {
    onPin({ type: "cancel", id: e.pointerId });
    endDrag();
  };
  const onPointerMove = (e: ReactPointerEvent<SVGGElement>) => {
    const d = drag.current;
    if (!d) return;
    const p = local(e);
    if (d.axis === null) {
      const dx = Math.abs(p.px - d.x0);
      const dy = Math.abs(p.py - d.y0);
      if (Math.max(dx, dy) < AXIS_LOCK) return;
      d.axis = dx >= dy ? "x" : "y";
      if (d.fromMark) {
        setDragging(true);
        hold.pointer(e.pointerId);
        setTip("selected");
      }
      if (d.axis === "y") {
        // Movement is measured from here, so the point leaves from where it is without a jump.
        d.y0 = p.py;
        onDivDrag(0, true);
      }
    }
    if (d.axis === "x") onRiskPixel(p.px + d.grabDx);
    else onDivDrag(p.py - d.y0, false);
  };
  const endDrag = () => {
    drag.current = null;
    setDragging(false);
    hold.endPointer();
  };
  const onKeyDown = (e: KeyboardEvent<SVGGElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (!busy) onPin({ type: "key" });
      return;
    }
    const moves: Record<string, [number, number]> = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] };
    const move = moves[e.key];
    if (!move || busy) return;
    e.preventDefault();
    hold.key(); // a held key is one interaction, ended by its release
    onNudge(move[0], move[1]);
  };

  const squareHit = phone ? HIT : 14;
  // Hover shows a marker's card with a mouse; a tap or keyboard focus shows it too.
  const show = (id: MarkId) => ({
    onPointerEnter: (e: ReactPointerEvent) => {
      if (e.pointerType !== "touch") setTip(id);
    },
    onPointerLeave: (e: ReactPointerEvent) => {
      if (e.pointerType !== "touch" && !drag.current) setTip(null);
    },
    onFocus: (e: FocusEvent) => {
      if (id === "selected" && e.timeStamp - tapped.current < 1000) return;
      setTip(id);
    },
    onBlur: () => setTip(null),
  });
  // A tap on a marker opens its card; the next press anywhere else, or Escape, closes it.
  const tapToggle = (id: MarkId) => ({
    onClick: () => setTip(id),
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key === "Escape") setTip(null);
    },
  });

  // On a phone the selected point is a drag handle 44 px across, with the square often close by.
  // The square is drawn above the handle: a tap on it opens its card, and a press on it that moves
  // drags the selected point. With a mouse too it can sit right beside the selected point, and its
  // card must open on hover.
  const fromMark = { onPointerDown: (e: ReactPointerEvent<SVGGElement>) => startDrag(e, true), onPointerMove, onPointerUp: endDrag, onPointerCancel: endDrag, onLostPointerCapture: endDrag };
  // A click or tap on the selected point's centre always reaches the point (and pins its card);
  // keyboard focus still reaches every marker. A marker drawn right on the point (as is the
  // square when the entered mix is the selected one) lets presses through; one close by draws its
  // hit area short of the point's centre.
  const fromPoint = (id: MarkId) => {
    const p = at[id];
    return p ? Math.hypot(p.px - sx, p.py - sy) : Infinity;
  };
  const yields = (id: MarkId) => fromPoint(id) < (phone ? HIT / 2 : 6);
  const through = (id: MarkId) => (yields(id) ? { style: { pointerEvents: "none" as const } } : {});
  const hitR = (id: MarkId, base: number) => Math.max(6, Math.min(base, fromPoint(id) - 6));

  // The card sits beside its marker, on the side with room, and never leaves the chart; while the
  // selected mix's card is pinned, the point's own hover card gives way to it and the other
  // markers' cards keep off it.
  const where = tip && !(pinned && tip === "selected") ? at[tip] : null;
  const cardW = phone ? CARD_W.phone : CARD_W.desktop;
  let cardLeft = 0;
  let cardTop = 0;
  if (where) {
    cardLeft = where.px + 24 + cardW <= scales.width - 4 ? where.px + 24 : where.px - 24 - cardW;
    cardLeft = Math.max(4, Math.min(cardLeft, scales.width - cardW - 4));
    cardTop = Math.max(4, Math.min(where.py - cardH / 2, scales.height - cardH - 4));
  }
  const placed = where ? avoidPinned({ left: cardLeft, top: cardTop, width: cardW, height: cardH }, pinnedBox, where, scales) : null;

  const selectedEl = (
    <g
            className={dragging ? "pt-selected dragging" : "pt-selected"}
            data-testid="point-selected"
            data-mark="selected"
            transform={`translate(${sx},${sy})`}
            tabIndex={0}
            role="slider"
            aria-label={selectedLabel}
            aria-orientation="horizontal"
            aria-valuemin={Number(position.min.toFixed(4))}
            aria-valuemax={Number(position.max.toFixed(4))}
            aria-valuenow={Number(position.s.toFixed(4))}
            aria-valuetext={selectedLabel}
            aria-disabled={busy || undefined}
            aria-describedby={pinned ? pinnedId : tip === "selected" && placed ? CARD_ID : undefined}
            data-pinned={pinned || undefined}
            onPointerDown={onPointerDown}
            onPointerMove={onSelectedMove}
            onPointerUp={onSelectedUp}
            onPointerCancel={onSelectedCancel}
            onLostPointerCapture={onSelectedCancel}
            {...show("selected")}
            onKeyDown={onKeyDown}
          >
            <circle className="hit" r={HIT} />
            <circle className="halo" r={16} />
            <circle className="reticle-outer" r={23} />
            <circle className="reticle" r={16} />
            <circle className="dot-back" r={10.5} />
            <circle className="dot" r={8} />
          </g>
  );

  return (
    <>
      <svg ref={svgRef} className="overlay" width={scales.width} height={scales.height} role="group" aria-label="Chart markers">
        <g ref={xAxisRef} className="axis axis-x" transform={`translate(0,${plot.bottom})`} aria-hidden="true" />
        <g ref={yAxisRef} className="axis axis-y" transform={`translate(${plot.left},0)`} aria-hidden="true" />
        {hot && <path className="ghost-hot" d={hot.path} aria-hidden="true" />}
        <g className="line-labels">
          {labels.map((l) => (
            <g key={l.id} className={`line-label${l.primary ? " is-primary" : ""}${hot?.id === l.id ? " is-hot" : ""}`} data-testid={`frontier-label-${l.id}`} data-end-x={l.ex.toFixed(1)} data-end-y={l.ey.toFixed(1)}>
              {l.leader && <path className="leader" d={l.leader} />}
              <text x={l.x} y={l.y} textAnchor={l.anchor}>
                {l.label}
              </text>
            </g>
          ))}
        </g>
        <g data-testid="ceiling-line">
          <line className="ceiling-back" x1={cx} x2={cx} y1={plot.bottom} y2={cTop} />
          <line className="ceiling" x1={cx} x2={cx} y1={plot.bottom} y2={cTop} />
        </g>
        {fundLabels.map((f) => (
          <g
            key={f.id}
            className={f.side ? "fund-dot" : "fund-dot is-quiet"}
            data-fund={f.id}
            transform={`translate(${f.px},${f.py})`}
            {...(f.side
              ? {}
              : {
                  onPointerEnter: (e: ReactPointerEvent) => e.pointerType !== "touch" && setFundShown(f.id),
                  onPointerLeave: (e: ReactPointerEvent) => e.pointerType !== "touch" && setFundShown((was) => (was === f.id ? null : was)),
                  // a mouse names it on hover; a finger, tap by tap
                  onPointerUp: (e: ReactPointerEvent) => e.pointerType === "touch" && setFundShown((was) => (was === f.id ? null : f.id)),
                })}
          >
            {!f.side && <circle className="fund-hit" r={9} />}
            <circle r={2.6} />
            {f.side && (
              <text data-testid={`fund-label-${f.id}`} x={f.side === "right" ? FUND_GAP : -FUND_GAP} y={3} textAnchor={f.side === "right" ? "start" : "end"}>
                {f.id}
              </text>
            )}
          </g>
        ))}
        {fundLabels
          .filter((f) => !f.side && f.id === fundShown)
          .map((f) => (
            <text key={f.id} className="fund-shown" data-testid={`fund-label-${f.id}`} x={f.px + FUND_GAP} y={f.py + 3}>
              {f.id}
            </text>
          ))}
        {phone && selectedEl}
        {!phone && selectedEl}
        {at.current && (
          <g className="mark drags" data-mark="current" tabIndex={0} role="img" aria-label={currentLabel} aria-describedby={tip === "current" && placed ? CARD_ID : undefined} {...show("current")} {...tapToggle("current")} {...fromMark} {...through("current")}>
            <circle className="hit" cx={at.current.px} cy={at.current.py} r={hitR("current", squareHit)} />
            <rect className="pt-current" data-testid="point-current" x={at.current.px - 6.5} y={at.current.py - 6.5} width={13} height={13} rx={2} />
          </g>
        )}
      </svg>
      {tip && placed && cards[tip] && (
        <div ref={cardRef} id={CARD_ID} className={phone ? "tooltip is-compact" : "tooltip"} role="tooltip" style={{ left: placed.left, top: placed.top, width: cardW }}>
          {cards[tip]}
          {tip === "selected" && <p className="tip-more">{phone ? plain.pinHintPhone : plain.pinHint}</p>}
        </div>
      )}
    </>
  );
}
