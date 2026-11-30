// The Home icon, top left on every screen: a link to the main menu.
export default function HomeLink() {
  return (
    <a id="home-link" href="#/" className="home-link" aria-label="Home">
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M3.5 11 12 3.5l8.5 7.5" />
        <path d="M5.5 9.5V20h5v-6h3v6h5V9.5" />
      </svg>
    </a>
  );
}
