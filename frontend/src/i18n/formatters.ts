import type { Locale, TranslationVars } from "./types";

function bcp47Locale(locale: Locale): string {
  return locale === "ml" ? "ml-IN-u-nu-latn" : "en-IN";
}

export function interpolate(template: string, vars?: TranslationVars): string {
  if (!vars) return template;
  return template.replace(/\{\{(\w+)\}\}/g, (match, key) => {
    const val = vars[key];
    return val === undefined ? match : String(val);
  });
}

export function formatLocaleNumber(value: number, locale: Locale): string {
  return new Intl.NumberFormat(bcp47Locale(locale)).format(value);
}

export function formatLocaleDateTime(isoTimestamp: string, locale: Locale): string {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) return isoTimestamp;
  return new Intl.DateTimeFormat(bcp47Locale(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatLocaleCalendarDate(isoDate: string | null, locale: Locale): string {
  if (!isoDate) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return isoDate;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return new Intl.DateTimeFormat(bcp47Locale(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

export function formatLocaleShortDate(isoTimestamp: string, locale: Locale): string {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) return isoTimestamp;
  return new Intl.DateTimeFormat(bcp47Locale(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

export function localizedBiText(en: string | null | undefined, ml: string | null | undefined, locale: Locale): string {
  const safeEn = (en ?? "").trim();
  const safeMl = (ml ?? "").trim();
  if (locale === "ml") {
    return safeMl || safeEn;
  }
  return safeEn || safeMl;
}
