import { ChevronDown, Info } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Tensor } from "../api/tensor";
import { plain, stressGap } from "../copy";
import { signedPct } from "../format";
import { stressReturn } from "../math/portfolio";

type Props = {
  tensor: Tensor;
  wSel: number[];
  wNow: number[] | null;
  details: boolean;
  phone: boolean;
  open: boolean;
  onToggle: () => void;
  /** Rises each time the visitor asks for the Stress tests: the strip is outlined for a moment. */
  shown: number;
};

/** The three crises, with the short names a phone has room for. */
const CRISES = [
  ["gfc2008", "2008"],
  ["covid2020", "2020"],
  ["rates2022", "2022"],
] as const;
/** Under this share of a mix missing, the figure stands for the whole mix. */
const WHOLE = 0.0005;

/**
 * "Stress tests": three fixed windows of real history in a strip under Selected mix, open when the
 * page loads; its title closes and opens it (intro spec 8). Never a number for a mix that mostly did not exist (spec 4.10); a figure for part
 * of a mix is marked, and its sentence is always read out and one click away on screen.
 */
export function Stress({ tensor, wSel, wNow, details, phone, open: stripOpen, onToggle, shown }: Props) {
  const [why, setWhy] = useState<string | null>(null);
  const strip = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = strip.current;
    if (shown === 0 || !el) return;
    el.classList.add("is-shown");
    const timer = setTimeout(() => el.classList.remove("is-shown"), 1800);
    return () => {
      clearTimeout(timer);
      el.classList.remove("is-shown");
    };
  }, [shown]);
  return (
    <section ref={strip} className="stress" id="section-stress" data-testid="section-stress" aria-expanded={stripOpen} aria-label={plain.chips.stress}>
      <div className="strip-label">
        <button type="button" className="stress-toggle" data-testid="toggle-stress" aria-expanded={stripOpen} aria-controls="stress-body" onClick={onToggle}>
          <span className="heading">{plain.chips.stress}</span>
          <ChevronDown className="chev" size={18} aria-hidden="true" />
        </button>
        <p className="advice">{plain.advice}</p>
      </div>
      <div className="crises" id="stress-body" hidden={!stripOpen}>
        {CRISES.map(([id, short]) => {
          const win = tensor.stress[id];
          const sel = stressReturn(wSel, win.r);
          const now = wNow ? stressReturn(wNow, win.r) : null;
          const missing = win.r.filter((v) => v === null).length;
          const selPart = sel.value !== null && 1 - sel.covered >= WHOLE;
          const nowPart = now !== null && now.value !== null && 1 - now.covered >= WHOLE;
          const open = why === id;
          return (
            <article key={id} className="crisis" data-testid={`stress-${id}`}>
              <h3 className="heading">
                {phone ? (
                  <>
                    <span className="sr-only">{win.label}</span>
                    <span aria-hidden="true">{short}</span>
                  </>
                ) : (
                  win.label
                )}
                {(selPart || nowPart) && (
                  <button type="button" className="why" aria-label={`${win.label}: ${plain.stressWhy}`} title={plain.stressWhy} aria-expanded={open} onClick={() => setWhy(open ? null : id)}>
                    <Info size={14} aria-hidden="true" />
                  </button>
                )}
              </h3>
              <div>
                {sel.value === null ? (
                  <p className="big">{plain.stressSentinel}</p>
                ) : (
                  <p className="big">
                    <span className="sr-only">What this mix did: </span>
                    <b className={`num ${sel.value < 0 ? "neg" : "pos"}`}>{signedPct(sel.value)}</b> ({plain.selectedMix})
                  </p>
                )}
                {selPart && <span className="part">{plain.stressPart}</span>}
              </div>
              {selPart && <p className={open ? "gap" : "sr-only"}>{stressGap(missing, tensor.universe.funds.length, ((1 - sel.covered) * 100).toFixed(1))}</p>}
              {now && (
                <div>
                  {now.value === null ? (
                    <p>{plain.currentMix}: not enough of it existed then to say.</p>
                  ) : (
                    <p>
                      <strong className="entered">
                        {plain.currentMix}: <span className="num">{signedPct(now.value)}</span>
                      </strong>
                    </p>
                  )}
                  {nowPart && <span className="part">{plain.stressPart}</span>}
                </div>
              )}
              {nowPart && <p className={open ? "gap" : "sr-only"}>{`${plain.currentMix}: the result is for the part of it that existed then.`}</p>}
              {details && <p className="tech">{`Buy-and-hold with the selected weights, ${win.start} to ${win.end}`}</p>}
            </article>
          );
        })}
      </div>
    </section>
  );
}
