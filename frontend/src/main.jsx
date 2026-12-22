// Entry point: global styles, then the app.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/screens.css";
import "./styles/level.css";
import "./styles/overlays.css";
import "./styles/crt.css";
import App from "./App.jsx";
import { setupCrt } from "./crt.js";
import { followSystem } from "./prefs.js";

followSystem();
setupCrt();

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
    <div className="crt" aria-hidden="true" />
  </StrictMode>,
);
