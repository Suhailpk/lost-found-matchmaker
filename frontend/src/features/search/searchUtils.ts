import type { MatchingMode } from "../../api/matchingApi";
import type { CategoryItem, LostLocationOption, LostReport, LostReportImage } from "../../api/ownerReportsApi";
import { isValidUuid } from "../../auth/sessionContract";
import { localTodayIso } from "../owner/reportPresentation";
import { QUERY_COPY } from "../../tokens/designTokens";

export type SearchWorkspaceTab = "text" | "image" | "combined" | "report";

export interface SearchExamplePrompt {
  id: string;
  label: string;
  query: string;
  lang?: string;
}

export const SEARCH_EXAMPLES: readonly SearchExamplePrompt[] = [
  { id: "en-wallet", label: "English: Brown leather wallet", query: "Brown leather wallet" },
  { id: "en-earbuds", label: "English: Black OnePlus earbuds", query: "Black OnePlus earbuds" },
  { id: "en-umbrella", label: "English: Pink folding umbrella", query: "Pink folding umbrella" },
  { id: "ml-bag", label: "Malayalam: കറുത്ത ചെറിയ ബാഗ്", query: "കറുത്ത ചെറിയ ബാഗ്", lang: "ml" },
  { id: "manglish-wallet", label: "Manglish: karutha leather wallet", query: "karutha leather wallet" },
];

export interface InitialRouteSearchState {
  tab: SearchWorkspaceTab;
  reportMode: MatchingMode;
  reportId: string;
}

export function parseInitialSearchRoute(params: URLSearchParams): InitialRouteSearchState {
  const sourceParam = params.get("source");
  const modeParam = params.get("mode");
  const reportParam = params.get("report");

  const validMode: MatchingMode =
    modeParam === "image" || modeParam === "combined" || modeParam === "text" ? modeParam : "text";
  const validReportId = reportParam && isValidUuid(reportParam) ? reportParam : "";

  if (sourceParam === "report") {
    return {
      tab: "report",
      reportMode: modeParam === "image" || modeParam === "text" || modeParam === "combined" ? modeParam : "combined",
      reportId: validReportId,
    };
  }

  return {
    tab: validMode,
    reportMode: "combined",
    reportId: validReportId,
  };
}

export function unicodeCharCount(text: string): number {
  return [...text].length;
}

export function hasSupportedReportText(report: LostReport | null): boolean {
  if (!report) return false;
  return Boolean(report.descriptionEn.trim() || report.descriptionMl.trim());
}

export function getSavedReportModeAvailability(
  report: LostReport | null,
  images: readonly LostReportImage[],
  eligibleLocationIds: ReadonlySet<string>,
  expanded: boolean,
  overrideLocationIds: readonly string[],
) {
  const isOpen = report?.status === "open";
  const hasText = hasSupportedReportText(report);
  const hasImage = images.length > 0;
  const stillEligibleLocations = (report?.locations ?? [])
    .map((l) => l.publicId)
    .filter((id) => eligibleLocationIds.has(id));
  const hasLocationScope = expanded ? overrideLocationIds.length > 0 : stillEligibleLocations.length > 0;

  return {
    isOpen,
    hasText,
    hasImage,
    stillEligibleLocations,
    hasStaleLocation: (report?.locations.length ?? 0) > stillEligibleLocations.length,
    hasLocationScope,
    canRunText: Boolean(isOpen && hasText && hasLocationScope),
    canRunImage: Boolean(isOpen && hasImage && hasLocationScope),
    canRunCombined: Boolean(isOpen && hasText && hasImage && hasLocationScope),
  };
}

export interface SearchValidationInput {
  tab: SearchWorkspaceTab;
  queryText: string;
  queryImage: File | null;
  selectedLocationIds: readonly string[];
  foundFrom: string;
  foundUntil: string;
  selectedReport: LostReport | null;
  selectedReportIdInput: string;
  reportMode: MatchingMode;
  reportImages: readonly LostReportImage[];
  eligibleLocations: readonly LostLocationOption[];
  expanded: boolean;
}

export function validateSearchInputs(
  input: SearchValidationInput,
  todayIso = localTodayIso(),
): Record<string, string> {
  const errors: Record<string, string> = {};

  if (input.foundFrom) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.foundFrom) || input.foundFrom > todayIso) {
      errors.found_from = "Use a calendar date on or before today.";
    }
  }
  if (input.foundUntil) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.foundUntil) || input.foundUntil > todayIso) {
      errors.found_until = "Use a calendar date on or before today.";
    }
  }
  if (
    input.foundFrom &&
    input.foundUntil &&
    !errors.found_from &&
    !errors.found_until &&
    input.foundFrom > input.foundUntil
  ) {
    errors.found_until = "Latest found date must be on or after earliest found date.";
  }

  if (input.tab === "report") {
    if (!input.selectedReportIdInput) {
      errors.report = "Select an open lost-item report to search with.";
      return errors;
    }
    if (!input.selectedReport) {
      errors.report = "The selected lost report could not be found under your account.";
      return errors;
    }
    if (input.selectedReport.status !== "open") {
      errors.report = `Only open lost reports can be searched (this report is ${input.selectedReport.status}).`;
      return errors;
    }

    const eligibleSet = new Set(input.eligibleLocations.map((l) => l.publicId));
    const availability = getSavedReportModeAvailability(
      input.selectedReport,
      input.reportImages,
      eligibleSet,
      input.expanded,
      input.selectedLocationIds,
    );

    if (!availability.hasLocationScope) {
      errors.locations = input.expanded
        ? "Select at least one eligible custody location for expanded search."
        : "None of this report's saved locations remain active. Enable explicit expansion and choose a location to search.";
    }

    if (
      !input.expanded &&
      input.selectedLocationIds.length > 0 &&
      input.selectedLocationIds.some((id) => !availability.stillEligibleLocations.includes(id))
    ) {
      errors.locations = "Selected locations go beyond the saved report scope unless explicit expansion is enabled.";
    }

    if (
      !input.expanded &&
      ((input.selectedReport.lostFrom && input.foundFrom && input.foundFrom < input.selectedReport.lostFrom) ||
        (input.selectedReport.lostUntil && input.foundUntil && input.foundUntil > input.selectedReport.lostUntil))
    ) {
      errors.dates = "Date range extends beyond the saved report window unless explicit expansion is enabled.";
    }

    if ((input.reportMode === "text" || input.reportMode === "combined") && !availability.hasText) {
      errors.report_mode = "This report has no saved English or Malayalam description for text matching.";
    }
    if ((input.reportMode === "image" || input.reportMode === "combined") && !availability.hasImage) {
      errors.report_mode = "This report has no active reference photograph for visual matching.";
    }
    return errors;
  }

  // Ad hoc searches (text / image / combined)
  if (input.selectedLocationIds.length === 0) {
    errors.locations = "Select at least one eligible custody location before searching.";
  }

  if (input.tab === "text" || input.tab === "combined") {
    const trimmed = input.queryText.trim();
    if (!trimmed) {
      errors.query_text = "Describe your belonging in English, Malayalam, or Manglish.";
    } else if (unicodeCharCount(input.queryText) > QUERY_COPY.maxTextChars) {
      errors.query_text = `Keep your query within ${QUERY_COPY.maxTextChars} characters.`;
    }
  }

  if (input.tab === "image" || input.tab === "combined") {
    if (!input.queryImage) {
      errors.query_image = "Select a valid JPEG or PNG reference photograph.";
    }
  }

  return errors;
}

export function formatCategoryDisplay(catId: string, categories: readonly CategoryItem[]): string {
  const match = categories.find((c) => c.publicId === catId);
  if (!match) return "Category";
  return match.nameMl ? `${match.nameEn} (${match.nameMl})` : match.nameEn;
}
