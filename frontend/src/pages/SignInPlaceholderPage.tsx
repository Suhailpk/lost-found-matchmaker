import { Link, useSearchParams } from "react-router-dom";
import type { SessionState } from "../auth/sessionContract";
import { Alert, Card, StatusBadge } from "../components";

export interface SignInPlaceholderPageProps {
  session: SessionState;
}

/**
 * Honest sign-in gateway placeholder for Phase 5.3.
 * Authentication and session capability endpoints belong strictly to Phase 5.4.
 */
export function SignInPlaceholderPage({ session }: SignInPlaceholderPageProps) {
  const [params] = useSearchParams();
  const nextPath = params.get("next");

  return (
    <div
      style={{
        maxWidth: "680px",
        margin: "0 auto",
        padding: "var(--space-2xl) var(--space-base)",
        display: "flex",
        flexDirection: "column",
        gap: "var(--space-lg)",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
        <span className="type-mono-sm" style={{ color: "var(--color-tertiary)" }}>
          PHASE 5.4 MILESTONE GATE • AUTHENTICATION BOUNDARY
        </span>
        <h1 className="type-headline-lg">Sign in to matchmaker.</h1>
        <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
          Authenticated search, lost-item reporting, claims, and organization
          staff workflows connect to verified Django session and CSRF APIs in
          Phase 5.4.
        </p>
      </div>

      <Card
        header={
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-sm)" }}>
            <span className="type-title-md">Current authentication availability</span>
            <StatusBadge
              label={
                session.status === "authenticated_unresolved"
                  ? "Session Unresolved"
                  : session.status === "unavailable"
                    ? "Backend Offline"
                    : "Pending Phase 5.4"
              }
              tone={
                session.status === "unavailable"
                  ? "warning"
                  : session.status === "authenticated_unresolved"
                    ? "info"
                    : "neutral"
              }
            />
          </div>
        }
        footer={
          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-md)" }}>
            <Link to="/" className="type-label-lg">
              Return to public landing page
            </Link>
          </div>
        }
      >
        <p className="type-body-md">
          No fake login, mock user switcher, or client-side role bypass is
          enabled in Phase 5.3. When Phase 5.4 connects public session login,
          logout, and current-user capabilities, this route will verify your
          account directly with Django.
        </p>
        {nextPath && (
          <p className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            Requested destination: {nextPath}
          </p>
        )}
      </Card>

      {session.status === "unavailable" && (
        <Alert tone="warning" title="Django backend unreachable">
          The public landing experience remains available offline. Protected API
          routes require the local Django server on port 8002.
        </Alert>
      )}
    </div>
  );
}
