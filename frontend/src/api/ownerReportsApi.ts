import { isValidUuid } from "../auth/sessionContract";

export type LostReportStatus = "draft" | "open" | "resolved" | "withdrawn" | "expired";
export type LostReportTransitionAction = "open" | "withdraw" | "resolve";

export interface CategoryItem {
  publicId: string;
  nameEn: string;
  nameMl: string;
}

export interface LostLocationOption {
  publicId: string;
  label: string;
  organization: string;
}

export interface LostReportLocationLink {
  publicId: string;
  locationHint: string;
}

export interface LostReport {
  publicId: string;
  status: LostReportStatus;
  descriptionEn: string;
  descriptionMl: string;
  createdAt: string;
  category: string;
  lostFrom: string | null;
  lostUntil: string | null;
  locations: LostReportLocationLink[];
}

export interface LostReportImage {
  publicId: string;
  position: number;
  visibility: "private" | "public";
  originalUrl: string;
}

export interface OwnerClaimSummary {
  publicId: string;
  status: string;
  createdAt: string;
  updatedAt: string;
  foundItem: string;
  lostReport: string | null;
}

export interface OwnerPickupSummary {
  publicId: string;
  status: string;
  scheduledFor: string | null;
  completedAt: string | null;
  claim: string;
  location: string;
}

export interface PageResult<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface LostReportWritePayload {
  category: string;
  descriptionEn: string;
  descriptionMl: string;
  lostFrom: string | null;
  lostUntil: string | null;
}

const REPORT_STATUSES = new Set<LostReportStatus>([
  "draft",
  "open",
  "resolved",
  "withdrawn",
  "expired",
]);

const KNOWN_ERROR_FIELDS = new Set([
  "category",
  "description_en",
  "description_ml",
  "lost_from",
  "lost_until",
  "location",
  "locations",
  "location_hint",
  "source",
  "position",
  "action",
  "custody_location",
  "found_location",
  "found_location_hint",
  "found_on",
  "received_at",
  "serial_number",
  "verification_notes",
  "revision",
  "reviewed",
  "sensitive",
  "reason",
  "preview_token",
  "found_item",
  "lost_report",
  "statement",
  "notes",
  "risk_level",
  "destination",
  "scheduled_for",
  "clear_approval",
  "recipient_confirmed",
  "acknowledged",
  "observed_risk",
  "resolve_linked_report",
]);

export class OwnerApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public fields: Record<string, string> = {},
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "OwnerApiError";
  }
}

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

function parsePage<T>(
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

export function parseCategory(raw: unknown): CategoryItem {
  const obj = asRecord(raw);
  return {
    publicId: asUuid(obj.public_id),
    nameEn: asString(obj.name_en),
    nameMl: typeof obj.name_ml === "string" ? obj.name_ml : "",
  };
}

export function parseLostLocation(raw: unknown): LostLocationOption {
  const obj = asRecord(raw);
  return {
    publicId: asUuid(obj.public_id),
    label: asString(obj.label),
    organization: asString(obj.organization),
  };
}

export function parseLostReport(raw: unknown): LostReport {
  const obj = asRecord(raw);
  const status = asString(obj.status) as LostReportStatus;
  if (!REPORT_STATUSES.has(status)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid lost report status.");
  }
  if (!Array.isArray(obj.locations)) {
    throw new OwnerApiError(0, "invalid_response", "Invalid lost report locations.");
  }
  const locations = obj.locations.map((entry) => {
    const link = asRecord(entry);
    return {
      publicId: asUuid(link.public_id),
      locationHint: typeof link.location_hint === "string" ? link.location_hint : "",
    };
  });
  return {
    publicId: asUuid(obj.public_id),
    status,
    descriptionEn: typeof obj.description_en === "string" ? obj.description_en : "",
    descriptionMl: typeof obj.description_ml === "string" ? obj.description_ml : "",
    createdAt: asString(obj.created_at),
    category: asUuid(obj.category),
    lostFrom: asNullableString(obj.lost_from),
    lostUntil: asNullableString(obj.lost_until),
    locations,
  };
}

export function parseLostReportImage(raw: unknown): LostReportImage {
  const obj = asRecord(raw);
  const publicId = asUuid(obj.public_id);
  const visibility = obj.visibility === "public" ? "public" : "private";
  const originalUrl =
    typeof obj.original === "string" && obj.original.startsWith("/item-images/lost/")
      ? obj.original
      : `/item-images/lost/${publicId}/original/`;
  return {
    publicId,
    position: asNumber(obj.position),
    visibility,
    originalUrl,
  };
}

export function parseOwnerClaimSummary(raw: unknown): OwnerClaimSummary {
  const obj = asRecord(raw);
  return {
    publicId: asUuid(obj.public_id),
    status: asString(obj.status),
    createdAt: asString(obj.created_at),
    updatedAt: asString(obj.updated_at),
    foundItem: asUuid(obj.found_item),
    lostReport: obj.lost_report === null || obj.lost_report === undefined ? null : asUuid(obj.lost_report),
  };
}

export function parseOwnerPickupSummary(raw: unknown): OwnerPickupSummary {
  const obj = asRecord(raw);
  return {
    publicId: asUuid(obj.public_id),
    status: asString(obj.status),
    scheduledFor: asNullableString(obj.scheduled_for),
    completedAt: asNullableString(obj.completed_at),
    claim: asUuid(obj.claim),
    location: asUuid(obj.location),
  };
}

function extractMessage(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    return value.filter((item): item is string => typeof item === "string").join(" ");
  }
  return "";
}

function parseErrorResponse(response: Response, data: unknown): OwnerApiError {
  const body = data && typeof data === "object" && !Array.isArray(data)
    ? (data as Record<string, unknown>)
    : {};
  const fields: Record<string, string> = {};
  for (const [key, value] of Object.entries(body)) {
    if (KNOWN_ERROR_FIELDS.has(key)) {
      const msg = extractMessage(value);
      if (msg) fields[key] = msg;
    }
  }
  const retryHeader = response.headers.get("Retry-After");
  const retryAfter = retryHeader && /^[0-9]+$/.test(retryHeader) ? Number(retryHeader) : undefined;
  const detail = extractMessage(body.detail) || extractMessage(body.non_field_errors);
  const firstField = Object.values(fields)[0];

  let message = "The request could not be completed. Please try again.";
  if (response.status === 400) {
    message = detail || firstField || "Check the highlighted report details and try again.";
  } else if (response.status === 403) {
    message = "Your session or permission could not be verified. Sign in again and retry.";
  } else if (response.status === 404) {
    message = "The requested report or resource is unavailable.";
  } else if (response.status === 413) {
    message = detail || "The uploaded image exceeds the 8 MiB limit.";
  } else if (response.status === 415) {
    message = detail || "Only JPEG and PNG photographs are supported.";
  } else if (response.status === 429) {
    message = retryAfter
      ? `Too many requests. Wait ${retryAfter} seconds and try again.`
      : "Too many requests. Try again shortly.";
  } else if (response.status >= 500) {
    message = "The archive service is temporarily unavailable. Try again shortly.";
  }
  return new OwnerApiError(
    response.status,
    typeof body.code === "string" ? body.code : `http_${response.status}`,
    message,
    fields,
    retryAfter,
  );
}

async function acquireCsrfToken(signal?: AbortSignal): Promise<string> {
  let response: Response;
  try {
    response = await fetch("/api/v1/auth/csrf/", {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new OwnerApiError(0, "unavailable", "Unable to reach the archive service. Check your connection.");
  }
  if (!response.ok) {
    throw new OwnerApiError(response.status, "csrf_unavailable", "Unable to verify security token. Refresh and retry.");
  }
  const data = asRecord(await response.json());
  return asString(data.csrf_token);
}

export async function apiRequest(
  path: string,
  method: "GET" | "POST" | "PUT" | "DELETE",
  options: {
    body?: object | FormData;
    signal?: AbortSignal;
  } = {},
): Promise<unknown> {
  const { body, signal } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  let encodedBody: BodyInit | undefined;

  if (method !== "GET") {
    headers["X-CSRFToken"] = await acquireCsrfToken(signal);
    if (body instanceof FormData) {
      encodedBody = body;
    } else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      encodedBody = JSON.stringify(body);
    }
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      signal,
      ...(encodedBody !== undefined ? { body: encodedBody } : {}),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new OwnerApiError(0, "unavailable", "Unable to reach the archive service. Check your connection.");
  }

  let data: unknown;
  if (response.status !== 204) {
    try {
      data = await response.json();
    } catch {
      // Non-JSON error pages map safely through parseErrorResponse.
    }
  }
  if (!response.ok) {
    throw parseErrorResponse(response, data);
  }
  return data;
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

async function fetchAllPages<T>(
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
    const pageData = parsePage(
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

export async function listCategories(signal?: AbortSignal): Promise<CategoryItem[]> {
  const { items } = await fetchAllPages("/api/v1/categories/", parseCategory, signal, 3);
  return items;
}

export async function listLostLocations(signal?: AbortSignal): Promise<LostLocationOption[]> {
  const { items } = await fetchAllPages("/api/v1/locations/lost/", parseLostLocation, signal, 5);
  return items;
}

export async function listAllLostReports(signal?: AbortSignal): Promise<{
  items: LostReport[];
  totalCount: number;
  truncated: boolean;
}> {
  return fetchAllPages("/api/v1/owner/lost-reports/", parseLostReport, signal, 5);
}

export async function getLostReport(reportId: string, signal?: AbortSignal): Promise<LostReport> {
  if (!isValidUuid(reportId)) {
    throw new OwnerApiError(404, "not_found", "The requested lost report could not be found.");
  }
  return parseLostReport(
    await apiRequest(`/api/v1/owner/lost-reports/${reportId}/`, "GET", { signal }),
  );
}

export async function createLostReport(
  payload: LostReportWritePayload,
  signal?: AbortSignal,
): Promise<LostReport> {
  return parseLostReport(
    await apiRequest("/api/v1/owner/lost-reports/", "POST", {
      signal,
      body: {
        category: payload.category,
        description_en: payload.descriptionEn,
        description_ml: payload.descriptionMl,
        lost_from: payload.lostFrom,
        lost_until: payload.lostUntil,
      },
    }),
  );
}

export async function updateLostReport(
  reportId: string,
  payload: LostReportWritePayload,
  signal?: AbortSignal,
): Promise<LostReport> {
  return parseLostReport(
    await apiRequest(`/api/v1/owner/lost-reports/${reportId}/`, "PUT", {
      signal,
      body: {
        category: payload.category,
        description_en: payload.descriptionEn,
        description_ml: payload.descriptionMl,
        lost_from: payload.lostFrom,
        lost_until: payload.lostUntil,
      },
    }),
  );
}

export async function putLostReportLocation(
  reportId: string,
  locationId: string,
  locationHint: string,
  signal?: AbortSignal,
): Promise<void> {
  await apiRequest(`/api/v1/owner/lost-reports/${reportId}/locations/${locationId}/`, "PUT", {
    signal,
    body: { location_hint: locationHint },
  });
}

export async function deleteLostReportLocation(
  reportId: string,
  locationId: string,
  signal?: AbortSignal,
): Promise<void> {
  await apiRequest(`/api/v1/owner/lost-reports/${reportId}/locations/${locationId}/`, "DELETE", {
    signal,
  });
}

export async function transitionLostReportState(
  reportId: string,
  action: LostReportTransitionAction,
  signal?: AbortSignal,
): Promise<LostReport> {
  return parseLostReport(
    await apiRequest(`/api/v1/owner/lost-reports/${reportId}/state/`, "POST", {
      signal,
      body: { action },
    }),
  );
}

export async function listLostReportImages(
  reportId: string,
  signal?: AbortSignal,
): Promise<LostReportImage[]> {
  if (!isValidUuid(reportId)) return [];
  const { items } = await fetchAllPages(
    `/api/v1/owner/lost-reports/${reportId}/images/`,
    parseLostReportImage,
    signal,
    3,
  );
  return items;
}

export async function uploadLostReportImage(
  reportId: string,
  source: File,
  position?: number,
  signal?: AbortSignal,
): Promise<LostReportImage> {
  const form = new FormData();
  form.append("source", source);
  if (position !== undefined) {
    form.append("position", String(position));
  }
  return parseLostReportImage(
    await apiRequest(`/api/v1/owner/lost-reports/${reportId}/images/`, "POST", {
      signal,
      body: form,
    }),
  );
}

export async function deleteLostReportImage(
  reportId: string,
  imageId: string,
  signal?: AbortSignal,
): Promise<void> {
  await apiRequest(`/api/v1/owner/lost-reports/${reportId}/images/${imageId}/`, "DELETE", {
    signal,
  });
}

export async function listOwnerClaims(signal?: AbortSignal): Promise<{
  items: OwnerClaimSummary[];
  totalCount: number;
}> {
  const { items, totalCount } = await fetchAllPages(
    "/api/v1/owner/claims/",
    parseOwnerClaimSummary,
    signal,
    3,
  );
  return { items, totalCount };
}

export async function listOwnerPickups(signal?: AbortSignal): Promise<{
  items: OwnerPickupSummary[];
  totalCount: number;
}> {
  const { items, totalCount } = await fetchAllPages(
    "/api/v1/owner/pickups/",
    parseOwnerPickupSummary,
    signal,
    3,
  );
  return { items, totalCount };
}

export interface SaveReportStepCallbacks {
  onReportSaved?: (report: LostReport) => void;
  onImageUploaded?: (image: LostReportImage, uploadedFile: File) => void;
}

export interface SaveReportInput {
  existingReport: LostReport | null;
  targetIntent: "draft" | "open";
  fields: LostReportWritePayload;
  desiredLocations: LostReportLocationLink[];
  pendingFiles: File[];
  signal?: AbortSignal;
  callbacks?: SaveReportStepCallbacks;
}

/**
 * Multi-step draft-safe report workflow:
 * 1. Creates draft once (or updates existing report without creating duplicates).
 * 2. Syncs locations by PUTting new/updated links before DELETEing removed ones so open reports retain >=1 eligible site.
 * 3. Uploads queued reference photographs one by one, removing each uploaded file via callback so retries never duplicate.
 * 4. Opens the draft when targetIntent === "open".
 */
export async function saveOrSubmitLostReport({
  existingReport,
  targetIntent,
  fields,
  desiredLocations,
  pendingFiles,
  signal,
  callbacks,
}: SaveReportInput): Promise<LostReport> {
  let activeReport = existingReport;

  if (!activeReport) {
    activeReport = await createLostReport(fields, signal);
    callbacks?.onReportSaved?.(activeReport);
  } else {
    // Sync added/updated locations before PUT if report is already open and may be missing a desired link.
    const existingIds = new Set(activeReport.locations.map((loc) => loc.publicId));
    for (const desired of desiredLocations) {
      const current = activeReport.locations.find((item) => item.publicId === desired.publicId);
      if (!current || current.locationHint !== desired.locationHint) {
        await putLostReportLocation(activeReport.publicId, desired.publicId, desired.locationHint, signal);
      }
    }
    const desiredIds = new Set(desiredLocations.map((loc) => loc.publicId));
    for (const currentId of existingIds) {
      if (!desiredIds.has(currentId)) {
        await deleteLostReportLocation(activeReport.publicId, currentId, signal);
      }
    }
    activeReport = await updateLostReport(activeReport.publicId, fields, signal);
    callbacks?.onReportSaved?.(activeReport);
  }

  // On fresh draft creation, apply desired locations immediately after POST.
  if (!existingReport && desiredLocations.length > 0) {
    for (const desired of desiredLocations) {
      await putLostReportLocation(activeReport.publicId, desired.publicId, desired.locationHint, signal);
    }
    activeReport = await getLostReport(activeReport.publicId, signal);
    callbacks?.onReportSaved?.(activeReport);
  }

  for (const file of pendingFiles) {
    const uploaded = await uploadLostReportImage(activeReport.publicId, file, undefined, signal);
    callbacks?.onImageUploaded?.(uploaded, file);
  }

  if (targetIntent === "open" && activeReport.status === "draft") {
    activeReport = await transitionLostReportState(activeReport.publicId, "open", signal);
  } else {
    activeReport = await getLostReport(activeReport.publicId, signal);
  }
  callbacks?.onReportSaved?.(activeReport);
  return activeReport;
}
