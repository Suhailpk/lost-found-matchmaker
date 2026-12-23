export type Locale = "en" | "ml";

export const SUPPORTED_LOCALES: readonly Locale[] = ["en", "ml"] as const;
export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_STORAGE_KEY = "matchmaker.locale";

export function normalizeLocale(raw: unknown): Locale {
  if (typeof raw !== "string") return DEFAULT_LOCALE;
  const trimmed = raw.trim().toLowerCase();
  if (trimmed === "ml" || trimmed.startsWith("ml-") || trimmed.startsWith("ml_")) {
    return "ml";
  }
  return DEFAULT_LOCALE;
}

export type TranslationVars = Record<string, string | number>;
