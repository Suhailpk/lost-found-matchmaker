import type { ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  evaluateRouteAccess,
  type RouteAccessLevel,
  type SessionState,
} from "../auth/sessionContract";
import { Alert, EmptyState, ErrorState, LoadingSpinner } from "../components";
import { PublicShell } from "../layouts/PublicShell";

export interface ProtectedRouteProps {
  access: RouteAccessLevel;
  session: SessionState;
  children: ReactNode;
}

/**
 * Fail-closed frontend capability boundary.
 * Never grants access when session state is unknown, guest, offline,
 * unresolved (/api/health/ alone), or lacks a valid verified org capability.
 * Authorization checks always remain authoritative in Django.
 */
export function ProtectedRoute({
  access,
  session,
  children,
}: ProtectedRouteProps) {
  const { orgId } = useParams<{ orgId?: string }>();
  const location = useLocation();

  const decision = evaluateRouteAccess({ access, session, orgId });

  if (decision === "allow") {
    return <>{children}</>;
  }

  return (
    <PublicShell session={session}>
      <div
        style={{
          maxWidth: "720px",
          margin: "0 auto",
          padding: "var(--space-2xl) var(--space-base)",
          display: "flex",
          flexDirection: "column",
          gap: "var(--space-lg)",
        }}
      >
        {decision === "loading" && (
          <EmptyState
            eyebrow="Session Verification"
            title="Checking access permissions"
            description="Verifying your current session before displaying protected workspace routes."
            actions={<LoadingSpinner label="Checking session state..." />}
          />
        )}

        {decision === "invalid_org" && (
          <ErrorState
            eyebrow="Staff Workspace • Scope Error"
            title="Invalid organization context"
            description="Staff archive routes require an explicit valid organization UUID in the URL and verified server assignment."
            actions={
              <Link to="/" className="type-label-lg">
                Return to public home
              </Link>
            }
          />
        )}

        {decision === "unauthenticated" && (
          <EmptyState
            eyebrow="Sign In Required"
            title="Sign in to open this workspace"
            icon="lock"
            description="This route is restricted to signed-in users with verified session permissions. Full sign-in and account capabilities arrive in Phase 5.4."
            actions={
              <>
                <Link
                  to={`/sign-in?next=${encodeURIComponent(location.pathname)}`}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    minHeight: "44px",
                    padding: "var(--space-sm) var(--space-lg)",
                    borderRadius: "var(--radius-sm)",
                    backgroundColor: "var(--color-primary)",
                    color: "var(--color-on-primary)",
                    textDecoration: "none",
                  }}
                  className="type-label-lg"
                >
                  Continue to Sign In
                </Link>
                <Link
                  to="/"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    minHeight: "44px",
                    padding: "var(--space-sm) var(--space-lg)",
                  }}
                  className="type-label-lg"
                >
                  Return home
                </Link>
              </>
            }
          />
        )}

        {decision === "forbidden" && (
          <>
            <ErrorState
              eyebrow="403 • Access Restricted"
              title="Workspace permission not confirmed"
              description="Your session could not be authorized for this workspace. Until Phase 5.4 connects verified current-user and organization capability APIs, protected routes fail closed."
              actions={
                <Link
                  to="/"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    minHeight: "44px",
                    padding: "var(--space-sm) var(--space-lg)",
                    borderRadius: "var(--radius-sm)",
                    backgroundColor: "var(--color-primary)",
                    color: "var(--color-on-primary)",
                    textDecoration: "none",
                  }}
                  className="type-label-lg"
                >
                  Return to public home
                </Link>
              }
            />
            <Alert tone="info" title="Security boundary note">
              Basic health probes indicate backend connectivity only—never staff membership or tenant assignment.
            </Alert>
          </>
        )}
      </div>
    </PublicShell>
  );
}
