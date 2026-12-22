import { isValidUuid } from "../auth/sessionContract";
import { IMAGE_QUERY_CONSTRAINTS, QUERY_COPY } from "../tokens/designTokens";
import { isValidPublicPreviewUrl } from "./catalogApi";

export type MatchingMode = "text" | "image" | "combined";

export interface MatchingResultCategory {
  publicId: string;
  nameEn: string;
  nameMl: string;
}

export interface MatchingResultItem {
  itemId: string;
  descriptionEn: string;
  descriptionMl: string;
  category: MatchingResultCategory;
  locationLabel: string;
  previews: string[];
}

export interface EffectiveSearchFilters {
  locationIds: string[];
  categoryId: string | null;
  foundFrom: string | null;
  foundUntil: string | null;
  includeUnknownDates: boolean;
  expanded: boolean;
  reportId: string | null;
}

export interface MatchingSearchResponse {
  status: "matched" | "no_match";
  mode: MatchingMode;
  message: string | null;
  resultCount: number;
  results: MatchingResultItem[];
  effectiveFilters: EffectiveSearchFilters;
  notices: string[];
  requiresStaffVerification: boolean;
  thresholdCalibrated: boolean;
  policyVersion: string;
}

export interface AdHocTextSearchRequest {
  source: "adhoc";
  mode: "text";
  queryText: string;
  locationIds: string[];
  categoryId?: string | null;
  foundFrom?: string | null;
  foundUntil?: string | null;
  includeUnknownDates?: boolean | null;
  expanded?: boolean;
}

export interface AdHocImageSearchRequest {
  source: "adhoc";
  mode: "image";
  queryImage: File;
  locationIds: string[];
  categoryId?: string | null;
  foundFrom?: string | null;
  foundUntil?: string | null;
  includeUnknownDates?: boolean | null;
  expanded?: boolean;
}

export interface AdHocCombinedSearchRequest {
  source: "adhoc";
  mode: "combined";
  queryText: string;
  queryImage: File;
  locationIds: string[];
  categoryId?: string | null;
  foundFrom?: string | null;
  foundUntil?: string | null;
  includeUnknownDates?: boolean | null;
  expanded?: boolean;
}

export interface SavedReportSearchRequest {
  source: "report";
  mode: MatchingMode;
  lostReportId: string;
  locationIds?: string[] | null;
  categoryId?: string | null;
  foundFrom?: string | null;
  foundUntil?: string | null;
  includeUnknownDates?: boolean | null;
  expanded?: boolean;
}

export type MatchingSearchParams =
  | AdHocTextSearchRequest
  | AdHocImageSearchRequest
  | AdHocCombinedSearchRequest
  | SavedReportSearchRequest;

export class MatchingApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "MatchingApiError";
  }
}

const VALID_MODES = new Set<MatchingMode>(["text", "image", "combined"]);

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new MatchingApiError(0, "invalid_response", "The search service returned an invalid response.");
  }
  return value as Record<string, unknown>;
}

function asString(value: unknown): string {
  if (typeof value !== "string") {
    throw new MatchingApiError(0, "invalid_response", "The search service returned an invalid response.");
  }
  return value;
}

function asBoolean(value: unknown): boolean {
  if (typeof value !== "boolean") {
    throw new MatchingApiError(0, "invalid_response", "The search service returned an invalid response.");
  }
  return value;
}

function asNullableUuid(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  const str = asString(value);
  if (!isValidUuid(str)) {
    throw new MatchingApiError(0, "invalid_response", "The search service returned an invalid identifier.");
  }
  return str;
}

function parseResultItem(raw: unknown): MatchingResultItem {
  const obj = asRecord(raw);
  const itemId = asString(obj.item_id);
  if (!isValidUuid(itemId)) {
    throw new MatchingApiError(0, "invalid_response", "Invalid match identifier returned by server.");
  }

  const catObj = asRecord(obj.category);
  const catId = asString(catObj.public_id);
  if (!isValidUuid(catId)) {
    throw new MatchingApiError(0, "invalid_response", "Invalid match category identifier returned by server.");
  }

  const locObj = asRecord(obj.location);
  const locationLabel = asString(locObj.label);

  if (!Array.isArray(obj.previews)) {
    throw new MatchingApiError(0, "invalid_response", "Invalid match preview list returned by server.");
  }
  const previews = obj.previews
    .map((entry) => asString(entry))
    .filter((url) => isValidPublicPreviewUrl(url));

  return {
    itemId,
    descriptionEn: typeof obj.description_en === "string" ? obj.description_en : "",
    descriptionMl: typeof obj.description_ml === "string" ? obj.description_ml : "",
    category: {
      publicId: catId,
      nameEn: asString(catObj.name_en),
      nameMl: typeof catObj.name_ml === "string" ? catObj.name_ml : "",
    },
    locationLabel,
    previews,
  };
}

export function parseMatchingResponse(raw: unknown): MatchingSearchResponse {
  const root = asRecord(raw);
  const status = root.status;
  if (status !== "matched" && status !== "no_match") {
    throw new MatchingApiError(0, "invalid_response", "Unexpected search result status.");
  }
  const mode = asString(root.mode) as MatchingMode;
  if (!VALID_MODES.has(mode)) {
    throw new MatchingApiError(0, "invalid_response", "Unexpected search mode returned.");
  }

  const resultCount = root.result_count;
  if (typeof resultCount !== "number" || !Number.isInteger(resultCount) || resultCount < 0 || resultCount > 3) {
    throw new MatchingApiError(0, "invalid_response", "Unexpected match count returned.");
  }

  if (!Array.isArray(root.results) || root.results.length > 3) {
    throw new MatchingApiError(0, "invalid_response", "Unexpected match results list returned.");
  }
  const results = root.results.map(parseResultItem);

  const efObj = asRecord(root.effective_filters);
  if (!Array.isArray(efObj.location_ids)) {
    throw new MatchingApiError(0, "invalid_response", "Invalid effective filter scope returned.");
  }
  const locationIds = efObj.location_ids.map((id) => {
    const str = asString(id);
    if (!isValidUuid(str)) {
      throw new MatchingApiError(0, "invalid_response", "Invalid location identifier in effective filters.");
    }
    return str;
  });

  if (!Array.isArray(root.notices)) {
    throw new MatchingApiError(0, "invalid_response", "Invalid search notices returned.");
  }
  const notices = root.notices.filter((n): n is string => typeof n === "string");

  const rawMessage = root.message === null || root.message === undefined ? null : asString(root.message);

  return {
    status,
    mode,
    message: status === "no_match" ? (rawMessage || QUERY_COPY.noCloseMatchHeading) : rawMessage,
    resultCount,
    results,
    effectiveFilters: {
      locationIds,
      categoryId: asNullableUuid(efObj.category_id),
      foundFrom: efObj.found_from === null || efObj.found_from === undefined ? null : asString(efObj.found_from),
      foundUntil: efObj.found_until === null || efObj.found_until === undefined ? null : asString(efObj.found_until),
      includeUnknownDates: asBoolean(efObj.include_unknown_dates),
      expanded: asBoolean(efObj.expanded),
      reportId: asNullableUuid(efObj.report_id),
    },
    notices,
    requiresStaffVerification: asBoolean(root.requires_staff_verification),
    thresholdCalibrated: asBoolean(root.threshold_calibrated),
    policyVersion: asString(root.policy_version),
  };
}

function parseMatchingErrorResponse(response: Response, data: unknown): MatchingApiError {
  const body = data && typeof data === "object" && !Array.isArray(data)
    ? (data as Record<string, unknown>)
    : {};
  const code = typeof body.code === "string" ? body.code : `http_${response.status}`;
  const detail = typeof body.detail === "string" ? body.detail : "";
  const retryHeader = response.headers.get("Retry-After");
  const retryAfter = retryHeader && /^[0-9]+$/.test(retryHeader) ? Number(retryHeader) : undefined;

  let message = "Search could not be completed. Please try again.";
  if (response.status === 400) {
    message = detail || "Check your search inputs, location scope, and date filters.";
  } else if (response.status === 403) {
    message = "Your session or security token could not be verified. Sign in again and retry.";
  } else if (response.status === 404) {
    message = "The selected lost report could not be found or is unavailable under your account.";
  } else if (response.status === 413) {
    message = "The uploaded image or multipart request exceeds the 8 MiB / 8.25 MiB limit.";
  } else if (response.status === 415) {
    message = "Unsupported content or media type. Upload a single-frame JPEG or PNG image.";
  } else if (response.status === 429) {
    if (code === "inference_capacity_exceeded") {
      message = retryAfter
        ? `The matching engine is busy processing another request. Wait ${retryAfter} seconds and try again.`
        : "The matching engine is busy processing another request. Wait a moment and try again.";
    } else {
      message = retryAfter
        ? `Too many search attempts. Wait ${retryAfter} seconds and try again.`
        : "Too many search attempts. Try again shortly.";
    }
  } else if (response.status === 503) {
    message = detail || "The AI matching service is temporarily unavailable. You can still file or update a lost report.";
  } else if (response.status >= 500) {
    message = "The search service encountered an unexpected error. Try again shortly.";
  }

  return new MatchingApiError(response.status, code, message, retryAfter);
}

async function fetchMatchingCsrfToken(signal?: AbortSignal): Promise<string> {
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
    throw new MatchingApiError(0, "unavailable", "Unable to reach the archive service. Check your connection.");
  }
  if (!response.ok) {
    throw new MatchingApiError(response.status, "csrf_unavailable", "Unable to verify security token. Refresh and retry.");
  }
  const data = asRecord(await response.json());
  return asString(data.csrf_token);
}

function appendCommonFormFields(
  form: FormData,
  params: {
    locationIds?: string[] | null;
    categoryId?: string | null;
    foundFrom?: string | null;
    foundUntil?: string | null;
    includeUnknownDates?: boolean | null;
    expanded?: boolean;
  },
) {
  for (const locId of params.locationIds ?? []) {
    form.append("location_ids", locId);
  }
  if (params.categoryId) form.append("category_id", params.categoryId);
  if (params.foundFrom) form.append("found_from", params.foundFrom);
  if (params.foundUntil) form.append("found_until", params.foundUntil);
  if (params.includeUnknownDates !== undefined && params.includeUnknownDates !== null) {
    form.append("include_unknown_dates", String(params.includeUnknownDates));
  }
  if (params.expanded) {
    form.append("expanded", "true");
  }
}

export async function runMatchingSearch(
  params: MatchingSearchParams,
  signal?: AbortSignal,
): Promise<MatchingSearchResponse> {
  if (params.source === "adhoc" && (params.mode === "text" || params.mode === "combined")) {
    if (params.queryText.length > QUERY_COPY.maxTextChars) {
      throw new MatchingApiError(
        400,
        "invalid_query",
        `Keep your description within ${QUERY_COPY.maxTextChars} characters.`,
      );
    }
  }
  if (params.source === "adhoc" && (params.mode === "image" || params.mode === "combined")) {
    if (params.queryImage.size > IMAGE_QUERY_CONSTRAINTS.maxBytes) {
      throw new MatchingApiError(413, "upload_too_large", "Query image exceeds the 8 MiB upload limit.");
    }
  }

  const csrfToken = await fetchMatchingCsrfToken(signal);
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-CSRFToken": csrfToken,
  };

  let body: BodyInit;
  if (params.source === "adhoc" && (params.mode === "image" || params.mode === "combined")) {
    const form = new FormData();
    form.append("mode", params.mode);
    if (params.mode === "combined") {
      form.append("query_text", params.queryText);
    }
    form.append("query_image", params.queryImage);
    appendCommonFormFields(form, params);
    body = form;
  } else {
    headers["Content-Type"] = "application/json";
    const payload: Record<string, unknown> = { mode: params.mode };
    if (params.source === "adhoc") {
      payload.query_text = params.queryText;
      payload.location_ids = params.locationIds;
    } else {
      payload.lost_report_id = params.lostReportId;
      if (params.locationIds && params.locationIds.length > 0) {
        payload.location_ids = params.locationIds;
      }
    }
    if (params.categoryId) payload.category_id = params.categoryId;
    if (params.foundFrom) payload.found_from = params.foundFrom;
    if (params.foundUntil) payload.found_until = params.foundUntil;
    if (params.includeUnknownDates !== undefined && params.includeUnknownDates !== null) {
      payload.include_unknown_dates = params.includeUnknownDates;
    }
    if (params.expanded) {
      payload.expanded = true;
    }
    body = JSON.stringify(payload);
  }

  let response: Response;
  try {
    response = await fetch("/api/v1/matching/search/", {
      method: "POST",
      headers,
      credentials: "same-origin",
      cache: "no-store",
      signal,
      body,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new MatchingApiError(0, "unavailable", "Unable to reach the AI search service. Check your connection.");
  }

  let data: unknown;
  try {
    data = await response.json();
  } catch {
    // Non-JSON proxy or error page handled by parseMatchingErrorResponse.
  }

  if (!response.ok) {
    throw parseMatchingErrorResponse(response, data);
  }

  return parseMatchingResponse(data);
}
