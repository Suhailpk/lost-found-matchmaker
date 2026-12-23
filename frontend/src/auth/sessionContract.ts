import { BRAND } from "../tokens/designTokens";

export type MembershipRole = "owner" | "staff" | "org_admin";

export interface OrganizationCapability {
  publicId: string;
  name: string;
  role: "staff" | "org_admin";
  canUseStaffWorkspace: boolean;
  canManageOrganization: boolean;
}

export interface SessionCapabilities {
  canUseOwnerWorkspace: boolean;
  organizations: readonly OrganizationCapability[];
}

export interface AuthenticatedIdentity {
  username: string;
  email: string;
  firstName: string;
  lastName: string;
  displayName: string;
}

export type SessionState =
  | { status: "unknown" }
  | { status: "guest"; backendAvailable: boolean; signedOut?: boolean }
  | { status: "expired" }
  | { status: "authenticated_unresolved"; backendAvailable: boolean; source: "health" }
  | {
      status: "authenticated";
      user: AuthenticatedIdentity;
      capabilities: SessionCapabilities;
    }
  | { status: "unavailable"; reason: string };

export type RouteAccessLevel = "public" | "guest_or_auth" | "owner" | "staff";

export type RouteGuardDecision =
  | "allow"
  | "loading"
  | "unauthenticated"
  | "forbidden"
  | "invalid_org"
  | "unavailable";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function isValidUuid(value: string | undefined): value is string {
  return Boolean(value && UUID_RE.test(value));
}

/**
 * Evaluates whether a route may render given the resolved session state.
 * Fails closed whenever session is unknown, backend is unreachable,
 * capabilities are unresolved (/api/health/ alone), or org UUID/membership is invalid.
 */
export function evaluateRouteAccess({
  access,
  session,
  orgId,
}: {
  access: RouteAccessLevel;
  session: SessionState;
  orgId?: string;
}): RouteGuardDecision {
  if (access === "public" || access === "guest_or_auth") {
    return "allow";
  }

  if (access === "staff" && !isValidUuid(orgId)) {
    return "invalid_org";
  }

  if (session.status === "unknown") {
    return "loading";
  }

  if (session.status === "unavailable") return "unavailable";

  if (session.status === "guest" || session.status === "expired") {
    return "unauthenticated";
  }

  if (session.status === "authenticated_unresolved") {
    // /api/health/ { signed_in: true } does not prove role, active status, or org assignment.
    return "forbidden";
  }

  if (access === "owner") {
    return session.capabilities.canUseOwnerWorkspace ? "allow" : "forbidden";
  }

  if (access === "staff") {
    const normalizedOrg = orgId!.toLowerCase();
    const hasMembership = session.capabilities.organizations.some(
      (org) => org.publicId.toLowerCase() === normalizedOrg && org.canUseStaffWorkspace,
    );
    return hasMembership ? "allow" : "forbidden";
  }

  return "forbidden";
}

export function formatDocumentTitle(pageTitle: string): string {
  return pageTitle ? `${pageTitle} — ${BRAND.wordmark}` : BRAND.fullName;
}
