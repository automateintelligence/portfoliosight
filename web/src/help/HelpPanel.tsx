import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { helpWords, stepLine, steps, topics, type Block, type HelpSection } from "./pages";

/** Text with `**bold**` marks and {n}, the visitor's own limit. */
function Rich({ text, menuMax }: { text: string; menuMax: number }) {
  return (
    <>
      {text
        .replace("{n}", String(menuMax))
        .split("**")
        .map((part, i) => (i % 2 === 1 ? <strong key={i}>{part}</strong> : part))}
    </>
  );
}

export function HelpText({ blocks, menuMax, onSection }: { blocks: Block[]; menuMax: number; onSection?: (id: HelpSection) => void }): ReactNode {
  return blocks.map((block, i) => {
    if ("p" in block) {
      return (
        <p key={i}>
          <Rich text={block.p} menuMax={menuMax} />
        </p>
      );
    }
    if ("ol" in block) {
      return (
        <ol key={i}>
          {block.ol.map((item, k) => (
            <li key={k}>
              <Rich text={typeof item === "string" ? item : item.text} menuMax={menuMax} />
              {typeof item !== "string" && (
                <ul>
                  {item.ul.map((line) => (
                    <li key={line}>
                      <Rich text={line} menuMax={menuMax} />
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ol>
      );
    }
    if ("open" in block) {
      return (
        <button key={i} type="button" className="btn" onClick={() => onSection?.(block.open)}>
          {block.label}
        </button>
      );
    }
    if ("link" in block) {
      return (
        <a key={i} className="btn" href={block.link}>
          {block.label}
        </a>
      );
    }
    return (
      <details key={i} className="help-fold">
        <summary>{block.fold}</summary>
        <HelpText blocks={block.blocks} menuMax={menuMax} onSection={onSection} />
      </details>
    );
  });
}

type Props = {
  /** The topic shown (its place in `topics`: 0 is the welcome, then the steps), or null for the list. */
  at: number | null;
  menuMax: number;
  /** Rises when the panel's title takes the keyboard focus; 0 while it opened by itself. */
  focus: number;
  onGo: (at: number | null) => void;
  onClose: () => void;
  onSection: (id: HelpSection) => void;
};

/** Help and the intro's steps: a panel beside the page, never over it (intro spec 5 and 6). */
export function HelpPanel({ at, menuMax, focus, onGo, onClose, onSection }: Props) {
  const title = useRef<HTMLHeadingElement>(null);
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
  }, [at]);
  useEffect(() => {
    if (focus > 0) title.current?.focus({ preventScroll: true });
  }, [focus]);
  const topic = at === null ? null : topics[at];
  return (
    <aside className="help-panel" id="help-panel" data-testid="help-panel" aria-label={helpWords.help} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div className="help-head">
        <span className="help-place">
          {at === null ? "" : (
            <button type="button" className="btn btn-quiet" onClick={() => onGo(null)}>
              {helpWords.topics}
            </button>
          )}
          {at !== null && at > 0 && <span>{stepLine(at)}</span>}
        </span>
        <button type="button" className="btn btn-icon btn-quiet" aria-label={helpWords.close} onClick={onClose}>
          <X size={17} aria-hidden="true" />
        </button>
      </div>
      <div className="help-body" ref={body}>
        <h2 ref={title} tabIndex={-1}>
          {topic ? topic.title : helpWords.help}
        </h2>
        {topic ? (
          <HelpText key={at} blocks={topic.blocks} menuMax={menuMax} onSection={onSection} />
        ) : (
          <ul className="help-list">
            {topics.map((t, i) => (
              <li key={t.title}>
                <button type="button" onClick={() => onGo(i)}>
                  {t.title}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {at !== null && (
        <div className="help-foot">
          {at > 0 && (
            <button type="button" className="btn" onClick={() => onGo(at - 1)}>
              {helpWords.back}
            </button>
          )}
          <span className="spacer" />
          <button type="button" className="btn btn-primary" onClick={() => (at < steps.length ? onGo(at + 1) : onClose())}>
            {at < steps.length ? helpWords.next : helpWords.done}
          </button>
        </div>
      )}
    </aside>
  );
}
