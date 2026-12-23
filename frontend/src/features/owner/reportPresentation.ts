import type {
  CategoryItem,
  LostLocationOption,
  LostReport,
  LostReportLocationLink,
  LostReportStatus,
} from "../../api/ownerReportsApi";
import type { StatusBadgeTone } from "../../components";
import { IMAGE_QUERY_CONSTRAINTS } from "../../tokens/designTokens";

export const MAX_DESCRIPTION_CHARS = 4000;
export const MAX_LOCATION_HINT_CHARS = 240;

export function shortRef(prefix: "RPT" | "CLM" | "PKP" | "ITM", uuid: string): string {
  return `${prefix}-${uuid.replace(/-/g, "").slice(0, 6).toUpperCase()}`;
}

export function formatCategoryLabel(categoryId: string, categories: readonly CategoryItem[]): string {
  const match = categories.find((c) => c.publicId === categoryId);
  if (!match) return "Reported item";
  return match.nameMl ? `${match.nameEn} (${match.nameMl})` : match.nameEn;
}

export function formatCategoryEnglish(categoryId: string, categories: readonly CategoryItem[]): string {
  return categories.find((c) => c.publicId === categoryId)?.nameEn ?? "Reported item";
}

export function formatLocationLabel(
  locationId: string,
  locations: readonly LostLocationOption[],
): string {
  const found = locations.find((l) => l.publicId === locationId);
  return found ? `${found.label} (${found.organization})` : `Unavailable location (${locationId.slice(0, 6).toUpperCase()})`;
}

export function summarizeReportHeading(
  report: LostReport,
  categories: readonly CategoryItem[],
): string {
  const categoryName = formatCategoryEnglish(report.category, categories);
  const snippetSource = report.descriptionEn.trim() || report.descriptionMl.trim();
  if (!snippetSource) return categoryName;
  const chars = [...snippetSource];
  const concise = chars.length > 54 ? `${chars.slice(0, 54).join("").trim()}…` : snippetSource;
  return `${categoryName}: ${concise}`;
}

export function reportStatusBadge(status: LostReportStatus): {
  label: string;
  tone: StatusBadgeTone;
} {
  switch (status) {
    case "draft":
      return { label: "Draft", tone: "neutral" };
    case "open":
      return { label: "Open • Active", tone: "info" };
    case "resolved":
      return { label: "Resolved", tone: "success" };
    case "withdrawn":
      return { label: "Withdrawn", tone: "sage" };
    case "expired":
      return { label: "Expired", tone: "warning" };
  }
}

export function claimStatusLabel(status: string): {
  label: string;
  tone: StatusBadgeTone;
} {
  switch (status) {
    case "submitted":
      return { label: "Submitted", tone: "info" };
    case "under_review":
      return { label: "Under review", tone: "warning" };
    case "evidence_requested":
      return { label: "Evidence requested", tone: "warning" };
    case "independent_verified":
      return { label: "Independent review passed", tone: "info" };
    case "verified":
      return { label: "Verified", tone: "success" };
    case "approved":
      return { label: "Approved", tone: "success" };
    case "fulfilled":
      return { label: "Fulfilled", tone: "success" };
    case "rejected":
      return { label: "Rejected", tone: "error" };
    case "failed":
      return { label: "Verification failed", tone: "error" };
    case "revoked":
      return { label: "Approval revoked", tone: "error" };
    case "expired":
      return { label: "Expired", tone: "warning" };
    case "cancelled":
      return { label: "Cancelled", tone: "neutral" };
    case "withdrawn":
      return { label: "Withdrawn", tone: "neutral" };
    default:
      return { label: status.replace(/_/g, " "), tone: "neutral" };
  }
}

export function pickupStatusLabel(status: string): {
  label: string;
  tone: StatusBadgeTone;
} {
  switch (status) {
    case "scheduled":
      return { label: "Scheduled", tone: "info" };
    case "completed":
      return { label: "Completed", tone: "success" };
    case "cancelled":
      return { label: "Cancelled", tone: "neutral" };
    default:
      return { label: status.replace(/_/g, " "), tone: "neutral" };
  }
}

export function formatDateTime(isoTimestamp: string): string {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) return isoTimestamp;
  return date.toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function localTodayIso(now = new Date()): string {
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatCalendarDate(isoDate: string | null): string {
  if (!isoDate) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return isoDate;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateRange(lostFrom: string | null, lostUntil: string | null): string {
  if (lostFrom && lostUntil) {
    if (lostFrom === lostUntil) return formatCalendarDate(lostFrom);
    return `${formatCalendarDate(lostFrom)} – ${formatCalendarDate(lostUntil)}`;
  }
  if (lostFrom) return `From ${formatCalendarDate(lostFrom)}`;
  if (lostUntil) return `On or before ${formatCalendarDate(lostUntil)}`;
  return "Approximate date not specified";
}

export function formatTimestamp(isoTimestamp: string): string {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) return isoTimestamp;
  return date.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export interface LostReportFormInput {
  category: string;
  descriptionEn: string;
  descriptionMl: string;
  lostFrom: string;
  lostUntil: string;
  desiredLocations: LostReportLocationLink[];
  targetIntent: "draft" | "open";
}

type ValidationTranslator = (key: any, vars?: Record<string, string | number>) => string;

export function validateLostReportForm(
  input: LostReportFormInput,
  todayIso = localTodayIso(),
  translate?: ValidationTranslator,
): Record<string, string> {
  const tr = (key: string, fallback: string, vars?: Record<string, string | number>) =>
    translate ? translate(key, vars) : fallback;
  const errors: Record<string, string> = {};
  if (!input.category) {
    errors.category = tr("reports.form.errCategory", "Select a category for your lost belonging.");
  }

  const en = input.descriptionEn.trim();
  const ml = input.descriptionMl.trim();
  if (!en && !ml) {
    errors.description = tr(
      "reports.form.errDescription",
      "Provide a description in English or Malayalam / Manglish.",
    );
  }
  if (en.length > MAX_DESCRIPTION_CHARS) {
    errors.description_en = tr(
      "reports.form.errDescEnLen",
      `Keep the English description within ${MAX_DESCRIPTION_CHARS} characters.`,
      { max: MAX_DESCRIPTION_CHARS },
    );
  }
  if (ml.length > MAX_DESCRIPTION_CHARS) {
    errors.description_ml = tr(
      "reports.form.errDescMlLen",
      `Keep the Malayalam / Manglish description within ${MAX_DESCRIPTION_CHARS} characters.`,
      { max: MAX_DESCRIPTION_CHARS },
    );
  }

  if (input.lostFrom) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.lostFrom) || input.lostFrom > todayIso) {
      errors.lost_from = tr("reports.form.errDateToday", "Use a calendar date on or before today.");
    }
  }
  if (input.lostUntil) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.lostUntil) || input.lostUntil > todayIso) {
      errors.lost_until = tr("reports.form.errDateToday", "Use a calendar date on or before today.");
    }
  }
  if (input.lostFrom && input.lostUntil && !errors.lost_from && !errors.lost_until && input.lostFrom > input.lostUntil) {
    errors.lost_until = tr(
      "reports.form.errDateOrder",
      "The latest loss date must be on or after the earliest loss date.",
    );
  }

  if (input.targetIntent === "open" && input.desiredLocations.length === 0) {
    errors.locations = tr(
      "reports.form.errOpenLocs",
      "Select at least one eligible custody location before opening this report.",
    );
  }

  for (const loc of input.desiredLocations) {
    if (loc.locationHint.trim().length > MAX_LOCATION_HINT_CHARS) {
      errors.location_hint = tr(
        "reports.form.errLocHintLen",
        `Keep location hints within ${MAX_LOCATION_HINT_CHARS} characters.`,
        { max: MAX_LOCATION_HINT_CHARS },
      );
      break;
    }
  }

  return errors;
}

/** Validates decoded pixel dimensions in browser environments where Image decoding works cleanly. */
export async function checkImageDimensions(
  file: File,
  translate?: ValidationTranslator,
): Promise<string | null> {
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return null;
  if (typeof Image === "undefined") return null;
  const objectUrl = URL.createObjectURL(file);
  try {
    const result = await new Promise<string | null>((resolve) => {
      const img = new Image();
      const timeout = window.setTimeout(() => resolve(null), 350);
      img.onload = () => {
        window.clearTimeout(timeout);
        const w = img.naturalWidth;
        const h = img.naturalHeight;
        if (w > 0 && h > 0) {
          if (
            Math.max(w, h) > IMAGE_QUERY_CONSTRAINTS.maxEdgePx ||
            w * h > IMAGE_QUERY_CONSTRAINTS.maxPixels
          ) {
            resolve(
              translate
                ? translate("reports.form.errImageDims")
                : "The image dimensions exceed the 6000 px / 12 megapixel limit.",
            );
            return;
          }
        }
        resolve(null);
      };
      img.onerror = () => {
        window.clearTimeout(timeout);
        // jsdom does not decode binary buffers; server validation remains authoritative.
        resolve(null);
      };
      img.src = objectUrl;
    });
    return result;
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
