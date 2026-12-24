// Command list, under the map and always there: every command of the level with its
// template and what it does. Clicking one puts the template in the terminal, ready to fill
// in; it does not run it.
import { Hexagon } from "./PixelIcons.jsx";

/**
 * The text to put in the terminal, and which part of it to select: the first thing to fill
 * in. Optional parts, in [brackets], are left out.
 * @param {string} template
 * @returns {{text: string, from: number, to: number}}
 */
export function fillIn(template) {
  const text = template.replace(/\s*\[[^\]]*\]/g, "");
  const m = /<[^>]+>|\S+\|\S+/.exec(text);
  return { text, from: m ? m.index : text.length, to: m ? m.index + m[0].length : text.length };
}

/**
 * @param {{commands: {name: string, template: string, help: string}[], disabled: boolean,
 *          onPick: (template: string) => void}} props
 */
export default function CommandPanel({ commands, disabled, onPick }) {
  return (
    <section id="command-panel" className="panel plate command-panel" aria-label="Commands">
      <div className="panel-head">
        <Hexagon />
        <h2>Commands</h2>
      </div>
      <ul className="command-list">
        {commands.map((c) => (
          <li key={c.name}>
            <button id={`cmd-${c.name}`} type="button" className="command" disabled={disabled}
              title="Put this in the terminal" onClick={() => onPick(c.template)}>
              <code>{c.template}</code>
              <span>{c.help}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
