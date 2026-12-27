// Terminal panel: your own address in the title bar, output, the prompt line, the coach slot, and Hint / Worked Example /
// Reset underneath.
// Text from the server is rendered as text, never as HTML.
import { useEffect, useLayoutEffect, useRef } from "react";
import WithCode from "./Code.jsx";
import Coach from "./Coach.jsx";
import { Hexagon } from "./PixelIcons.jsx";

export const PROMPT = "attacker#";

/**
 * @param {{
 *   lines: {id: number, echo?: boolean, prompt?: string, text: string, cls: string, typing?: boolean}[],
 *   scrollTick: number,
 *   you: ?import("../types").Host,
 *   inputRef: import("react").RefObject<HTMLInputElement>,
 *   onSubmit: (line: string) => void,
 *   onHistory: (dir: -1 | 1) => string | null,
 *   onReset: () => void,
 *   coach: ?import("./Coach.jsx").CoachMessage,
 *   onDismissCoach: () => void,
 *   onHint: ?(() => void),   null when there is no Hint button
 *   onNextHint: () => void,
 *   hintDisabled: boolean,
 *   readOnly: boolean,
 *   readOnlyNote?: string,   said instead of the prompt meanwhile
 *   onExample: ?(() => void),   null when the level has no worked example
 *   exampleDisabled: boolean,
 *   keys?: any,   more buttons, before Reset
 * }} props
 */
export default function Terminal({
  lines, scrollTick, you, inputRef, onSubmit, onHistory, onReset, coach, onDismissCoach, onHint, onNextHint, hintDisabled, readOnly, onExample, exampleDisabled, keys,
  readOnlyNote = "Worked example: use the buttons under the map",
}) {
  const termRef = useRef(null);
  const outRef = useRef(null);
  // Whether the terminal is following the newest line. It stops only when the student
  // scrolls up to read, and starts again when they scroll back down or run a command.
  const pinned = useRef(true);

  const toBottom = () => {
    const term = termRef.current;
    if (term && pinned.current) term.scrollTop = term.scrollHeight;
  };

  // A command or replay frame always brings the newest line and the prompt into view.
  useLayoutEffect(() => {
    pinned.current = true;
    toBottom();
  }, [scrollTick]);

  // New output keeps the view at the bottom while pinned.
  useLayoutEffect(toBottom, [lines]);

  // So does any change of size: the coach card appearing or going (the terminal gets
  // shorter or taller), the window being resized, or the output growing.
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(toBottom);
    if (termRef.current) observer.observe(termRef.current);
    if (outRef.current) observer.observe(outRef.current);
    return () => observer.disconnect();
  }, []);

  const onScroll = () => {
    const term = termRef.current;
    pinned.current = term.scrollTop + term.clientHeight >= term.scrollHeight - 4;
  };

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
    <section className="terminal-panel" aria-label="Terminal">
      <div className="terminal-box">
        <div className="panel-head">
          <Hexagon />
          <h2>Terminal</h2>
          {you && <p id="own-address" className="own-address">You: {you.ip} <span>{you.mac}</span></p>}
        </div>
        <div id="term" className="terminal" aria-live="polite" ref={termRef} onClick={focusInput} onScroll={onScroll}>
          <div id="term-out" ref={outRef}>
            {lines.map((l) =>
              l.echo ? (
                // A line still being typed (worked example) is kept from screen readers
                // until it is complete, so it is read once, not a letter at a time.
                <div key={l.id} className={l.cls + (l.typing ? " typing" : "")} aria-hidden={l.typing || undefined}>
                  <span className="prompt">{l.prompt}</span>
                  {l.text}
                </div>
              ) : (
                <div key={l.id} className={l.cls || undefined}><WithCode text={l.text} /></div>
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
              disabled={readOnly}
              placeholder={readOnly ? readOnlyNote : undefined}
            />
          </form>
        </div>
        <Coach message={coach} onDismiss={onDismissCoach} onNextHint={onNextHint} onExample={onExample} />
      </div>
      <div className="controls">
        {onHint && (
          <button id="hint-btn" type="button" className="key primary" disabled={hintDisabled} onClick={onHint}>Hint</button>
        )}
        {onExample && (
          <button id="example-btn" type="button" className="key" disabled={exampleDisabled} onClick={onExample}>
            Worked Example
          </button>
        )}
        {keys}
        <button id="reset-btn" type="button" className="key danger" onClick={onReset}>Reset</button>
      </div>
    </section>
  );
}
