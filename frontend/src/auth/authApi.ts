import { isValidUuid, type AuthenticatedIdentity, type OrganizationCapability, type SessionCapabilities } from "./sessionContract";

export type VerifiedSession = { status: "authenticated"; user: AuthenticatedIdentity; capabilities: SessionCapabilities };
export interface Registration {
  username: string; email: string; first_name: string; last_name: string;
  password: string; confirm_password: string;
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid server response.");
  return value as Record<string, unknown>;
}
function string(value: unknown): string {
  if (typeof value !== "string") throw new Error("Invalid server response.");
  return value;
}
function boolean(value: unknown): boolean {
  if (typeof value !== "boolean") throw new Error("Invalid server response.");
  return value;
}

export function parseIdentity(data: unknown): VerifiedSession {
  const root = record(data);
  const user = record(root.user);
  const caps = record(root.capabilities);
  if (!Array.isArray(caps.organizations)) throw new Error("Invalid server capabilities.");
  const seen = new Set<string>();
  const organizations: OrganizationCapability[] = caps.organizations.map((raw: unknown) => {
    const org = record(raw);
    const publicId = string(org.public_id);
    const role = org.role;
    if (!isValidUuid(publicId) || seen.has(publicId.toLowerCase()) || (role !== "staff" && role !== "org_admin")) {
      throw new Error("Invalid organization capability.");
    }
    seen.add(publicId.toLowerCase());
    const canManageOrganization = boolean(org.can_manage_organization);
    if (canManageOrganization !== (role === "org_admin")) throw new Error("Invalid organization capability.");
    return { publicId, name: string(org.name), role, canUseStaffWorkspace: boolean(org.can_use_staff_workspace), canManageOrganization };
  });
  return {
    status: "authenticated",
    user: {
      username: string(user.username), email: string(user.email), firstName: string(user.first_name),
      lastName: string(user.last_name), displayName: string(user.display_name),
    },
    capabilities: { canUseOwnerWorkspace: boolean(caps.can_use_owner_workspace), organizations },
  };
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string,
              public fields: Record<string, string> = {}, public retryAfter?: number) {
    super(message);
  }
}

const allowedFields = new Set(["username", "email", "first_name", "last_name", "identifier", "password", "confirm_password", "current_password", "uid", "token"]);
function errorFrom(response: Response, data: unknown): ApiError {
  const body = data && typeof data === "object" && !Array.isArray(data) ? data as Record<string, unknown> : {};
  const fields: Record<string, string> = {};
  for (const [key, value] of Object.entries(body)) {
    if (allowedFields.has(key)) {
      const message = Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === "string").join(" ") : typeof value === "string" ? value : "";
      if (message) fields[key] = message;
    }
  }
  const retry = response.headers.get("Retry-After");
  const retryAfter = retry && /^[0-9]+$/.test(retry) ? Number(retry) : undefined;
  let message = "The request could not be completed. Please try again.";
  if (response.status === 400) {
    const detail = body.detail;
    message = (typeof detail === "string" ? detail : Array.isArray(detail) ? detail.filter((e): e is string => typeof e === "string").join(" ") : "") || "Check the fields and try again.";
  } else if (response.status === 403) message = "Your session or request permission could not be verified. Refresh and try again.";
  else if (response.status === 429) message = retryAfter ? `Too many attempts. Wait ${retryAfter} seconds and try again.` : "Too many attempts. Try again later.";
  else if (response.status >= 500) message = "The account service is temporarily unavailable.";
  return new ApiError(response.status, typeof body.code === "string" ? body.code : "", message, fields, retryAfter);
}

/** Same-origin session client. A fresh CSRF bootstrap on each write also
 * covers tokens rotated by another browser tab. No credentials are persisted. */
export class AuthApi {
  private csrfToken?: string;

  clear() { this.csrfToken = undefined; }

  private async request(path: string, method: string, body?: object, signal?: AbortSignal): Promise<unknown> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (method !== "GET") {
      // Always acquire a current masked token; never trust localStorage/cookie parsing.
      const tokenData = record(await this.request("csrf/", "GET", undefined, signal));
      this.csrfToken = string(tokenData.csrf_token);
      headers["X-CSRFToken"] = this.csrfToken;
      headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try {
      response = await fetch(`/api/v1/auth/${path}`, {
        method, headers, credentials: "same-origin", cache: "no-store", signal,
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new ApiError(0, "unavailable", "The account service is unreachable. Check your connection.");
    }
    let data: unknown;
    if (response.status !== 204) {
      try { data = await response.json(); } catch { /* error responses may be HTML */ }
    }
    if (!response.ok) {
      if (response.status === 403) this.clear();
      throw errorFrom(response, data);
    }
    return data;
  }

  async me(signal?: AbortSignal) { return parseIdentity(await this.request("me/", "GET", undefined, signal)); }
  async login(identifier: string, password: string, signal?: AbortSignal) {
    const data = record(await this.request("login/", "POST", { identifier, password }, signal));
    const identity = parseIdentity(data);
    this.csrfToken = string(data.csrf_token);
    return identity;
  }
  async register(data: Registration, signal?: AbortSignal) { await this.request("register/", "POST", data, signal); }
  async profile(first_name: string, last_name: string, signal?: AbortSignal) {
    return parseIdentity(await this.request("profile/", "PATCH", { first_name, last_name }, signal));
  }
  async changePassword(current_password: string, password: string, confirm_password: string, signal?: AbortSignal) {
    const data = record(await this.request("password/change/", "POST", { current_password, password, confirm_password }, signal));
    this.csrfToken = string(data.csrf_token);
  }
  async reset(email: string, signal?: AbortSignal) { await this.request("password/reset/", "POST", { email }, signal); }
  async confirm(uid: string, token: string, password: string, confirm_password: string, signal?: AbortSignal) {
    await this.request("password/reset/confirm/", "POST", { uid, token, password, confirm_password }, signal);
    this.clear();
  }
  async logout(signal?: AbortSignal) { await this.request("logout/", "POST", {}, signal); this.clear(); }
}
