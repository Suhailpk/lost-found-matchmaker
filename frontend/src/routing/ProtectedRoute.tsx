import type { ReactNode } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import {
  evaluateRouteAccess,
  type RouteAccessLevel,
  type SessionState,
} from "../auth/sessionContract";
import { Button, EmptyState, ErrorState, LoadingSpinner } from "../components";
import { PublicShell } from "../layouts/PublicShell";
import { useAuth } from "../auth/AuthContext";
import { safeReturnPath } from "../auth/safeRedirect";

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
  const { refresh } = useAuth();

  const decision = evaluateRouteAccess({ access, session, orgId });

  if (decision === "allow") return <>{children}</>;
  if (decision === "unauthenticated") {
    if (session.status === "guest" && session.signedOut) return <Navigate replace to="/" />;
    const next = safeReturnPath(location.pathname);
    const params = new URLSearchParams();
    if (next) params.set("next", next);
    if (session.status === "expired") params.set("expired", "1");
    return <Navigate replace to={`/sign-in?${params.toString()}`} />;
  }

  const recoveryActions = (
    <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-sm)", alignItems: "center" }}>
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
      {session.status === "authenticated" && session.capabilities.canUseOwnerWorkspace && (
        <Link
          to="/owner"
          style={{
            display: "inline-flex",
            alignItems: "center",
            minHeight: "44px",
            padding: "var(--space-sm) var(--space-base)",
            borderRadius: "var(--radius-sm)",
            border: "1px solid var(--color-outline)",
            color: "var(--color-on-surface)",
            textDecoration: "none",
          }}
          className="type-label-lg"
        >
          Open owner workspace
        </Link>
      )}
      {session.status === "authenticated" &&
        session.capabilities.organizations.some((org) => org.canUseStaffWorkspace) && (
          <Link
            to="/staff"
            style={{
              display: "inline-flex",
              alignItems: "center",
              minHeight: "44px",
              padding: "var(--space-sm) var(--space-base)",
              borderRadius: "var(--radius-sm)",
              border: "1px solid var(--color-outline)",
              color: "var(--color-on-surface)",
              textDecoration: "none",
            }}
            className="type-label-lg"
          >
            Choose archive desk
          </Link>
        )}
      {session.status === "authenticated" && (
        <Link to="/account" className="type-label-lg" style={{ padding: "var(--space-sm)" }}>
          Account &amp; memberships
        </Link>
      )}
    </div>
  );

  const matchedUnassignedAdmin =
    session.status === "authenticated" &&
    orgId !== undefined &&
    session.capabilities.organizations.some(
      (org) =>
        org.publicId.toLowerCase() === orgId.toLowerCase() &&
        org.canManageOrganization &&
        !org.canUseStaffWorkspace,
    );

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
            actions={recoveryActions}
          />
        )}

        {decision === "unavailable" && (
          <ErrorState
            title="Account service unavailable"
            description="We cannot verify workspace permissions while the backend is unreachable."
            actions={<Button onClick={() => void refresh()}>Retry session check</Button>}
          />
        )}

        {decision === "forbidden" && (
          <ErrorState
            eyebrow="403 • Access Restricted"
            title="Workspace permission not confirmed"
            description={
              matchedUnassignedAdmin
                ? "Your organization administrator membership does not yet have an active operational location assignment required for staff archive access. Privileged organization administration remains managed in Django Admin until a custom admin interface is approved."
                : "Your account does not have current permission for this workspace."
            }
            actions={recoveryActions}
          />
        )}
      </div>
    </PublicShell>
  );
}
