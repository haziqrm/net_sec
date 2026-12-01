// Something that is not built yet (a menu entry, a module tile, a level card): dimmed,
// marked aria-disabled and does nothing when pressed. It can still take focus, so
// keyboard users find it too. "Coming soon" shows only as a tooltip on hover or focus;
// screen readers get it as the item's description.
//
// The tooltip is a sibling of the item, not inside it, so it never becomes part of the
// item's name; it is display:none until shown, so it is not part of the page's text.

/**
 * @param {{id: string, className: string, children: any, tip?: string, below?: boolean}} props
 *   the tooltip sits to the right of the item, or under it with ``below``
 */
export default function Soon({ id, className, children, tip = "Coming soon", below = false }) {
  return (
    <span className={"soon-wrap" + (below ? " soon-below" : "")}>
      <span id={id} className={`${className} is-soon`} role="link" aria-disabled="true" tabIndex={0}
        aria-describedby={`${id}-tip`} onClick={(e) => e.preventDefault()}>
        {children}
      </span>
      <span id={`${id}-tip`} role="tooltip" className="soon-tip">{tip}</span>
    </span>
  );
}
