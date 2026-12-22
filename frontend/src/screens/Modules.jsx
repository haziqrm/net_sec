// Module selection (#/modules): "Choose your module:" and one plain tile per module in
// a row. A module with a playable level opens its level selection; the others are
// dimmed with a "Coming soon" tooltip and do nothing.
import ScreenFrame from "../components/ScreenFrame.jsx";
import Soon from "../components/Soon.jsx";
import { useLevels } from "../hooks/useLevels.js";

export default function Modules() {
  const { modules, error } = useLevels();
  return (
    <ScreenFrame id="modules" windowTitle="Module select" back="#/"
      title={<><span className="title-display">Choose your</span>{" "}<span className="title-rest">module:</span></>}>
      {error && <p className="screen-error" role="alert">{error}</p>}
      <ul className="module-row" aria-label="Modules">
        {(modules || []).map((m) => (
          <li key={m.id}>
            {m.status === "available"
              ? <a id={`module-${m.id}`} href={`#/${m.id}`} className="tile">{m.title}</a>
              : <Soon id={`module-${m.id}`} className="tile" below>{m.title}</Soon>}
          </li>
        ))}
      </ul>
    </ScreenFrame>
  );
}
