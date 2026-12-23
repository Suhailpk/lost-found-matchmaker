import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, Card, StatusBadge } from "../components";

type ConnectionStatus = "Checking connection" | "Connected" | "Connection failed";

/**
 * Legacy Phase 2 connection diagnostics relocated into a dev-only route
 * (/__dev/diagnostics and /?diagnostics=1) so the default homepage renders
 * the production landing page cleanly without style.css CSS bleed.
 */
export function DevDiagnosticsPage() {
  const [status, setStatus] = useState<ConnectionStatus>("Checking connection");
  const [sessionText, setSessionText] = useState("Unavailable");

  async function runCheck() {
    setStatus("Checking connection");
    setSessionText("Checking...");
    try {
      const response = await fetch("/api/health/", {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error("HTTP error");
      const data = (await response.json()) as {
        database?: string;
        signed_in?: boolean;
      };
      if (data.database !== "ready") throw new Error("DB not ready");
      setSessionText(data.signed_in ? "Signed in (unresolved capabilities)" : "Guest");
      setStatus("Connected");
    } catch {
      setSessionText("Unavailable");
      setStatus("Connection failed");
    }
  }

  useEffect(() => {
    void runCheck();
  }, []);

  return (
    <div
      style={{
        maxWidth: "760px",
        margin: "0 auto",
        padding: "var(--space-xl) var(--space-base)",
        display: "flex",
        flexDirection: "column",
        gap: "var(--space-lg)",
      }}
    >
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "var(--space-sm)" }}>
        <span className="type-mono-sm" style={{ color: "var(--color-tertiary)" }}>
          DEV-ONLY DIAGNOSTICS • /__dev/diagnostics
        </span>
        <StatusBadge label="Dev Tool Only" tone="info" />
      </div>

      <h1 className="type-headline-lg">Backend Connection Check</h1>
      <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
        Verify that the Vite proxy on port 5174 reaches the local Django API on
        port 8002 and PostgreSQL on port 55432.
      </p>

      <Card
        header={
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span className="type-title-md">Service Diagnostics</span>
            <StatusBadge
              label={status}
              tone={
                status === "Connected"
                  ? "success"
                  : status === "Connection failed"
                    ? "error"
                    : "info"
              }
            />
          </div>
        }
        footer={
          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-md)", alignItems: "center" }}>
            <Button
              onClick={() => void runCheck()}
              busy={status === "Checking connection"}
              loadingText="Checking..."
            >
              Check again
            </Button>
            <Link to="/" className="type-label-lg">
              Open Landing Page
            </Link>
            <Link to="/?gallery=1" className="type-label-lg">
              Open Component Gallery
            </Link>
          </div>
        }
      >
        <dl
          aria-live="polite"
          style={{
            margin: 0,
            display: "grid",
            gridTemplateColumns: "1fr auto",
            gap: "var(--space-md)",
          }}
        >
          <dt className="type-body-md">React interface</dt>
          <dd className="type-mono-md" style={{ margin: 0, color: "var(--color-success)" }}>
            Ready
          </dd>

          <dt className="type-body-md">API and database (/api/health/)</dt>
          <dd
            className="type-mono-md"
            style={{
              margin: 0,
              color:
                status === "Connection failed"
                  ? "var(--color-error)"
                  : "var(--color-primary)",
            }}
          >
            {status}
          </dd>

          <dt className="type-body-md">Browser session probe</dt>
          <dd className="type-mono-md" style={{ margin: 0 }}>
            {sessionText}
          </dd>
        </dl>
      </Card>

      {status === "Connection failed" && (
        <Alert tone="error" title="Backend offline or unreachable">
          Start Django on port 8002 and PostgreSQL on port 55432, then select
          Check again.
        </Alert>
      )}
    </div>
  );
}
