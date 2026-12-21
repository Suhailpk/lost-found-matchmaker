# Phase 5.2 — Design System and Reusable UI Components Report

## 1. Milestone Summary

- **Phase:** `5.2 — Design System and Reusable UI Components`
- **Branch:** `feature/frontend-development` (from Phase 5.1 baseline `3b057a4`)
- **Brand Identity:** `matchmaker.` — *"Every lost thing deserves a way home."* (`Rediscover × The Archive`)
- **Status / Verdict:** **`READY WITH DOCUMENTED LIMITATIONS`** (UI tokens, typography, accessible component primitives, dev-only gallery, unit/accessibility suite, and cross-viewport responsive checks passed cleanly; Phase 5.3+ routes, auth/role APIs, `/item-images/` proxy, and Phase 4 full dataset/production blockers remain gated until their authorized phases).

---

## 2. Design Tokens, Palette & Contrast Verification

Centralized CSS custom properties live in [tokens.css](../../frontend/src/styles/tokens.css), with TypeScript mirrors and policy bounds in [designTokens.ts](../../frontend/src/tokens/designTokens.ts).

| Role | Token | Value | WCAG 2.2 AA Verification |
| --- | --- | --- | --- |
| Primary Ink / CTA | `--color-forest-ink` | `#1D4035` | `11.43:1` on White (`#FFFFFF`), `10.21:1` on Warm Canvas (`#F5F2E9`), `8.78:1` on Muted Sage (`#DCE4D7`) |
| Primary Hover | `--color-primary-hover` | `#13362C` | `13.19:1` on White |
| Secondary | `--color-secondary` | `#426559` | `6.49:1` on White |
| Tertiary (Text-Safe Warm Accent) | `--color-tertiary` | `#94492C` | `5.77:1` on Warm Canvas, `6.46:1` on White |
| Decorative Terracotta Accent | `--color-burnt-terracotta` | `#BA6747` | Reserved strictly for the recognition-frame diamond mark & non-small accents (`3.66:1` on Canvas — never small body/label text) |
| Terracotta Container Ink | `--color-on-terracotta-tint` | `#591D03` on `#FFEDE7` | `11.56:1` |
| Surface Canvas / Archive White | `--color-warm-canvas`, `--color-archive-white` | `#F5F2E9`, `#FFFFFF` | Base tonal surfaces (`Graphite` `#242925` text = `13.22:1` / `14.80:1`) |
| Structural Hairline vs. Control Border | `--color-stone`, `--color-outline` | `#D3D5CB`, `#737873` | `#D3D5CB` hairline dividers only; `#737873` interactive control border (`4.02:1` on Canvas, `4.50:1` on White) |
| Accessible Placeholders | `--color-placeholder` | `#666B66` | `>= 4.5:1` across `#FAF8F3`, `#F5F2E9`, `#FFFFFF` |
| Functional States | Success / Warning / Error / Info | `#28714D` / `#A96A16`+`#080A09` / `#B42318` / `#32678A` | `5.90:1` / `4.50:1` / `6.57:1` / `6.10:1` on base, `11.58:1`–`15.01:1` on tonal containers |

- **Spacing Scale:** `4, 8, 12, 16, 24, 32, 48, 64, 96, 128` px (`--space-xs` .. `--space-5xl`).
- **Corner Radii:** Restrained architectural `6, 8, 12, 16` px + `9999px` pill reserved for status badges and segmented controls.
- **Z-Index & Motion:** Ladder `0/10/20/30/40/50/60`, transition timings (`150/220/250/300/400ms`), and `@media (prefers-reduced-motion: reduce)` resetting durations to `0.01ms` / disabling animations.

---

## 3. Typography & Dependency Licensing

Self-hosted font subsets bundled locally via Vite with **zero third-party runtime CDN requests** ([typography.css](../../frontend/src/styles/typography.css)):

| Package | Version | Role | License |
| --- | --- | --- | --- |
| `@fontsource/fraunces` | `5.3.2` | Editorial display headlines & `matchmaker.` wordmark (`500`, `600`) | SIL OFL 1.1 |
| `@fontsource/manrope` | `5.3.2` | UI titles, labels, forms, body text (`400`, `500`, `600`, `700`) | SIL OFL 1.1 |
| `@fontsource/ibm-plex-mono` | `5.3.2` | Monospace archive references & tabular counts (`400`, `500`) | SIL OFL 1.1 |
| `@fontsource/noto-sans-malayalam` | `5.3.1` | Malayalam script rendering & tall `[lang="ml"]` line-heights (`400`, `500`, `600`) | SIL OFL 1.1 |

Node 20-compatible test/accessibility devDependencies installed in [package.json](../../frontend/package.json): `vitest@4.1.12` (MIT), `jsdom@27.4.0` (MIT), `@testing-library/react@16.3.3` (MIT), `@testing-library/user-event@14.6.15` (MIT), `@testing-library/jest-dom@6.9.1` (MIT), and `axe-core@4.14.1` (MPL-2.0). Security audit (`npm audit`): `0` vulnerabilities across all installed dependencies.

CSS scoping & styling architecture (`tokens.css` + CSS Modules) and custom inline archival SVG icons (`Icon.tsx`) were chosen instead of Tailwind runtime / external icon fonts / heavy third-party component kits (`DECISIONS.md` `TD-045`) to preserve exact Stitch aesthetics and fit tight root storage (`~5.1 GiB` free).

---

## 4. Reusable Component Library & Dev Gallery

See [COMPONENT_CATALOGUE.md](COMPONENT_CATALOGUE.md) for exported symbols and TypeScript interfaces:

- **Brand & Icons:** `BrandMark` (`matchmaker.` Fraunces wordmark + 4-corner recognition diamond SVG), `Icon`.
- **Actions:** `Button` (variants + `busy` duplicate-submit guard + `>= 44px` hit target), `IconButton`, `LinkButton`.
- **Forms:** `FormField` / `useFieldMeta`, `FormLabel`, `FieldError`, `Input`, `Textarea` (Malayalam line-height + character counter without silent truncation), `Select`, `Checkbox`, `RadioGroup`, `SearchField`.
- **Content & Data Display:** `Card`, `StatusBadge` (icon+text, zero confidence %), `ItemCard`, `ClaimSummaryCard`, `DataTable` + `MobileDataRow` (automatic stacked mobile cards `< 768px`), `Pagination` (`25`/`100` defaults, truthful ranges), `Breadcrumbs`, `FilterControls`, `SegmentedControl` (arrow-key + Home/End keyboard navigation).
- **Overlays:** Shared `useModalBehavior` hook powering `Dialog`, `ConfirmationDialog`, and responsive `Drawer` (focus trap, Escape dismiss, body-scroll lock, focus restoration to trigger), plus `Tooltip`.
- **Feedback & States:** `Alert`, `Toast` / `ToastRegion`, `ErrorBanner`, indeterminate `LoadingSpinner` (`aria-busy`), `Skeleton`, `EmptyState`, `ErrorState`, `NoMatchState` (`"No close match."`).
- **Image Primitives:** `ImageFallback`, `ImagePreview` (in-memory `URL.createObjectURL` + automatic `URL.revokeObjectURL` cleanup on change/unmount, zero Web Storage persistence), `ImageUpload` (JPEG/PNG MIME + `0`-byte + `8 MiB` bounds), `PhotoGrid`.
- **Dev-Only Gallery Exclusion:** [DesignSystemGallery.tsx](../../frontend/src/gallery/DesignSystemGallery.tsx) mounts exclusively when `import.meta.env.DEV && window.location.search.includes("gallery=1")` via dynamic import in [main.tsx](../../frontend/src/main.tsx). Production `dist/` verified free of gallery code/strings (`GALLERY_EXCLUDED_FROM_PROD_BUNDLE`), and the existing `/` Setup connection-check route renders with `style.css` isolated solely to Setup.

---

## 5. Verification Results

### Frontend Typecheck, Tests, Bundle & Accessibility

- `npm run typecheck` (`tsc --noEmit && tsc -p tsconfig.test.json --noEmit`): **Passed (`0` errors)**.
- `npm test` (`vitest run`): **5 test files, 22 tests passed (`0` failed, `0` skipped)**:
  - `tests/tokens-and-brand.test.tsx` (`4`): contrast ratio math across token pairs, reduced-motion stylesheet rules, `BrandMark` rendering.
  - `tests/actions-and-forms.test.tsx` (`5`): duplicate-submit prevention, label/error ARIA linking, Malayalam + mixed text entry, character counter, keyboard controls.
  - `tests/content-and-feedback.test.tsx` (`6`): `ItemCard` (zero `%`), `DataTable` headers + mobile row equivalence, `Pagination`, `SegmentedControl` arrow keys, `"No close match."` copy, `Toast` / `ErrorBanner` / `LoadingSpinner`.
  - `tests/overlays-and-a11y.test.tsx` (`4`): `Dialog` / `Drawer` focus trapping + Escape close + trigger focus restoration, `Tooltip`, and **`axe-core` WCAG 2.2 A/AA check (`0` violations)** — catching and fixing sequential heading support (`headingAs` prop on `ItemCard`/`ClaimSummaryCard`).
  - `tests/images.test.tsx` (`3`): MIME/size/`0`-byte validation, `URL.createObjectURL`/`URL.revokeObjectURL` lifecycle cleanup, zero `localStorage`/`sessionStorage` writes.
- `npm run build`: **Passed** (`dist/index.html` `0.92 kB`, `dist/assets/style-DTrVwhd2.css` `0.95 kB`, `dist/assets/index-VHsk21s1.js` `225.28 kB`; dev gallery tree-shaken out).
- `npm audit`: **`0` vulnerabilities**.

### Live Browser Responsive & Interactive Check (`127.0.0.1:5174`)

Verified in headless browser against live Vite dev server (and fixed legacy `style.css` cascade bleed + narrow `320px` overflow caught during initial pass):

- `http://127.0.0.1:5174/` (Setup page): Renders cleanly with zero React/Vite console errors.
- `http://127.0.0.1:5174/?gallery=1`:
  - Tested across **`320`, `375`, `390`, `768`, `1024`, `1440`, `1600` px**: **zero horizontal page overflow (`bodyXAfterWheel == 0`)** at every viewport, `#gallery-main` reaches `1320px` at `1440`/`1600`, `DataTable` switches cleanly to mobile stacked rows below `768px`.
  - All `12` self-hosted `@fontsource` `.woff2` font requests returned `200`; Malayalam text (`കാണാതായ വസ്തുക്കൾ സുരക്ഷിതമായി കണ്ടെത്താം`) and `matchmaker.` wordmark verified cleanly.
  - Confirmed live Dialog Escape + focus restore, responsive Drawer open/close, and SegmentedControl tab switching.

### Backend, Dataset & AI Regression Verification (Disposable PG16)

Executed against fresh isolated disposable PostgreSQL 16 (`127.0.0.1:55444`, removed immediately after; persistent `55432` and unrelated containers untouched):

- `manage.py check` & `makemigrations --check --dry-run`: **Passed (`0` issues / no changes)**.
- Fresh migrations (`manage.py migrate --noinput`): **Passed**.
- Django backend suite (`manage.py test --noinput`): **310/310 passed** (`71.152s`).
- Dataset validation suite: **15/15 passed** (`0.995s`).
- AI integration suite (`test_*ml.py`): **41/41 passed** (`97.044s`).
- Pretrained model suite (`test_pretrained_model.py`): **8/8 passed** (`9.093s`).
- Total backend/AI/dataset suite: **374 / 374 passed (`0` failed, `0` skipped)**.
- Both `.venv` and `.venv-ai` `pip check`: **Passed (`No broken requirements found`)**.
- `/api/health/` (disposable DB): **`200 {'database': 'ready', 'signed_in': False}`**.
