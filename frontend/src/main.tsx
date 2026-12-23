import "./styles/index.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";

async function bootstrap() {
  const rootEl = document.getElementById("root")!;

  if (import.meta.env.DEV && window.location.search.includes("gallery=1")) {
    const { mountGallery } = await import("./gallery/mountGallery");
    mountGallery(rootEl);
    return;
  }

  if (
    import.meta.env.DEV &&
    window.location.search.includes("diagnostics=1") &&
    window.location.pathname === "/"
  ) {
    window.history.replaceState(null, "", "/__dev/diagnostics");
  }

  createRoot(rootEl).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
}

void bootstrap();
