// Terminal panel: output, the prompt line, the coach slot, and Hint / Worked Example /
// Reset underneath.
// Text from the server is rendered as text, never as HTML.
import { useLayoutEffect, useRef } from "react";
import Coach from "./Coach.jsx";

export const PROMPT = "attacker#";

/**
 * @param {{
 *   lines: {id: number, echo?: boolean, prompt?: string, text: string, cls: string}[],
 *   scrollTick: number,
 *   inputRef: import("react").RefObject<HTMLInputElement>,
 *   onSubmit: (line: string) => void,
 *   onHistory: (dir: -1 | 1) => string | null,
 *   onReset: () => void,
 *   coach: ?import("./Coach.jsx").CoachMessage,
 *   onDismissCoach: () => void,
 *   onHint: () => void,
 *   onNextHint: () => void,
 *   hintDisabled: boolean,
 *   readOnly: ?("defended"|"example"),
 *   onExample: () => void,
 *   exampleDisabled: boolean,
 * }} props
 */
export default function Terminal({
  lines, scrollTick, inputRef, onSubmit, onHistory, onReset, coach, onDismissCoach, onHint, onNextHint, hintDisabled, readOnly, onExample, exampleDisabled,
}) {
  const termRef = useRef(null);

  // Scroll to the bottom when an action asks for it (after a command, each replay frame).
  useLayoutEffect(() => {
    const term = termRef.current;
    if (term) term.scrollTop = term.scrollHeight;
  }, [scrollTick]);

  const submit = (event) => {
    event.preventDefault();
    const input = inputRef.current;
    const line = input.value;
    input.value = "";
    onSubmit(line);
  };

  const keyDown = (event) => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    const value = onHistory(event.key === "ArrowUp" ? -1 : 1);
    if (value !== null) {
      event.target.value = value;
      event.preventDefault();
    }
  };

  const focusInput = () => {
    if (!readOnly && !window.getSelection().toString()) inputRef.current.focus();
  };

  return (
    <section className="panel plate terminal-panel" aria-label="Terminal">
      <div className="panel-head">
        <h2>Terminal</h2>
      </div>
      <div id="term" className="terminal" aria-live="polite" ref={termRef} onClick={focusInput}>
        <div id="term-out">
          {lines.map((l) =>
            l.echo ? (
              <div key={l.id} className={l.cls}>
                <span className="prompt">{l.prompt}</span>
                {l.text}
              </div>
            ) : (
              <div key={l.id} className={l.cls || undefined}>{l.text}</div>
            ),
          )}
        </div>
        <form id="term-form" className="term-line" autoComplete="off" onSubmit={submit}>
          <label htmlFor="term-input" className="prompt">{PROMPT}</label>
          <input
            id="term-input"
            ref={inputRef}
            type="text"
            maxLength={200}
            spellCheck={false}
            autoCapitalize="off"
            onKeyDown={keyDown}
            disabled={!!readOnly}
            placeholder={readOnly ? `${readOnly === "example" ? "Worked example" : "Replay"}: use the buttons under the map` : undefined}
          />
        </form>
      </div>
      <Coach message={coach} onDismiss={onDismissCoach} onNextHint={onNextHint} onExample={onExample} />
      <div className="controls">
        <button id="hint-btn" type="button" className="key" disabled={hintDisabled} onClick={onHint}>Hint</button>
        <button id="example-btn" type="button" className="key" disabled={exampleDisabled} onClick={onExample}>
          Worked Example
        </button>
        <button id="reset-btn" type="button" className="key" onClick={onReset}>Reset</button>
      </div>
    </section>
  );
}
