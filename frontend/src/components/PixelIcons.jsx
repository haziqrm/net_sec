// The pixel icons: 1-bit pictures drawn as runs of squares on a small grid, so they stay
// sharp at any size. In a bitmap "#" is the icon's colour and "W" is always white.

const BITMAPS = {
  laptop: [
    "..############..",
    "..############..",
    "..##........##..",
    "..##........##..",
    "..##........##..",
    "..##........##..",
    "..##........##..",
    "..############..",
    "..############..",
    "################",
    "######....######",
    "################",
  ],
  router: [
    "..#..........#..",
    "..#..........#..",
    "..#..........#..",
    "..#..........#..",
    "################",
    "################",
    "##............##",
    "##..#.#.#.....##",
    "##............##",
    "################",
    "################",
    "................",
  ],
  server: [
    "..############..",
    "..#..........#..",
    "..#.##....#..#..",
    "..#..........#..",
    "..############..",
    "..#..........#..",
    "..#.##....#..#..",
    "..#..........#..",
    "..############..",
    "..#..........#..",
    "..#.##....#..#..",
    "..############..",
  ],
  hood: [
    ".....######.....",
    "....########....",
    "...##########...",
    "...##......##...",
    "...#.WW..WW.#...",
    "...#........#...",
    "...##......##...",
    "..####....####..",
    ".######..######.",
    "################",
    "################",
    "################",
  ],
  hosts: [
    ".####......####.",
    ".#..#......#..#.",
    ".#..#......#..#.",
    ".####......####.",
    "..##........##..",
    "################",
    "################",
    "..##........##..",
    ".####......####.",
    ".#..#......#..#.",
    ".#..#......#..#.",
    ".####......####.",
  ],
  home: [
    ".....##.....",
    "....####....",
    "...######...",
    "..########..",
    ".##########.",
    "############",
    ".##......##.",
    ".##..##..##.",
    ".##..##..##.",
    ".##..##..##.",
    ".##########.",
    "............",
  ],
  play: [
    "#.....",
    "##....",
    "###...",
    "####..",
    "#####.",
    "######",
    "######",
    "#####.",
    "####..",
    "###...",
    "##....",
    "#.....",
  ],
};
const CELL_W = { play: 2 }; // play's cells are about twice as wide as they are tall

/** @typedef {keyof typeof BITMAPS} IconName */

/** @param {IconName} name */
export const iconBox = (name) => `0 0 ${BITMAPS[name][0].length * (CELL_W[name] || 1)} ${BITMAPS[name].length}`;

/** The icon's squares, one <rect> per run. @param {{name: IconName}} props */
export function IconRects({ name }) {
  const w = CELL_W[name] || 1;
  return BITMAPS[name].flatMap((row, y) => [...row.matchAll(/#+|W+/g)].map((run) => (
    <rect key={`${run.index}-${y}`} x={run.index * w} y={y} width={run[0].length * w} height={1}
      fill={run[0][0] === "W" ? "#FFFFFF" : "currentColor"} />
  )));
}

/** @param {{name: IconName, className?: string}} props */
export function PixelIcon({ name, className = "" }) {
  return (
    <svg className={`pixel-icon ${className}`.trim()} viewBox={iconBox(name)} shapeRendering="crispEdges"
      aria-hidden="true" focusable="false">
      <IconRects name={name} />
    </svg>
  );
}

/** The black hexagon at the left of every title bar. */
export function Hexagon() {
  return (
    <svg className="hexagon" viewBox="0 0 32.0429 37" aria-hidden="true" focusable="false">
      <path d="M16.0215 0L32.0429 9.25V27.75L16.0215 37L0 27.75V9.25L16.0215 0Z" />
    </svg>
  );
}
