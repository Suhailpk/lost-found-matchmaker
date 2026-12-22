import { isValidUuid } from "../auth/sessionContract";

export interface CatalogItemCategory {
  publicId: string;
  nameEn: string;
  nameMl: string;
}

export interface CatalogItemDetail {
  publicId: string;
  descriptionEn: string;
  descriptionMl: string;
  category: CatalogItemCategory;
  location: {
    label: string;
  };
  previews: string[];
}

export type CatalogErrorCode =
  | "invalid_id"
  | "unavailable"
  | "forbidden"
  | "network"
  | "server_error"
  | "invalid_response";

export class CatalogApiError extends Error {
  constructor(
    public status: number,
    public code: CatalogErrorCode,
    message: string,
  ) {
    super(message);
    this.name = "CatalogApiError";
  }
}

const PUBLIC_PREVIEW_URL_PATTERN =
  /^\/item-images\/public\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/$/i;

export function isValidPublicPreviewUrl(url: unknown): url is string {
  return typeof url === "string" && PUBLIC_PREVIEW_URL_PATTERN.test(url);
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new CatalogApiError(0, "invalid_response", "The catalog service returned an invalid item response.");
  }
  return value as Record<string, unknown>;
}

function asString(value: unknown, field: string): string {
  if (typeof value !== "string") {
    throw new CatalogApiError(0, "invalid_response", `The catalog service returned an invalid ${field}.`);
  }
  return value;
}

export function parseCatalogItemDetail(raw: unknown): CatalogItemDetail {
  const obj = asRecord(raw);
  const publicId = asString(obj.public_id, "item identifier");
  if (!isValidUuid(publicId)) {
    throw new CatalogApiError(0, "invalid_response", "Invalid public item identifier returned by catalog.");
  }

  const catObj = asRecord(obj.category);
  const categoryId = asString(catObj.public_id, "category identifier");
  if (!isValidUuid(categoryId)) {
    throw new CatalogApiError(0, "invalid_response", "Invalid category identifier returned by catalog.");
  }

  const locObj = asRecord(obj.location);
  const locationLabel = asString(locObj.label, "location label");

  if (!Array.isArray(obj.previews)) {
    throw new CatalogApiError(0, "invalid_response", "Invalid preview list returned by catalog.");
  }
  const previews = obj.previews.filter((entry): entry is string => isValidPublicPreviewUrl(entry));

  return {
    publicId,
    descriptionEn: typeof obj.description_en === "string" ? obj.description_en : "",
    descriptionMl: typeof obj.description_ml === "string" ? obj.description_ml : "",
    category: {
      publicId: categoryId,
      nameEn: asString(catObj.name_en, "category name"),
      nameMl: typeof catObj.name_ml === "string" ? catObj.name_ml : "",
    },
    location: {
      label: locationLabel,
    },
    previews,
  };
}

export const ITEM_UNAVAILABLE_MESSAGE = "This item is no longer available in the public archive.";

export async function getCatalogItemDetail(
  itemId: string,
  signal?: AbortSignal,
): Promise<CatalogItemDetail> {
  if (!isValidUuid(itemId)) {
    throw new CatalogApiError(400, "invalid_id", ITEM_UNAVAILABLE_MESSAGE);
  }

  let response: Response;
  try {
    response = await fetch(`/api/v1/catalog/${itemId}/`, {
      method: "GET",
      headers: {
        Accept: "application/json",
      },
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new CatalogApiError(
      0,
      "network",
      "Unable to verify current archive availability. Check your connection and retry.",
    );
  }

  if (response.status === 404) {
    throw new CatalogApiError(404, "unavailable", ITEM_UNAVAILABLE_MESSAGE);
  }
  if (response.status === 403) {
    throw new CatalogApiError(403, "forbidden", "Your session could not be verified. Sign in to continue.");
  }
  if (!response.ok) {
    throw new CatalogApiError(
      response.status,
      "server_error",
      "Unable to confirm current item availability right now. Try again shortly.",
    );
  }

  let data: unknown;
  try {
    data = await response.json();
  } catch {
    throw new CatalogApiError(0, "invalid_response", "The catalog service returned unreadable data.");
  }

  return parseCatalogItemDetail(data);
}
