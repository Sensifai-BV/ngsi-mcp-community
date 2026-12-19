import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { initI18n } from "./i18n";
import "./styles/index.css";

async function bootstrap(): Promise<void> {
  await initI18n();
  const rootEl = document.getElementById("root");
  if (!rootEl) {
    throw new Error("Root element '#root' missing.");
  }
  createRoot(rootEl).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void bootstrap();
