// Small drawn marks used as icons: lines on a 24-unit grid, drawn in the current text
// colour. The page draws its marks instead of using text glyphs (✓ ✗ ▸ ○).

/** Path data for each mark. Also used by the packet outcome marks on the map. */
export const MARK_PATHS = {
  tick: "M5 12.5l4.5 4.5L19 7.5",
  cross: "M6 6l12 12M18 6L6 18",
  chevron: "M9 6l6 6-6 6",
  open: "M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14z",
  warn: "M12 4l9 16H3z M12 10v4 M12 17.5v.01",
  info: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M12 11v6 M12 7.5v.01",
  hint: "M9 18h6 M10 21h4 M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
  play: "M7 4l12 8-12 8z",
};

/** @param {{name: keyof typeof MARK_PATHS, className?: string}} props */
export default function Mark({ name, className = "" }) {
  return (
    <svg className={("mark " + className).trim()} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={MARK_PATHS[name]} />
    </svg>
  );
}
