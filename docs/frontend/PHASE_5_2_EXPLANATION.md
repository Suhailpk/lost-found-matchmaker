# Phase 5.2 Learning Guide — Design System & Reusable UI Components

Phase 5.2 turns the visual design audit from Phase 5.1 into reusable React building blocks (`tokens.css`, typography rules, and shared UI primitives) before building application routes and backend screens in Phase 5.3 onward.

## 1. Design tokens in plain language

A design token is a single named CSS variable (for example `--color-forest-ink: #1D4035`) used across every stylesheet instead of scattering raw hex colors or pixel gaps across dozens of files. If a focus outline, card border, or spacing gap needs adjustment later, changing one variable updates buttons, inputs, tables, and dialogs together.

Because the Stitch design system defines both aesthetic accents and readable UI surfaces, Phase 5.2 separates **decorative accent color** (`#BA6747` Burnt Terracotta, used for the diamond in the `matchmaker.` mark and sparse accents) from **small-text contrast color** (`#94492C` `--color-tertiary`, which hits `5.77:1` on Warm Canvas `#F5F2E9` and `6.46:1` on Archive White `#FFFFFF`, well above the WCAG AA `4.5:1` minimum). Similarly, hairline card dividers keep subtle `#D3D5CB` Stone, while interactive input borders use darker `#737873` (`>= 4.02:1`) and placeholders use `#666B66` (`>= 4.5:1`).

## 2. Self-hosted fonts & Malayalam clarity

Instead of fetching Google Fonts over the public internet at runtime (or using an icon font CDN), Phase 5.2 bundles four SIL Open Font License 1.1 typefaces locally using `@fontsource/*`:

- **Fraunces** (500, 600): Editorial serif headings and the `matchmaker.` wordmark.
- **Manrope** (400–700): Crisp UI labels, form fields, tables, and body paragraphs.
- **IBM Plex Mono** (400, 500): Uppercase archive IDs (`ARC-0418`), counters (`Showing 1–25 of 128`), and timestamps (`tabular-nums`).
- **Noto Sans Malayalam** (malayalam 400–600): Combined directly in the CSS fallback stacks with taller `[lang="ml"]` line-heights (`1.65` reading, `1.35` headings) so Malayalam chillu letters and stacked vowel signs never clip vertically.

## 3. Shared accessibility & privacy guardrails

- **No style leakage from legacy setup stubs:** During browser testing, the original Phase 2 `style.css` (`main { width: min(88%, 760px) }`, `button { border-radius: 30px }`) initially bled into the gallery. Moving `style.css` to load only for the unmigrated `/` setup screen kept production `Setup` unchanged while freeing design-system containers to span up to `1320px`.
- **Keyboard focus & Escape traps:** `Dialog` and `Drawer` share one `useModalBehavior` hook so initial focus enters the overlay cleanly, `Tab` / `Shift+Tab` wraps inside the overlay, `Escape` closes it, and focus returns to the button that opened it.
- **DataTable mobile reflow:** Wide operational tables switch automatically below `768px` into stacked `MobileDataRow` cards containing the exact column values and row action buttons, eliminating horizontal page scrolling even at `320px` width.
- **Transient query images:** `ImagePreview` turns a browser `File` into an in-memory `blob:` preview URL via `URL.createObjectURL(file)` and automatically revokes it in a `useEffect` cleanup function on replacement or unmount—never storing photos in `localStorage`, `sessionStorage`, or `indexedDB`.
- **Honest AI boundaries:** Components such as `ItemCard`, `StatusBadge`, `LoadingSpinner`, and `NoMatchState` strictly avoid fabricated similarity percentages or confident ownership claims; `NoMatchState` uses the exact `"No close match."` backend rejection copy.

## 4. Check your understanding (self-test Q&A)

1. **Why not pass `file` previews as `data:` URLs stored in `localStorage`?**
   `localStorage` writes unencrypted sensitive user photos to persistent browser disk storage across sessions; `URL.createObjectURL` + `URL.revokeObjectURL` keeps previews ephemeral in memory for that tab only.
2. **Why does `#BA6747` require caution on Warm Canvas (`#F5F2E9`)?**
   Its contrast ratio (`3.66:1`) fails WCAG 2.2 AA `4.5:1` for normal-sized text, so small text labels use `#94492C` (`5.77:1`), reserving `#BA6747` for large marks/strokes.
3. **Why gate the component gallery behind `import.meta.env.DEV`?**
   Rollup/Vite statically removes `import.meta.env.DEV` blocks during production `vite build`, ensuring a test/showcase route never ships in production bundles.
