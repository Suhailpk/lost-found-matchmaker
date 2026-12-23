# Phase 5.12 Learning Guide — Bilingual Localization (English / Malayalam) & Accessibility

This guide explains how Phase 5.12 makes every public, owner, and staff route of **Lost & Found Matchmaker** comfortably usable in both **English (`en`)** and **Malayalam (`ml`)** while preserving backend AI search accuracy, privacy rules, and WCAG 2.2 AA accessibility.

---

## 1. Centralized Type-Safe Dictionaries vs. Scattered `if (locale === "ml")` Checks

Hardcoding inline ternaries (`locale === "ml" ? "..." : "..."`) inside dozens of pages quickly causes drift, missing keys, and untested regressions. Instead, Phase 5.12 uses a typed compile-time + runtime i18n architecture under `frontend/src/i18n/`:

1. **Five Feature-Grouped Locale Modules (`src/i18n/locales/*.ts`):**
   - `common.ts`: navigation skip links, brand tagline, language switcher labels, action buttons, validation messages, pagination, date range strings, and domain status enums (`status.report.*`, `status.claim.*`, `status.pickup.*`, `status.item.*`, `status.pub.*`).
   - `shellsAndAuth.ts`: route titles, public landing copy, header/drawer navigation, sign-in/registration/password recovery/account settings, guard recovery panels, and error pages.
   - `ownerAndSearch.ts`: owner dashboard, lost-report form & lifecycle views, AI search modes/filters/errors, and match detail comparison.
   - `claimsAndHandovers.ts`: owner claims/evidence/tracking, evidence viewer, staff verification queue & claim review, custody handover & release checklists, and recovery history.
   - `staff.ts`: staff archive shell, dashboard, inventory intake/gallery/table/detail, custody transfer, photo moderation, and publication review.
2. **Compile-Time & Automated Parity Enforcement:**
   - Every locale module uses `defineTranslations({ en: { ... }, ml: { ... } })` where TypeScript enforces `ml: { [K in keyof T]: string }`, making it a build error for either language to omit a key.
   - `useI18n()` provides typed `t(key, vars)`, `tp(oneKey, pluralKey, count, vars)`, `translateDynamicKey(key, fallback, vars)`, and `biText(en, ml)` alongside locale-aware `formatDateTime`, `formatCalendarDate`, `formatShortDate`, and `formatNumber`. Missing or blank keys record into `missingTranslationKeys` and fall back deterministically to English.
3. **Preference Persistence Without Leaking User Content:**
   - Only the coarse UI language preference (`"en"` or `"ml"`) is written to `localStorage` under `matchmaker.locale` **when the user clicks the switcher**—keeping initial guest/logged-in page loads free of unnecessary browser storage writes and keeping search queries, descriptions, claim text, and uploaded photos strictly in React memory.

---

## 2. Keeping UI Translation Separate From Backend AI Matching

Switching the interface to Malayalam updates `<html lang="ml">`, labels, instructions, status badges, and dates—but **must never rewrite user search queries or item descriptions** on the client:

- Users can type Malayalam, English, Manglish, or mixed text in any UI locale (`en` or `ml`), and React submits those exact strings untouched to Django `POST /api/v1/matching/search/` and lost-report endpoints so Phase 4's Unicode NFC, Malayalam joiner (`ZWJ`/`ZWNJ`), TF-IDF, and OpenCLIP pipelines behave identically.
- When the backend returns bilingual catalog/report text (`descriptionEn` and `descriptionMl`, `category.nameEn` and `category.nameMl`), `localizedBiText()` displays the active language first and automatically falls back to the other non-empty text field (`localizedCategoryById`, `localizedReportHeading`) rather than showing an empty card.
- Server policy phrases such as `"No close match."` stay clearly rendered alongside helpful bilingual guidance (`state.noCloseMatchTitle`, `state.noCloseMatchHint`).

---

## 3. Malayalam Script Rendering & Narrow Mobile Reflow (`320px`)

Malayalam uses stacked consonant conjuncts (*chillu*, *koottaksharam*), above/below vowel signs, and longer average word widths than English:

- **Typography Rules (`frontend/src/styles/typography.css`):** Self-hosted SIL OFL `Noto Sans Malayalam` is ordered immediately behind `Manrope`, `Fraunces`, and `IBM Plex Mono`. Applying `:lang(ml), .text-malayalam` enforces generous reading line heights (`--leading-ml-reading`), disables negative Latin letter-spacing (`letter-spacing: 0 !important`), and disables `text-transform: uppercase` (`text-transform: none !important`) so vowel markers and ligatures never collide or clip.
- **Numerals via Unicode Extension (`ml-IN-u-nu-latn`):** `formatters.ts` passes `ml-IN-u-nu-latn` to `Intl.DateTimeFormat` and `Intl.NumberFormat` so Malayalam month/weekday names render naturally while archive reference numbers (`ITM-...`), timestamps, and pagination counts retain universally scannable Latin digits.
- **Why Narrow `320px` Viewport Testing Caught Real Regressions:** Malayalam button and navigation labels are noticeably wider than English (`"+ കണ്ടെത്തിയ വസ്തു ചേർക്കുക"` or `"സെർച്ച്"`, `"റിപ്പോർട്ടുകൾ"`). Live Chromium verification at `320x720` and `1280x800` uncovered three header overlaps (`PublicShell` wordmark/button squeeze below `400px`, `OwnerShell` nav wrapping between `1024px–1359px`, and `StaffShell` `16px` horizontal overflow). Adding responsive breakpoint adjustments (`BrandMark` subtitle collapse `<400px`, desktop switcher compaction `<1360px`, and an accessible `44×44` icon-only intake CTA below `400px` keeping its Malayalam `aria-label`) resolved all overflows (`0px` horizontal scroll).

---

## 4. WCAG 2.2 AA Safeguards Verified Across Both Locales

- **Contrast Verification:** Dark editorial ink tokens (`#242925` graphite, `#1D4035` forest ink, `#434843` muted variant, `#94492C` deeper terracotta, `#B42318` error red, `#666B66` placeholder) were mathematically verified against warm ivory (`#F5F2E9`), soft linen (`#FAF8F3`), and archive white (`#FFFFFF`) surfaces, alongside `#737873` (`>= 3:1` UI outline) borders.
- **Focus, Scroll Margins & Modal Landmarks:** `:focus-visible` uses a clear forest-ink outline with offset and `scroll-padding-top/bottom: 84px` (`base.css`) so focused fields do not hide behind sticky headers or mobile bottom navs. Route navigation updates `document.title` and an `aria-live="polite"` announcer (`RouteEffects.tsx`), `ImageUpload` links semantic `<label htmlFor>` controls, and open `Dialog`/`Drawer` containers avoid duplicate landmark tags.
