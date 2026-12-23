import { isValidUuid } from "../auth/sessionContract";
import type { VerificationRisk } from "./claimsApi";
import { apiRequest, OwnerApiError, type PageResult } from "./ownerReportsApi";

export const PICKUPS_PAGE_SIZE = 25;
export const MAX_PICKUP_NOTES_CHARS = 4000;

export type PickupStatus = "scheduled" | "cancelled" | "completed";

export interface PickupRecord {
  publicId: string;
  status: PickupStatus;
  scheduledFor: string;
  completedAt: string | null;
  claim: string;
  location: string;
}

const PICKUP_STATUS_SET = new Set<PickupStatus>(["scheduled", "cancelled", "completed"]);

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid server response.");
  }
  return value as Record<string, unknown>;
}

function asString(value: unknown): string {
  if (typeof value !== "string") {
    throw new OwnerApiError(0, "invalid_response", "Invalid server response.");
  }
  return value;
}

function asNullableString(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  return asString(value);
}

function asUuid(value: unknown): string {
  const str = asString(value);
  if (!isValidUuid(str)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid server identifier.");
  }
  return str;
}

function asNumber(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid server response.");
  }
  return value;
}

function assertUuid(id: string, label: string): void {
  if (!isValidUuid(id)) {
    throw new OwnerApiError(404, "not_found", `The requested ${label} could not be found.`);
  }
}

export function parsePickupRecord(raw: unknown): PickupRecord {
  const obj = asRecord(raw);
  const status = asString(obj.status) as PickupStatus;
  if (!PICKUP_STATUS_SET.has(status)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid pickup status returned by server.");
  }
  return {
    publicId: asUuid(obj.public_id),
    status,
    scheduledFor: asString(obj.scheduled_for),
    completedAt: asNullableString(obj.completed_at),
    claim: asUuid(obj.claim),
    location: asUuid(obj.location),
  };
}

function parsePickupPage(raw: unknown): PageResult<PickupRecord> {
  const root = asRecord(raw);
  if (!Array.isArray(root.results)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid paginated pickup response.");
  }
  return {
    count: asNumber(root.count),
    next: asNullableString(root.next),
    previous: asNullableString(root.previous),
    results: root.results.map(parsePickupRecord),
  };
}

function nextOffsetFromUrl(nextUrl: string | null): number | null {
  if (!nextUrl) return null;
  try {
    const parsed = new URL(nextUrl, "http://127.0.0.1");
    const offset = parsed.searchParams.get("offset");
    if (offset && /^[0-9]+$/.test(offset)) return Number(offset);
  } catch {
    return null;
  }
  return null;
}

async function fetchBoundedPickups(
  basePath: string,
  signal?: AbortSignal,
  maxPages = 5,
): Promise<{ items: PickupRecord[]; totalCount: number; truncated: boolean }> {
  const limit = 100;
  let offset = 0;
  let pageNum = 0;
  let totalCount = 0;
  const items: PickupRecord[] = [];

  while (pageNum < maxPages) {
    const pageData = parsePickupPage(
      await apiRequest(`${basePath}?limit=${limit}&offset=${offset}`, "GET", { signal }),
    );
    totalCount = pageData.count;
    items.push(...pageData.results);
    pageNum += 1;
    const nextOffset = nextOffsetFromUrl(pageData.next);
    if (nextOffset === null || pageData.results.length === 0) {
      return { items, totalCount, truncated: false };
    }
    offset = nextOffset;
  }
  return { items, totalCount, truncated: items.length < totalCount };
}

async function findPickupInBoundedPages(
  basePath: string,
  handoverId: string,
  signal?: AbortSignal,
  maxPages = 5,
): Promise<{ pickup: PickupRecord | null; truncated: boolean }> {
  assertUuid(handoverId, "pickup appointment");
  const limit = 100;
  let offset = 0;
  let pageNum = 0;

  while (pageNum < maxPages) {
    const pageData = parsePickupPage(
      await apiRequest(`${basePath}?limit=${limit}&offset=${offset}`, "GET", { signal }),
    );
    const match = pageData.results.find(
      (row) => row.publicId.toLowerCase() === handoverId.toLowerCase(),
    );
    if (match) {
      return { pickup: match, truncated: false };
    }
    pageNum += 1;
    const nextOffset = nextOffsetFromUrl(pageData.next);
    if (nextOffset === null || pageData.results.length === 0) {
      return { pickup: null, truncated: false };
    }
    offset = nextOffset;
  }
  return { pickup: null, truncated: true };
}

// ---------------------------------------------------------------------------
// Owner Pickup APIs
// ---------------------------------------------------------------------------

export async function listOwnerPickupsPage(
  offset = 0,
  limit = PICKUPS_PAGE_SIZE,
  signal?: AbortSignal,
): Promise<PageResult<PickupRecord>> {
  return parsePickupPage(
    await apiRequest(`/api/v1/owner/pickups/?limit=${limit}&offset=${offset}`, "GET", { signal }),
  );
}

export async function listAllOwnerPickups(signal?: AbortSignal): Promise<{
  items: PickupRecord[];
  totalCount: number;
  truncated: boolean;
}> {
  return fetchBoundedPickups("/api/v1/owner/pickups/", signal, 5);
}

export async function findOwnerPickupById(
  handoverId: string,
  signal?: AbortSignal,
): Promise<{ pickup: PickupRecord | null; truncated: boolean }> {
  return findPickupInBoundedPages("/api/v1/owner/pickups/", handoverId, signal, 5);
}

// ---------------------------------------------------------------------------
// Staff Handover & Pickup APIs
// ---------------------------------------------------------------------------

export async function listStaffPickupsPage(
  orgId: string,
  offset = 0,
  limit = PICKUPS_PAGE_SIZE,
  signal?: AbortSignal,
): Promise<PageResult<PickupRecord>> {
  assertUuid(orgId, "organization");
  return parsePickupPage(
    await apiRequest(`/api/v1/staff/${orgId}/pickups/?limit=${limit}&offset=${offset}`, "GET", {
      signal,
    }),
  );
}

export async function listAllStaffPickups(
  orgId: string,
  signal?: AbortSignal,
): Promise<{
  items: PickupRecord[];
  totalCount: number;
  truncated: boolean;
}> {
  assertUuid(orgId, "organization");
  return fetchBoundedPickups(`/api/v1/staff/${orgId}/pickups/`, signal, 5);
}

export async function findStaffPickupById(
  orgId: string,
  handoverId: string,
  signal?: AbortSignal,
): Promise<{ pickup: PickupRecord | null; truncated: boolean }> {
  assertUuid(orgId, "organization");
  return findPickupInBoundedPages(`/api/v1/staff/${orgId}/pickups/`, handoverId, signal, 5);
}

export async function scheduleStaffPickup(
  orgId: string,
  claimId: string,
  scheduledFor: string | null,
  signal?: AbortSignal,
): Promise<PickupRecord> {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  return parsePickupRecord(
    await apiRequest(`/api/v1/staff/${orgId}/claims/${claimId}/schedule-pickup/`, "POST", {
      signal,
      body: {
        scheduled_for: scheduledFor,
      },
    }),
  );
}

export async function cancelStaffPickup(
  orgId: string,
  pickupId: string,
  options: { clearApproval: boolean; notes?: string },
  signal?: AbortSignal,
): Promise<PickupRecord> {
  assertUuid(orgId, "organization");
  assertUuid(pickupId, "pickup appointment");
  return parsePickupRecord(
    await apiRequest(`/api/v1/staff/${orgId}/pickups/${pickupId}/cancel/`, "POST", {
      signal,
      body: {
        clear_approval: Boolean(options.clearApproval),
        notes: (options.notes ?? "").trim(),
      },
    }),
  );
}

export async function completeStaffPickup(
  orgId: string,
  pickupId: string,
  options: {
    recipientConfirmed: boolean;
    acknowledged: boolean;
    observedRisk: VerificationRisk;
    resolveLinkedReport?: boolean;
  },
  signal?: AbortSignal,
): Promise<PickupRecord> {
  assertUuid(orgId, "organization");
  assertUuid(pickupId, "pickup appointment");
  return parsePickupRecord(
    await apiRequest(`/api/v1/staff/${orgId}/pickups/${pickupId}/complete/`, "POST", {
      signal,
      body: {
        recipient_confirmed: Boolean(options.recipientConfirmed),
        acknowledged: Boolean(options.acknowledged),
        observed_risk: options.observedRisk,
        resolve_linked_report: Boolean(options.resolveLinkedReport),
      },
    }),
  );
}
