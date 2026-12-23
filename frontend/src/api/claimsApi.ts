import { isValidUuid } from "../auth/sessionContract";
import { apiRequest, OwnerApiError, type PageResult } from "./ownerReportsApi";

export const CLAIMS_PAGE_SIZE = 25;
export const MAX_CLAIM_STATEMENT_CHARS = 4000;
export const MAX_VERIFICATION_NOTES_CHARS = 4000;
const MAX_ATTACHMENT_PREVIEW_BYTES = 16 * 1024 * 1024;

export type ClaimStatus =
  | "submitted"
  | "under_review"
  | "approved"
  | "rejected"
  | "withdrawn"
  | "expired"
  | "cancelled"
  | "fulfilled";

export type VerificationRisk = "ordinary" | "elevated";

export type VerificationDecision =
  | "evidence_requested"
  | "independent_verified"
  | "verified"
  | "failed"
  | "revoked";

export type StaffVerificationOperation =
  | "start"
  | "escalate"
  | "request-evidence"
  | "verify-independently"
  | "approve"
  | "reject"
  | "revoke";

export interface OwnerClaim {
  publicId: string;
  foundItem: string;
  lostReport: string | null;
  status: ClaimStatus;
  createdAt: string;
  updatedAt: string;
}

export interface StaffClaim {
  publicId: string;
  foundItem: string;
  status: ClaimStatus;
  createdAt: string;
  updatedAt: string;
}

export interface ClaimEvidenceItem {
  publicId: string;
  statement: string;
  hasAttachment: boolean;
  createdAt: string;
}

export interface OwnerEvidenceRequestMarker {
  createdAt: string;
}

export interface VerificationLogEntry {
  decision: VerificationDecision;
  riskLevel: VerificationRisk;
  notes: string;
  createdAt: string;
}

export interface VerificationCommandReceipt {
  kind: "log" | "claim";
  log?: {
    decision: VerificationDecision;
    riskLevel: VerificationRisk;
    createdAt: string;
  };
  claim?: StaffClaim;
}

export interface ProtectedAttachmentResult {
  blob: Blob;
  mimeType: "image/jpeg" | "image/png";
  byteLength: number;
}

export const ACTIVE_CLAIM_STATUSES = new Set<ClaimStatus>([
  "submitted",
  "under_review",
  "approved",
]);

export const EVIDENCE_EDITABLE_CLAIM_STATUSES = new Set<ClaimStatus>([
  "submitted",
  "under_review",
]);

const CLAIM_STATUS_SET = new Set<ClaimStatus>([
  "submitted",
  "under_review",
  "approved",
  "rejected",
  "withdrawn",
  "expired",
  "cancelled",
  "fulfilled",
]);

const VERIFICATION_RISK_SET = new Set<VerificationRisk>(["ordinary", "elevated"]);

const VERIFICATION_DECISION_SET = new Set<VerificationDecision>([
  "evidence_requested",
  "independent_verified",
  "verified",
  "failed",
  "revoked",
]);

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

function asBoolean(value: unknown): boolean {
  if (typeof value !== "boolean") {
    throw new OwnerApiError(0, "invalid_response", "Invalid server response.");
  }
  return value;
}

function parseClaimsPage<T>(
  data: unknown,
  parseItem: (raw: unknown) => T,
): PageResult<T> {
  const root = asRecord(data);
  if (!Array.isArray(root.results)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid paginated server response.");
  }
  return {
    count: asNumber(root.count),
    next: asNullableString(root.next),
    previous: asNullableString(root.previous),
    results: root.results.map(parseItem),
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

async function fetchBoundedPages<T>(
  basePath: string,
  parseItem: (raw: unknown) => T,
  signal?: AbortSignal,
  maxPages = 5,
): Promise<{ items: T[]; totalCount: number; truncated: boolean }> {
  const limit = 100;
  let offset = 0;
  let pageNum = 0;
  let totalCount = 0;
  const items: T[] = [];

  while (pageNum < maxPages) {
    const sep = basePath.includes("?") ? "&" : "?";
    const pageData = parseClaimsPage(
      await apiRequest(`${basePath}${sep}limit=${limit}&offset=${offset}`, "GET", { signal }),
      parseItem,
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

export function parseStaffClaim(raw: unknown): StaffClaim {
  const obj = asRecord(raw);
  const status = asString(obj.status) as ClaimStatus;
  if (!CLAIM_STATUS_SET.has(status)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid claim status returned by server.");
  }
  return {
    publicId: asUuid(obj.public_id),
    foundItem: asUuid(obj.found_item),
    status,
    createdAt: asString(obj.created_at),
    updatedAt: asString(obj.updated_at),
  };
}

export function parseOwnerClaim(raw: unknown): OwnerClaim {
  const base = parseStaffClaim(raw);
  const obj = asRecord(raw);
  const rawReport = obj.lost_report;
  return {
    ...base,
    lostReport: rawReport === null || rawReport === undefined ? null : asUuid(rawReport),
  };
}

export function parseClaimEvidence(raw: unknown): ClaimEvidenceItem {
  const obj = asRecord(raw);
  return {
    publicId: asUuid(obj.public_id),
    statement: typeof obj.statement === "string" ? obj.statement : "",
    hasAttachment: asBoolean(obj.has_attachment),
    createdAt: asString(obj.created_at),
  };
}

export function parseOwnerEvidenceRequestMarker(raw: unknown): OwnerEvidenceRequestMarker {
  const obj = asRecord(raw);
  return {
    createdAt: asString(obj.created_at),
  };
}

export function parseVerificationLogEntry(raw: unknown): VerificationLogEntry {
  const obj = asRecord(raw);
  const decision = asString(obj.decision) as VerificationDecision;
  const riskLevel = asString(obj.risk_level) as VerificationRisk;
  if (!VERIFICATION_DECISION_SET.has(decision)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid verification decision returned by server.");
  }
  if (!VERIFICATION_RISK_SET.has(riskLevel)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid verification risk returned by server.");
  }
  return {
    decision,
    riskLevel,
    notes: typeof obj.notes === "string" ? obj.notes : "",
    createdAt: asString(obj.created_at),
  };
}

function assertUuid(id: string, entityLabel: string): void {
  if (!isValidUuid(id)) {
    throw new OwnerApiError(404, "not_found", `The requested ${entityLabel} could not be found.`);
  }
}

export function detectImageMimeType(bytes: Uint8Array): "image/jpeg" | "image/png" | null {
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return "image/jpeg";
  }
  if (
    bytes.length >= 8 &&
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a
  ) {
    return "image/png";
  }
  return null;
}

export function ownerClaimAttachmentUrl(claimId: string, evidenceId: string): string {
  assertUuid(claimId, "ownership claim");
  assertUuid(evidenceId, "evidence item");
  return `/api/v1/owner/claims/${claimId}/evidence/${evidenceId}/attachment/`;
}

export function staffClaimAttachmentUrl(
  orgId: string,
  claimId: string,
  evidenceId: string,
): string {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  assertUuid(evidenceId, "evidence item");
  return `/api/v1/staff/${orgId}/claims/${claimId}/evidence/${evidenceId}/attachment/`;
}

export async function fetchProtectedAttachmentBlob(
  url: string,
  signal?: AbortSignal,
): Promise<ProtectedAttachmentResult> {
  if (
    !/^\/api\/v1\/(owner\/claims\/[0-9a-f-]+\/evidence\/[0-9a-f-]+\/attachment|staff\/[0-9a-f-]+\/claims\/[0-9a-f-]+\/evidence\/[0-9a-f-]+\/attachment)\/$/i.test(
      url,
    )
  ) {
    throw new OwnerApiError(400, "invalid_request", "Invalid private attachment URL.");
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
  } catch (err) {
    if (signal?.aborted) throw err;
    throw new OwnerApiError(0, "unavailable", "Unable to reach the archive service to fetch this attachment.");
  }

  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      throw new OwnerApiError(
        response.status,
        "permission_denied",
        "You are not authorized to inspect this private attachment.",
      );
    }
    if (response.status === 404) {
      throw new OwnerApiError(
        404,
        "not_found",
        "The private attachment is no longer available.",
      );
    }
    throw new OwnerApiError(
      response.status,
      "attachment_error",
      "Unable to retrieve the private evidence attachment.",
    );
  }

  const buffer = await response.arrayBuffer();
  if (buffer.byteLength === 0 || buffer.byteLength > MAX_ATTACHMENT_PREVIEW_BYTES) {
    throw new OwnerApiError(
      0,
      "invalid_attachment",
      "The private attachment size is invalid for safe preview.",
    );
  }
  const bytes = new Uint8Array(buffer);
  const mimeType = detectImageMimeType(bytes);
  if (!mimeType) {
    throw new OwnerApiError(
      0,
      "invalid_attachment",
      "Unsupported binary attachment format. Only JPEG and PNG attachments can be previewed.",
    );
  }
  return {
    blob: new Blob([buffer], { type: mimeType }),
    mimeType,
    byteLength: buffer.byteLength,
  };
}

// ---------------------------------------------------------------------------
// Owner Claim APIs
// ---------------------------------------------------------------------------

export async function listOwnerClaimsPage(
  offset = 0,
  limit = CLAIMS_PAGE_SIZE,
  signal?: AbortSignal,
): Promise<PageResult<OwnerClaim>> {
  return parseClaimsPage(
    await apiRequest(`/api/v1/owner/claims/?limit=${limit}&offset=${offset}`, "GET", { signal }),
    parseOwnerClaim,
  );
}

export async function listAllOwnerClaims(signal?: AbortSignal): Promise<{
  items: OwnerClaim[];
  totalCount: number;
  truncated: boolean;
}> {
  return fetchBoundedPages("/api/v1/owner/claims/", parseOwnerClaim, signal, 5);
}

export async function getOwnerClaim(claimId: string, signal?: AbortSignal): Promise<OwnerClaim> {
  assertUuid(claimId, "ownership claim");
  return parseOwnerClaim(await apiRequest(`/api/v1/owner/claims/${claimId}/`, "GET", { signal }));
}

export async function createOwnerClaim(
  foundItemId: string,
  lostReportId: string | null = null,
  signal?: AbortSignal,
): Promise<OwnerClaim> {
  assertUuid(foundItemId, "found item");
  if (lostReportId !== null) {
    assertUuid(lostReportId, "lost report");
  }
  return parseOwnerClaim(
    await apiRequest("/api/v1/owner/claims/", "POST", {
      signal,
      body: {
        found_item: foundItemId,
        lost_report: lostReportId,
      },
    }),
  );
}

export async function withdrawOwnerClaim(claimId: string, signal?: AbortSignal): Promise<OwnerClaim> {
  assertUuid(claimId, "ownership claim");
  return parseOwnerClaim(
    await apiRequest(`/api/v1/owner/claims/${claimId}/withdraw/`, "POST", {
      signal,
      body: {},
    }),
  );
}

export async function listOwnerClaimEvidence(
  claimId: string,
  signal?: AbortSignal,
): Promise<ClaimEvidenceItem[]> {
  assertUuid(claimId, "ownership claim");
  const { items } = await fetchBoundedPages(
    `/api/v1/owner/claims/${claimId}/evidence/`,
    parseClaimEvidence,
    signal,
    3,
  );
  return items;
}

export async function addOwnerClaimEvidence(
  claimId: string,
  payload: { statement: string; source?: File | null },
  signal?: AbortSignal,
): Promise<ClaimEvidenceItem> {
  assertUuid(claimId, "ownership claim");
  const trimmed = payload.statement.trim();
  let body: object | FormData;
  if (payload.source) {
    const form = new FormData();
    form.append("statement", trimmed);
    form.append("source", payload.source);
    body = form;
  } else {
    body = { statement: trimmed };
  }
  return parseClaimEvidence(
    await apiRequest(`/api/v1/owner/claims/${claimId}/evidence/`, "POST", {
      signal,
      body,
    }),
  );
}

export async function listOwnerEvidenceRequests(
  claimId: string,
  signal?: AbortSignal,
): Promise<OwnerEvidenceRequestMarker[]> {
  assertUuid(claimId, "ownership claim");
  const { items } = await fetchBoundedPages(
    `/api/v1/owner/claims/${claimId}/requests/`,
    parseOwnerEvidenceRequestMarker,
    signal,
    3,
  );
  return items;
}

// ---------------------------------------------------------------------------
// Staff Claims & Verification APIs
// ---------------------------------------------------------------------------

export async function listStaffClaimsPage(
  orgId: string,
  offset = 0,
  limit = CLAIMS_PAGE_SIZE,
  signal?: AbortSignal,
): Promise<PageResult<StaffClaim>> {
  assertUuid(orgId, "organization");
  return parseClaimsPage(
    await apiRequest(`/api/v1/staff/${orgId}/claims/?limit=${limit}&offset=${offset}`, "GET", {
      signal,
    }),
    parseStaffClaim,
  );
}

export async function listAllStaffClaims(
  orgId: string,
  signal?: AbortSignal,
): Promise<{
  items: StaffClaim[];
  totalCount: number;
  truncated: boolean;
}> {
  assertUuid(orgId, "organization");
  return fetchBoundedPages(`/api/v1/staff/${orgId}/claims/`, parseStaffClaim, signal, 5);
}

export async function getStaffClaim(
  orgId: string,
  claimId: string,
  signal?: AbortSignal,
): Promise<StaffClaim> {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  return parseStaffClaim(
    await apiRequest(`/api/v1/staff/${orgId}/claims/${claimId}/`, "GET", { signal }),
  );
}

export async function listStaffClaimEvidence(
  orgId: string,
  claimId: string,
  signal?: AbortSignal,
): Promise<ClaimEvidenceItem[]> {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  const { items } = await fetchBoundedPages(
    `/api/v1/staff/${orgId}/claims/${claimId}/evidence/`,
    parseClaimEvidence,
    signal,
    3,
  );
  return items;
}

export async function listStaffVerificationLogs(
  orgId: string,
  claimId: string,
  signal?: AbortSignal,
): Promise<VerificationLogEntry[]> {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  const { items } = await fetchBoundedPages(
    `/api/v1/staff/${orgId}/claims/${claimId}/verification/`,
    parseVerificationLogEntry,
    signal,
    3,
  );
  return items;
}

export async function runStaffVerificationCommand(
  orgId: string,
  claimId: string,
  operation: StaffVerificationOperation,
  payload: { riskLevel?: VerificationRisk; notes?: string } = {},
  signal?: AbortSignal,
): Promise<VerificationCommandReceipt> {
  assertUuid(orgId, "organization");
  assertUuid(claimId, "ownership claim");
  let body: Record<string, unknown> = {};
  if (operation === "start") {
    body = { risk_level: payload.riskLevel ?? "ordinary" };
  } else if (operation === "escalate") {
    body = {};
  } else {
    body = { notes: (payload.notes ?? "").trim() };
  }

  const raw = await apiRequest(
    `/api/v1/staff/${orgId}/claims/${claimId}/verification/${operation}/`,
    "POST",
    { signal, body },
  );
  const rec = asRecord(raw);
  if (typeof rec.decision === "string") {
    const decision = rec.decision as VerificationDecision;
    const riskLevel = asString(rec.risk_level) as VerificationRisk;
    if (!VERIFICATION_DECISION_SET.has(decision) || !VERIFICATION_RISK_SET.has(riskLevel)) {
      throw new OwnerApiError(0, "invalid_response", "Invalid verification response.");
    }
    return {
      kind: "log",
      log: {
        decision,
        riskLevel,
        createdAt: asString(rec.created_at),
      },
    };
  }
  return {
    kind: "claim",
    claim: parseStaffClaim(raw),
  };
}
