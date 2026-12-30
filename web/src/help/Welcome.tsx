import type { Ref } from "react";
import { HelpText } from "./HelpPanel";
import { helpWords, welcome } from "./pages";

const KEY = "ps.intro";

/** Whether this browser has finished or skipped the intro. */
export function introSeen(): boolean {
  try {
    return globalThis.localStorage?.getItem(KEY) === "done";
  } catch {
    return false;
  }
}

export function markIntroSeen(): void {
  try {
    globalThis.localStorage?.setItem(KEY, "done");
  } catch {
    // storage unavailable: the welcome shows again next time
  }
}

/** The first thing a new visitor sees, above the chart (intro spec 4 and 5). */
export function Welcome({ ref, menuMax, onShow, onSkip }: { ref: Ref<HTMLElement>; menuMax: number; onShow: () => void; onSkip: () => void }) {
  return (
    <section className="wrap" ref={ref} data-testid="welcome" aria-label={welcome.title}>
      <div className="welcome">
        <h2>{welcome.title}</h2>
        <HelpText blocks={welcome.blocks} menuMax={menuMax} />
        <div className="welcome-go">
          <button type="button" className="btn btn-primary" onClick={onShow}>
            {helpWords.show}
          </button>
          <button type="button" className="btn" onClick={onSkip}>
            {helpWords.skip}
          </button>
        </div>
      </div>
    </section>
  );
}
