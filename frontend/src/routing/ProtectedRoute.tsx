import type { ReactNode } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import {
  evaluateRouteAccess,
  type RouteAccessLevel,
  type SessionState,
} from "../auth/sessionContract";
import { Button, EmptyState, ErrorState, LoadingSpinner } from "../components";
import { useI18n } from "../i18n";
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
  const { t } = useI18n();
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
        {t("guard.returnHome")}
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
          {t("guard.openOwner")}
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
            {t("guard.chooseDesk")}
          </Link>
        )}
      {session.status === "authenticated" && (
        <Link to="/account" className="type-label-lg" style={{ padding: "var(--space-sm)" }}>
          {t("guard.accountMemberships")}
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
            eyebrow={t("guard.checkingEyebrow")}
            title={t("guard.checkingTitle")}
            description={t("guard.checkingDesc")}
            actions={<LoadingSpinner label={t("guard.checkingSpinner")} />}
          />
        )}

        {decision === "invalid_org" && (
          <ErrorState
            eyebrow={t("guard.invalidOrgEyebrow")}
            title={t("guard.invalidOrgTitle")}
            description={t("guard.invalidOrgDesc")}
            actions={recoveryActions}
          />
        )}

        {decision === "unavailable" && (
          <ErrorState
            title={t("guard.unavailableTitle")}
            description={t("guard.unavailableDesc")}
            actions={<Button onClick={() => void refresh()}>{t("action.retry")}</Button>}
          />
        )}

        {decision === "forbidden" && (
          <ErrorState
            eyebrow={t("guard.forbiddenEyebrow")}
            title={t("guard.forbiddenTitle")}
            description={
              matchedUnassignedAdmin
                ? t("guard.forbiddenUnassignedAdmin")
                : t("guard.forbiddenDesc")
            }
            actions={recoveryActions}
          />
        )}
      </div>
    </PublicShell>
  );
}
