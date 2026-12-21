import { BRAND } from "../tokens/designTokens";

export type MembershipRole = "owner" | "staff" | "org_admin";

export interface OrganizationCapability {
  publicId: string;
  name: string;
  role: "staff" | "org_admin";
}

export interface SessionCapabilities {
  canUseOwnerWorkspace: boolean;
  organizations: readonly OrganizationCapability[];
}

export interface AuthenticatedIdentity {
  displayName: string;
}

export type SessionState =
  | { status: "unknown" }
  | { status: "guest"; backendAvailable: boolean }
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
  | "invalid_org";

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

  if (session.status === "guest" || session.status === "unavailable") {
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
      (org) => org.publicId.toLowerCase() === normalizedOrg,
    );
    return hasMembership ? "allow" : "forbidden";
  }

  return "forbidden";
}

export interface HealthProbeResult {
  backendAvailable: boolean;
  signedIn: boolean;
  databaseReady: boolean;
}

/**
 * Probes /api/health/ safely without throwing or blocking public landing renders.
 * Never grants role or staff capabilities on its own.
 */
export async function probeHealthSession(
  signal?: AbortSignal,
): Promise<SessionState> {
  try {
    const res = await fetch("/api/health/", {
      cache: "no-store",
      credentials: "same-origin",
      signal,
    });
    if (!res.ok) {
      return {
        status: "unavailable",
        reason: `Health check returned HTTP ${res.status}`,
      };
    }
    const payload = (await res.json()) as {
      database?: unknown;
      signed_in?: unknown;
    };
    const backendAvailable = payload.database === "ready";
    if (!backendAvailable) {
      return {
        status: "unavailable",
        reason: "Database readiness check did not pass.",
      };
    }
    if (payload.signed_in === true) {
      return {
        status: "authenticated_unresolved",
        backendAvailable: true,
        source: "health",
      };
    }
    return { status: "guest", backendAvailable: true };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      return { status: "unknown" };
    }
    return {
      status: "unavailable",
      reason: "Backend API is currently unreachable.",
    };
  }
}

export function formatDocumentTitle(pageTitle: string): string {
  return pageTitle ? `${pageTitle} — ${BRAND.wordmark}` : BRAND.fullName;
}
