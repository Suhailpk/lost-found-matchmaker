import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";

type Status = "Checking connection" | "Connected" | "Connection failed";

function Setup() {
  const [status, setStatus] = useState<Status>("Checking connection");
  const [session, setSession] = useState("");
  async function check() {
    setStatus("Checking connection");
    setSession("");
    try {
      const response = await fetch("/api/health/", {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (data.database !== "ready") throw Error();
      setSession(data.signed_in ? "Signed in" : "Guest");
      setStatus("Connected");
    } catch {
      setStatus("Connection failed");
    }
  }
  useEffect(() => {
    void check();
  }, []);
  return (
    <main>
      <header>
        <b>Lost &amp; Found Matchmaker</b>
        <span>LOCAL DEMO</span>
      </header>
      <section>
        <small>02 / DEVELOPMENT SETUP</small>
        <h1>Connection check</h1>
        <p>
          Check that the React app can reach the Django API and PostgreSQL before
          adding found items.
        </p>
        <article aria-live="polite">
          <div>
            React interface <strong>Ready</strong>
          </div>
          <div>
            API and database{" "}
            <strong className={status.includes("failed") ? "error" : ""}>
              {status}
            </strong>
          </div>
          <div>
            Browser session <strong>{session || "Unavailable"}</strong>
          </div>
        </article>
        {status === "Connection failed" && (
          <p>
            Check the Django terminal and database container, then try again.
          </p>
        )}
        <button onClick={check} disabled={status === "Checking connection"}>
          Check again
        </button>
      </section>
      <footer>Next milestone &nbsp; / &nbsp; Staff intake and item records</footer>
    </main>
  );
}

async function bootstrap() {
  const root = document.getElementById("root")!;
  if (import.meta.env.DEV && window.location.search.includes("gallery=1")) {
    const { mountGallery } = await import("./gallery/mountGallery");
    mountGallery(root);
    return;
  }
  await import("./style.css");
  createRoot(root).render(<Setup />);
}

void bootstrap();
