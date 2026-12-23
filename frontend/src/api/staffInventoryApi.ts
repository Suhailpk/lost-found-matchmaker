import { isValidUuid } from "../auth/sessionContract";
import { apiRequest, OwnerApiError, parseCategory, type CategoryItem, type PageResult } from "./ownerReportsApi";

export const ITEM_STATUSES = ["held", "listed", "reserved", "returned"] as const;
export type ItemStatus = typeof ITEM_STATUSES[number];
export interface StaffLocation { publicId: string; name: string; code: string; publicLabel: string }
export interface StaffItem {
  publicId: string; status: ItemStatus; category: string; descriptionEn: string; descriptionMl: string;
  createdAt: string; receivedAt: string; foundOn: string | null; foundLocation: string | null;
  foundLocationHint: string; custodyLocation: string;
}
export interface FoundReport {
  publicId: string; status: "pending" | "accepted" | "rejected"; category: string;
  descriptionEn: string; descriptionMl: string; createdAt: string; intakeLocation: string;
  foundOn: string | null; foundLocation: string | null; foundLocationHint: string; rejectionReason: string;
}
export interface Receipt {
  category: string; custody_location: string; received_at: string; description_en: string;
  description_ml: string; found_on: string | null; found_location: string | null; found_location_hint: string;
}
export interface PrivateDetails { serial_number: string; verification_notes: string }
export interface StaffImage {
  publicId: string; position: number; visibility: "private" | "public"; original: string; preview: string | null;
}
export interface PublicationReview {
  revision: string; item: string; state: "pending" | "published" | "rejected" | "invalidated";
  sensitive: boolean; descriptionEn: string; descriptionMl: string; locationLabel: string;
  exceptionReason: string; approvedPreviewCount: number; previews: string[];
}
export type PublicationOperation = "request" | "publish" | "approve" | "reject" | "photo-exception" | "unpublish";
export type ImageOperation = "prepare" | "approve" | "revoke" | "delete";
export const PAGE_SIZE = 25;

function invalid(): never { throw new OwnerApiError(0, "invalid_response", "The archive returned an invalid response."); }
function obj(raw: unknown): Record<string, unknown> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return invalid();
  return raw as Record<string, unknown>;
}
function str(raw: unknown): string { return typeof raw === "string" ? raw : invalid(); }
function uuid(raw: unknown): string { const value = str(raw); return isValidUuid(value) ? value : invalid(); }
function nullable(raw: unknown): string | null { return raw === null ? null : str(raw); }
function nullableUuid(raw: unknown): string | null { return raw === null ? null : uuid(raw); }
function integer(raw: unknown): number { return typeof raw === "number" && Number.isSafeInteger(raw) && raw >= 0 ? raw : invalid(); }
function choice<T extends string>(raw: unknown, choices: readonly T[]): T {
  return typeof raw === "string" && choices.includes(raw as T) ? raw as T : invalid();
}
function page<T>(raw: unknown, parse: (value: unknown) => T): PageResult<T> {
  const r = obj(raw);
  if (!Array.isArray(r.results)) return invalid();
  return { count: integer(r.count), next: nullable(r.next), previous: nullable(r.previous), results: r.results.map(parse) };
}
function base(org: string) {
  if (!isValidUuid(org)) throw new OwnerApiError(404, "not_found", "Archive resource unavailable.");
  return `/api/v1/staff/${org}/`;
}
function itemPath(org: string, item: string) { return `${base(org)}items/${uuid(item)}/`; }
function pagination(offset: number, limit = PAGE_SIZE) { return `?limit=${limit}&offset=${offset}`; }
export function parseStaffItem(raw: unknown): StaffItem {
  const r = obj(raw);
  return { publicId: uuid(r.public_id), status: choice(r.status, ITEM_STATUSES), category: uuid(r.category),
    descriptionEn: str(r.description_en), descriptionMl: str(r.description_ml), createdAt: str(r.created_at),
    receivedAt: str(r.received_at), foundOn: nullable(r.found_on), foundLocation: nullableUuid(r.found_location),
    foundLocationHint: str(r.found_location_hint), custodyLocation: uuid(r.custody_location) };
}
function parseLocation(raw: unknown): StaffLocation {
  const r = obj(raw);
  return { publicId: uuid(r.public_id), name: str(r.name), code: str(r.code), publicLabel: str(r.public_label) };
}
function parseReport(raw: unknown): FoundReport {
  const r = obj(raw);
  return { publicId: uuid(r.public_id), status: choice(r.status, ["pending", "accepted", "rejected"] as const),
    category: uuid(r.category), descriptionEn: str(r.description_en), descriptionMl: str(r.description_ml),
    createdAt: str(r.created_at), intakeLocation: uuid(r.intake_location), foundOn: nullable(r.found_on),
    foundLocation: nullableUuid(r.found_location), foundLocationHint: str(r.found_location_hint),
    rejectionReason: str(r.rejection_reason) };
}
function parsePrivate(raw: unknown): PrivateDetails {
  const r = obj(raw); return { serial_number: str(r.serial_number), verification_notes: str(r.verification_notes) };
}
export function parseStaffImage(raw: unknown, org: string): StaffImage {
  const r = obj(raw); const publicId = uuid(r.public_id);
  const original = `/item-images/found/${org}/${publicId}/original/`;
  const preview = `/item-images/found/${org}/${publicId}/preview/`;
  if (r.original !== original || (r.preview !== undefined && r.preview !== preview)) return invalid();
  return { publicId, position: integer(r.position), visibility: choice(r.visibility, ["private", "public"] as const),
    original, preview: r.preview === preview ? preview : null };
}
export function parsePublication(raw: unknown, org: string, expectedItem?: string): PublicationReview {
  const r = obj(raw); const item = uuid(r.item);
  if (expectedItem && item !== expectedItem || typeof r.sensitive !== "boolean" || !Array.isArray(r.previews)) return invalid();
  const prefix = `${base(org)}items/${item}/publication/previews/`;
  const previews = r.previews.map((value: unknown) => {
    const path = str(value);
    if (!path.startsWith(prefix) || !path.endsWith("/") || !isValidUuid(path.slice(prefix.length, -1))) return invalid();
    return path;
  });
  return { revision: uuid(r.revision), item, state: choice(r.state, ["pending", "published", "rejected", "invalidated"] as const),
    sensitive: r.sensitive, descriptionEn: str(r.description_en), descriptionMl: str(r.description_ml),
    locationLabel: str(r.location_label), approvedPreviewCount: integer(r.approved_preview_count),
    exceptionReason: str(r.exception_reason), previews };
}
async function getPage<T>(path: string, parse: (raw: unknown) => T, offset: number, signal?: AbortSignal, limit = PAGE_SIZE) {
  return page(await apiRequest(path + pagination(offset, limit), "GET", { signal }), parse);
}
export function listItems(org: string, offset: number, signal?: AbortSignal, limit = PAGE_SIZE) {
  return getPage(base(org) + "items/", parseStaffItem, offset, signal, limit);
}
export async function getItem(org: string, item: string, signal?: AbortSignal) {
  const result = parseStaffItem(await apiRequest(itemPath(org, item), "GET", { signal }));
  if (result.publicId !== item) return invalid(); return result;
}
export async function transferItemCustody(
  org: string,
  item: string,
  destinationLocationId: string,
  signal?: AbortSignal,
) {
  const result = parseStaffItem(
    await apiRequest(itemPath(org, item) + "transfer/", "POST", {
      body: { destination: uuid(destinationLocationId) },
      signal,
    }),
  );
  if (result.publicId !== item) return invalid();
  return result;
}
async function boundedList<T>(path: string, parse: (raw: unknown) => T, signal?: AbortSignal) {
  const items: T[] = [];
  for (let offset = 0; offset < 500; offset += 100) {
    const result = await getPage(path, parse, offset, signal, 100);
    items.push(...result.results);
    if (!result.next) return items;
  }
  throw new OwnerApiError(0, "list_limit", "Too many options to load safely. Contact an archive administrator.");
}
export function listAssignedLocations(org: string, signal?: AbortSignal): Promise<StaffLocation[]> {
  return boundedList(base(org) + "assigned-locations/", parseLocation, signal);
}
export function listStaffCategories(signal?: AbortSignal): Promise<CategoryItem[]> {
  return boundedList("/api/v1/categories/", parseCategory, signal);
}
export async function receiveItem(org: string, body: Receipt, signal?: AbortSignal) {
  return parseStaffItem(await apiRequest(base(org) + "items/", "POST", { body, signal }));
}
export function listFoundReports(org: string, offset: number, signal?: AbortSignal) {
  return getPage(base(org) + "found-reports/", parseReport, offset, signal);
}
export async function acceptReport(org: string, report: FoundReport, receivedAt: string, signal?: AbortSignal) {
  return parseStaffItem(await apiRequest(base(org) + `found-reports/${uuid(report.publicId)}/decision/`, "POST", {
    body: { action: "accept", received_at: receivedAt, description_en: report.descriptionEn, description_ml: report.descriptionMl }, signal,
  }));
}
export async function rejectReport(org: string, report: string, reason: string, signal?: AbortSignal) {
  return parseReport(await apiRequest(base(org) + `found-reports/${uuid(report)}/decision/`, "POST", { body: { action: "reject", reason }, signal }));
}
export async function getPrivateDetails(org: string, item: string, signal?: AbortSignal) {
  return parsePrivate(await apiRequest(itemPath(org, item) + "private-details/", "GET", { signal }));
}
export async function putPrivateDetails(org: string, item: string, body: PrivateDetails, signal?: AbortSignal) {
  return parsePrivate(await apiRequest(itemPath(org, item) + "private-details/", "PUT", { body, signal }));
}
export function listImages(org: string, item: string, signal?: AbortSignal) {
  return boundedList(itemPath(org, item) + "images/", raw => parseStaffImage(raw, org), signal);
}
export async function uploadImage(org: string, item: string, file: File, signal?: AbortSignal) {
  const body = new FormData(); body.append("source", file);
  await apiRequest(itemPath(org, item) + "images/", "POST", { body, signal });
}
export async function imageCommand(org: string, image: string, operation: ImageOperation, signal?: AbortSignal, token?: string) {
  await apiRequest(base(org) + `images/${uuid(image)}/${operation}/`, "POST", {
    body: operation === "approve" ? { preview_token: uuid(token) } : {}, signal,
  });
}
export async function fetchPreparedPreview(org: string, image: StaffImage, signal?: AbortSignal) {
  const path = `/item-images/found/${uuid(org)}/${uuid(image.publicId)}/preview/`;
  if (image.preview !== path) return invalid();
  const response = await fetch(path, { credentials: "same-origin", cache: "no-store", signal });
  if (!response.ok) throw new OwnerApiError(response.status, "preview_unavailable", "The prepared preview is unavailable. Refresh and prepare it again.");
  const token = uuid(response.headers.get("X-Image-Preview-Token"));
  const blob = await response.blob();
  if (!["image/jpeg", "image/png"].includes(blob.type)) return invalid();
  return { blob, token };
}
export function listPendingReviews(org: string, offset: number, signal?: AbortSignal) {
  return getPage(base(org) + "publication-reviews/", raw => parsePublication(raw, org), offset, signal);
}
export async function getPublication(org: string, item: string, signal?: AbortSignal) {
  return parsePublication(await apiRequest(itemPath(org, item) + "publication/", "GET", { signal }), org, item);
}
export async function publicationCommand(org: string, item: string, operation: PublicationOperation, body: object, signal?: AbortSignal) {
  const data = await apiRequest(itemPath(org, item) + `publication/${operation}/`, "POST", { body, signal });
  return operation === "unpublish" ? null : parsePublication(data, org, item);
}
export async function firstImage(org: string, item: string, signal?: AbortSignal) {
  const result = await getPage(itemPath(org, item) + "images/", raw => parseStaffImage(raw, org), 0, signal, 1);
  return result.results[0] ?? null;
}
