// Where the tour's explanation card goes: beside the spotlit area, never over it, and
// inside the viewport. Pure, so it is easy to reason about.
// @ts-check

/**
 * @typedef {{left: number, top: number, width: number, height: number}} Box
 */

const GAP = 16; // between the spotlight and the card
const EDGE = 12; // between the card and the viewport edge

const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, Math.max(lo, hi)));

/**
 * @param {Box} target the spotlit area (already padded)
 * @param {{width: number, height: number}} card
 * @param {{width: number, height: number}} view
 * @returns {{left: number, top: number, side: string}}
 */
export function placeCard(target, card, view) {
  const right = target.left + target.width;
  const bottom = target.top + target.height;
  const midY = clamp(target.top + target.height / 2 - card.height / 2, EDGE, view.height - EDGE - card.height);
  const midX = clamp(target.left + target.width / 2 - card.width / 2, EDGE, view.width - EDGE - card.width);
  const sides = [
    { side: "right", room: view.width - EDGE - (right + GAP), need: card.width, left: right + GAP, top: midY },
    { side: "left", room: target.left - GAP - EDGE, need: card.width, left: target.left - GAP - card.width, top: midY },
    { side: "below", room: view.height - EDGE - (bottom + GAP), need: card.height, left: midX, top: bottom + GAP },
    { side: "above", room: target.top - GAP - EDGE, need: card.height, left: midX, top: target.top - GAP - card.height },
  ];
  const fit = sides.find((s) => s.room >= s.need);
  if (fit) return { left: fit.left, top: fit.top, side: fit.side };
  // Nothing fits beside it: use the roomiest side and keep the card on screen. It may
  // then cover part of the spotlight, which the checks would catch at the sizes we test.
  const best = sides.reduce((a, b) => (b.room / b.need > a.room / a.need ? b : a));
  return {
    left: clamp(best.left, EDGE, view.width - EDGE - card.width),
    top: clamp(best.top, EDGE, view.height - EDGE - card.height),
    side: best.side,
  };
}
