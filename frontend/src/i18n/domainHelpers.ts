import type { CategoryItem, LostLocationOption, LostReport } from "../api/ownerReportsApi";
import type { StatusBadgeTone } from "../components";
import { formatLocaleCalendarDate, localizedBiText } from "./formatters";
import type { TranslationKey } from "./I18nContext";
import type { Locale, TranslationVars } from "./types";

type TranslateFn = (key: TranslationKey, vars?: TranslationVars) => string;
type DynamicTranslateFn = (key: string, fallback: string, vars?: TranslationVars) => string;

export function localizedDateRange(
  from: string | null,
  until: string | null,
  locale: Locale,
  t: TranslateFn,
): string {
  const f = formatLocaleCalendarDate(from, locale);
  const u = formatLocaleCalendarDate(until, locale);
  if (f && u) {
    return f === u ? f : t("dateRange.both", { from: f, until: u });
  }
  if (f) return t("dateRange.from", { from: f });
  if (u) return t("dateRange.until", { until: u });
  return t("dateRange.unspecified");
}

export function localizedReportStatusBadge(
  status: LostReport["status"] | string,
  t: DynamicTranslateFn,
): { label: string; tone: StatusBadgeTone } {
  const toneMap: Record<string, StatusBadgeTone> = {
    draft: "neutral",
    open: "info",
    resolved: "success",
    withdrawn: "warning",
    expired: "neutral",
  };
  return {
    label: t(`status.report.${status}`, status.replace(/_/g, " ")),
    tone: toneMap[status] ?? "neutral",
  };
}

export function localizedClaimStatusBadge(
  status: string,
  t: DynamicTranslateFn,
): { label: string; tone: StatusBadgeTone } {
  const toneMap: Record<string, StatusBadgeTone> = {
    submitted: "info",
    under_review: "info",
    evidence_requested: "warning",
    independent_verified: "sage",
    verified: "sage",
    approved: "success",
    fulfilled: "success",
    rejected: "error",
    failed: "error",
    revoked: "error",
    expired: "neutral",
    cancelled: "neutral",
    withdrawn: "neutral",
  };
  return {
    label: t(`status.claim.${status}`, status.replace(/_/g, " ")),
    tone: toneMap[status] ?? "neutral",
  };
}

export function localizedPickupStatusLabel(
  status: string,
  t: DynamicTranslateFn,
): string {
  return t(`status.pickup.${status}`, status.replace(/_/g, " "));
}

export function localizedPickupStatusBadge(
  status: string,
  t: DynamicTranslateFn,
): { label: string; tone: StatusBadgeTone } {
  const toneMap: Record<string, StatusBadgeTone> = {
    scheduled: "info",
    completed: "success",
    cancelled: "neutral",
  };
  return {
    label: localizedPickupStatusLabel(status, t),
    tone: toneMap[status] ?? "neutral",
  };
}

export function localizedItemStatusBadge(
  status: string,
  t: DynamicTranslateFn,
): { label: string; tone: StatusBadgeTone } {
  const toneMap: Record<string, StatusBadgeTone> = {
    held: "neutral",
    listed: "info",
    reserved: "warning",
    returned: "success",
    retired: "neutral",
  };
  return {
    label: t(`status.item.${status}`, status.replace(/_/g, " ")),
    tone: toneMap[status] ?? "neutral",
  };
}

export function localizedPublicationStatusBadge(
  status: string,
  t: DynamicTranslateFn,
): { label: string; tone: StatusBadgeTone } {
  const toneMap: Record<string, StatusBadgeTone> = {
    pending: "warning",
    published: "success",
    rejected: "error",
    invalidated: "warning",
    withdrawn: "neutral",
  };
  return {
    label: t(`status.pub.${status}`, status.replace(/_/g, " ")),
    tone: toneMap[status] ?? "neutral",
  };
}

export function localizedCategoryTitle(
  cat: { nameEn: string; nameMl?: string | null },
  locale: Locale,
): string {
  return localizedBiText(cat.nameEn, cat.nameMl, locale);
}

export function localizedCategoryById(
  categoryId: string,
  categories: readonly CategoryItem[],
  locale: Locale,
  t: TranslateFn,
): string {
  const match = categories.find((c) => c.publicId === categoryId);
  if (!match) return t("common.reportedItem");
  return localizedBiText(match.nameEn, match.nameMl, locale);
}

export function localizedLocationById(
  locationId: string,
  locations: readonly LostLocationOption[],
  t: TranslateFn,
): string {
  const match = locations.find((l) => l.publicId === locationId);
  if (match) return match.label;
  const code = locationId.replace(/-/g, "").slice(0, 6).toUpperCase();
  return t("common.unavailableLocation", { code });
}

export function localizedReportHeading(
  report: LostReport,
  categories: readonly CategoryItem[],
  locale: Locale,
  t: TranslateFn,
): string {
  const preferred = localizedBiText(report.descriptionEn, report.descriptionMl, locale).trim();
  const base = preferred || localizedCategoryById(report.category, categories, locale, t);
  if (base.length <= 72) return base;
  return `${base.slice(0, 69).trimEnd()}…`;
}
