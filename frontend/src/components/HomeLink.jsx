// The Home icon, top left on every screen: a link to the main menu.
import { PixelIcon } from "./PixelIcons.jsx";

export default function HomeLink() {
  return (
    <a id="home-link" href="#/" className="home-link" aria-label="Home">
      <PixelIcon name="home" />
    </a>
  );
}
