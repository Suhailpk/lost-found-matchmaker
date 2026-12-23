import {
  createContext,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  formatLocaleCalendarDate,
  formatLocaleDateTime,
  formatLocaleNumber,
  formatLocaleShortDate,
  interpolate,
  localizedBiText,
} from "./formatters";
import { commonTranslations } from "./locales/common";
import { claimsAndHandoversTranslations } from "./locales/claimsAndHandovers";
import { ownerAndSearchTranslations } from "./locales/ownerAndSearch";
import { shellsAndAuthTranslations } from "./locales/shellsAndAuth";
import { staffTranslations } from "./locales/staff";
import {
  DEFAULT_LOCALE,
  LOCALE_STORAGE_KEY,
  normalizeLocale,
  type Locale,
  type TranslationVars,
} from "./types";

export const EN_MESSAGES = {
  ...commonTranslations.en,
  ...shellsAndAuthTranslations.en,
  ...ownerAndSearchTranslations.en,
  ...claimsAndHandoversTranslations.en,
  ...staffTranslations.en,
} as const;

export const ML_MESSAGES: Record<keyof typeof EN_MESSAGES, string> = {
  ...commonTranslations.ml,
  ...shellsAndAuthTranslations.ml,
  ...ownerAndSearchTranslations.ml,
  ...claimsAndHandoversTranslations.ml,
  ...staffTranslations.ml,
};

export type TranslationKey = keyof typeof EN_MESSAGES;

function readStoredLocale(): Locale {
  try {
    if (typeof window === "undefined" || typeof window.localStorage === "undefined") {
      return DEFAULT_LOCALE;
    }
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return normalizeLocale(saved);
  } catch {
    return DEFAULT_LOCALE;
  }
}

function writeStoredLocale(locale: Locale): void {
  try {
    if (typeof window === "undefined" || typeof window.localStorage === "undefined") {
      return;
    }
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  } catch {
    // Ignore storage denial (e.g., private mode / sandbox policies) cleanly.
  }
}

export interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  t: (key: TranslationKey, vars?: TranslationVars) => string;
  translateDynamicKey: (key: string, fallback: string, vars?: TranslationVars) => string;
  tp: (oneKey: TranslationKey, pluralKey: TranslationKey, count: number, vars?: TranslationVars) => string;
  biText: (en: string | null | undefined, ml: string | null | undefined) => string;
  formatDateTime: (isoTimestamp: string) => string;
  formatCalendarDate: (isoDate: string | null) => string;
  formatShortDate: (isoTimestamp: string) => string;
  formatNumber: (value: number) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export const missingTranslationKeys = new Set<string>();

export function clearMissingTranslationKeys(): void {
  missingTranslationKeys.clear();
}

export interface I18nProviderProps {
  initialLocale?: Locale;
  children: ReactNode;
}

export function I18nProvider({ initialLocale, children }: I18nProviderProps) {
  const [locale, setLocaleState] = useState<Locale>(() =>
    initialLocale !== undefined ? normalizeLocale(initialLocale) : readStoredLocale(),
  );

  useLayoutEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = locale;
      document.documentElement.dir = "ltr";
    }
  }, [locale]);

  const setLocale = useCallback((rawNext: Locale) => {
    const next = normalizeLocale(rawNext);
    writeStoredLocale(next);
    setLocaleState(next);
  }, []);

  const t = useCallback(
    (key: TranslationKey, vars?: TranslationVars): string => {
      const dict = locale === "ml" ? ML_MESSAGES : EN_MESSAGES;
      let raw = dict[key];
      if (!raw || raw.trim().length === 0) {
        missingTranslationKeys.add(`${locale}:${key}`);
        raw = EN_MESSAGES[key] ?? key;
      }
      return interpolate(raw, vars);
    },
    [locale],
  );

  const translateDynamicKey = useCallback(
    (key: string, fallback: string, vars?: TranslationVars): string => {
      const dict = (locale === "ml" ? ML_MESSAGES : EN_MESSAGES) as Record<string, string>;
      const enDict = EN_MESSAGES as Record<string, string>;
      const raw = dict[key] || enDict[key] || fallback;
      if (!dict[key] && key in enDict) {
        missingTranslationKeys.add(`${locale}:${key}`);
      }
      return interpolate(raw, vars);
    },
    [locale],
  );

  const tp = useCallback(
    (oneKey: TranslationKey, pluralKey: TranslationKey, count: number, vars?: TranslationVars): string => {
      const chosenKey = Math.abs(count) === 1 ? oneKey : pluralKey;
      return t(chosenKey, { count, ...vars });
    },
    [t],
  );

  const biText = useCallback(
    (en: string | null | undefined, ml: string | null | undefined) => localizedBiText(en, ml, locale),
    [locale],
  );

  const formatDateTime = useCallback(
    (isoTimestamp: string) => formatLocaleDateTime(isoTimestamp, locale),
    [locale],
  );

  const formatCalendarDate = useCallback(
    (isoDate: string | null) => formatLocaleCalendarDate(isoDate, locale),
    [locale],
  );

  const formatShortDate = useCallback(
    (isoTimestamp: string) => formatLocaleShortDate(isoTimestamp, locale),
    [locale],
  );

  const formatNumber = useCallback(
    (value: number) => formatLocaleNumber(value, locale),
    [locale],
  );

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      t,
      translateDynamicKey,
      tp,
      biText,
      formatDateTime,
      formatCalendarDate,
      formatShortDate,
      formatNumber,
    }),
    [locale, setLocale, t, translateDynamicKey, tp, biText, formatDateTime, formatCalendarDate, formatShortDate, formatNumber],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

const FALLBACK_I18N: I18nContextValue = {
  locale: DEFAULT_LOCALE,
  setLocale: () => {},
  t: (key, vars) => interpolate(EN_MESSAGES[key] ?? key, vars),
  translateDynamicKey: (key, fallback, vars) =>
    interpolate((EN_MESSAGES as Record<string, string>)[key] ?? fallback, vars),
  tp: (oneKey, pluralKey, count, vars) =>
    interpolate(EN_MESSAGES[Math.abs(count) === 1 ? oneKey : pluralKey], { count, ...vars }),
  biText: (en, ml) => localizedBiText(en, ml, DEFAULT_LOCALE),
  formatDateTime: (iso) => formatLocaleDateTime(iso, DEFAULT_LOCALE),
  formatCalendarDate: (iso) => formatLocaleCalendarDate(iso, DEFAULT_LOCALE),
  formatShortDate: (iso) => formatLocaleShortDate(iso, DEFAULT_LOCALE),
  formatNumber: (val) => formatLocaleNumber(val, DEFAULT_LOCALE),
};

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  return ctx ?? FALLBACK_I18N;
}
