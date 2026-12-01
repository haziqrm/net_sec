// Entry point: global styles, then the app.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/theme.css";
import "./styles/app.css";
import App from "./App.jsx";
import { followSystem } from "./prefs.js";

followSystem();

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
