# Rediscover × The Archive — implementation specification

This is the 5.2 implementation contract, derived from the actual local `matchmaker._design_system.md` and all 80 matching HTML palette definitions. [Design audit](STITCH_DESIGN_AUDIT.md). Keep the original wordmark `matchmaker.`, Fraunces medium/semibold and period, recognition frame plus central marker, warm studio object photography and tagline *Every lost thing deserves a way home.* Public/owner editorial warmth and archive precision share tokens and primitives. Source values below are verified; accessibility adaptations and implementation breakpoints are proposed.

## Exact colors

| Token | Value | Purpose |
| --- | --- | --- |
| forest-ink / primary | #1D4035 | Brand, primary text/actions |
| warm-canvas / surface | #F5F2E9 | Main canvas |
| burnt-terracotta | #BA6747 | Sparse expressive accent |
| archive-white / surface-container | #FFFFFF | Panels |
| graphite / on-surface | #242925 | Default text |
| muted-sage / primary-container / secondary-container | #DCE4D7 | Tonal highlights |
| stone / outline-variant | #D3D5CB | Hairline divider |
| primary-hover | #13362C | Press/hover |
| secondary | #426559 | Secondary action |
| tertiary | #94492C | Darker terracotta text/action |
| terracotta-tint / tertiary-container | #FFEDE7 | Tinted surface |
| on-terracotta-tint / on-tertiary-container | #591D03 | Tinted text |
| surface-container-low | #FAF8F3 | Alternate editorial |
| surface-variant / surface-container-high | #EAE6DA | Dense tonal grouping |
| on-surface-variant | #434843 | Secondary text |
| outline | #737873 | Control outlines (check contrast per background) |
| on-primary/on-secondary/on-tertiary | #FFFFFF | On action |
| on-primary-container/on-secondary-container | #1D4035 | On sage |

| Functional state | Base | On | Container | On container |
| --- | --- | --- | --- | --- |
| success | #28714D | #FFFFFF | #D2F9E9 | #002118 |
| warning | #A96A16 | #080A09 | #FEF3C7 | #591D03 |
| error | #B42318 | #FFFFFF | #FFEDEA | #690005 |
| information | #32678A | #FFFFFF | #E0F2FE | #161D1A |

Use status text plus icon/dot when meaningful, with distinct status mapping per domain. Forest white and graphite canvas pass calculated text contrast. Terracotta accent on white/canvas fails ordinary text contrast; use deeper tertiary or tinted on-color, and dark warning text. Enforce visible focus with Forest Ink outline or tested contrasting alternative (2px solid + 2px gap proposed), solid control borders when Stone insufficient.

## Typography

Use Fraunces 500 expressive headings, Manrope 400/600 interface and dense UI, IBM Plex Mono 500 archive IDs and technical metadata. Noto Sans Malayalam as companion/fallback in each stack for Malayalam glyphs and mixed text, with sufficient line height. Self-host reviewed licensed fonts (font files are absent from archive; no installation in 5.1). Do not uppercase Malayalam or impose Latin-letter spacing on Malayalam. Respect user zoom and font fallback.

| Token | Family | Desktop size / line height / weight / tracking | Mobile size / line height / tracking |
| --- | --- | --- | --- |
| display-lg | Fraunces | 68/74px, 500, -1.2px | 38/44px, -.6px |
| headline-lg | Fraunces | 44/50px, 500, -.8px | 30/36px, -.4px |
| headline-md | Fraunces | 30/38px, 500, -.4px | 24/30px, -.2px |
| title-lg | Manrope | 20/28px, 600, -.2px | same |
| title-md | Manrope | 16/24px, 600, 0 | same |
| body-lg | Manrope | 16/25px, 400, 0 | same |
| body-md | Manrope | 15/23px, 400, 0 | same |
| body-sm | Manrope | 14/20px, 400, 0 | same |
| label-lg | Manrope | 14/20px, 600, .1px | same |
| label-sm | Manrope | 12/16px, 600, .2px | same |
| mono-md | IBM Plex Mono | 14/20px, 500, 0 | same |
| mono-sm | IBM Plex Mono | 12/16px, 500, .2px | same |

Font sizes are reference CSS values; implement rem equivalents/clamp where appropriate with no oversized decorative headings. Use title styles for archive data, headline for content hierarchy. Malayalam test with complex vowel markers and wrapping; line-height may increase to suit script without clipping.

## Layout, elevation, motion

- Exact spacing scale 4, 8, 12, 16, 24, 32, 48, 64, 96, 128px (`xs sm md base lg xl 2xl 3xl 4xl 5xl`). 1px Stone hairlines. 12 columns at 1440 max-width 1320, 8 at 768, 4 at 390. Proposed fluid minmax grids, mobile base, tablet ≥768, workstation ≥1024, desktop ≥1440; test 320/375/390/768/1024/1440/large. Width rules never hide operations.
- Owner header desktop 72px per spec (mobile 60px), fixed 64px mobile 4-item bottom nav. Staff sidebar 260px and top header 64px, mobile 60px header + fixed 64px bottom nav. Public hero and editorial asymmetry, staff table with hairline rows, gallery with consistent imagery. Account for safe-area inset and bottom content padding.
- Radii exact 6, 8, 12, 16, 9999px (pill only status/segmented control). Buttons/forms 6–8px, cards 8–12px, dialogs/drawers/recognition frames 12–16px. Depth uses Warm Canvas → #FAF8F3 → white; shadow 0 2px 10px rgba(36,41,37,.04) sparingly.
- Motion source timings: press 150ms, photo hover 220ms, page reveal 250ms, photo preview 300ms, modal/drawer 250ms, result stagger 50ms ease-out, recovery 400ms. Default cubic-bezier(.2,0,0,1), recovery (.16,1,.3,1). Animate compatible transform/opacity/color only; use reduced-motion equivalent without delaying content. Search loading indeterminate, no fake phases/percentage.
- Proposed z-index ladder 0 page, 10 sticky elements, 20 nav, 30 popovers, 40 overlay, 50 dialog/drawer, 60 toast (toast should not obscure critical controls). Local stacking contexts kept small.

## Component plan

Each primitive accepts a typed props interface, accessible native semantics, `className` where needed and predictable disabled/loading state. Keep business data and policy in feature modules, not primitives.

| Component family | Variants and reuse | Acceptance |
| --- | --- | --- |
| Button/Link/IconButton | primary Forest, secondary outlined, tertiary text, destructive error, quiet icon; busy, disabled | Correct semantics and name, focus, submit once |
| Input, Textarea, Select, Checkbox, Radio | label/help/error, required/optional/read-only/disabled, date/input/file types | Native labels and describedby, field-level validation |
| SearchField / SearchTabs / FilterBar | text/photo/combined/saved report modes; multi-location/category/date | Real backend fields; keyboard selection, no silently broadened scope |
| Card / ItemCard / ClaimCard | editorial minimal, approved-photo placeholder, archive gallery, report/claim summary | Explicit safe props, no raw private fields or generated scores |
| StatusBadge | Domain label+icon, success/warning/error/info/neutral | Use real enum mapping; never infer approval |
| ImageUpload / PreviewImage / PhotoGrid | transient query, report photo, staff original/preview or public derivative; remove/retry | One-source allowlist for search, file validation, object URL cleanup, no-store |
| Dialog / Drawer / Confirmation | mobile sheet and desktop dialog, irreversible actions review | Focus trap/restore, ESC/cancel when safe, accessible names/description |
| Table / MobileRows / Pagination | archive columns on wide screen, same facts/actions stacked mobile; empty/no-results/skeleton | Headers, scopes, keyboard, 25/100 page size and truthful counts |
| Breadcrumbs / Header / Sidebar / BottomNav | public/owner/staff shell, selected org, active route | Role-aware capability, reachable links on mobile; no hidden functionality |
| Toast / Alert / ErrorBanner | inline validation, transient success, blocking external failure | live region, persistent error context, Retry-After |
| Skeleton / EmptyState / ErrorState | slow loading, empty, no match, unauthorized, stale, retry | No fake progress; aria-busy + useful text; exact no-match message |

Audit missing h1/labels, absent focus styles and mobile discrepancies when implementing. Plan story/demo fixtures locally using synthetic data; no bulk raw design copy. Shared component unit tests in 5.2 cover roles, variants, invalid/busy and keyboard behavior. [Architecture](FRONTEND_ARCHITECTURE.md) and [roadmap](FRONTEND_IMPLEMENTATION_PLAN.md) define sequencing.

## Phase 5.2 Implementation Alignment

Implemented in [tokens.css](../../frontend/src/styles/tokens.css), [typography.css](../../frontend/src/styles/typography.css), [base.css](../../frontend/src/styles/base.css), [designTokens.ts](../../frontend/src/tokens/designTokens.ts), and [frontend/src/components/](../../frontend/src/components/) using self-hosted `@fontsource/*` SIL OFL 1.1 fonts, WCAG 2.2 AA checked placeholder (`#666B66`) and tertiary (`#94492C`) tokens, CSS Modules, and responsive stacked table cards below `768px`. See [Component Catalogue](COMPONENT_CATALOGUE.md) and [Phase 5.2 Report](PHASE_5_2_DESIGN_SYSTEM_REPORT.md).

## Phase 5.12 Bilingual Typography & Contrast Alignment

- `:lang(ml)` headings and body rules in [typography.css](../../frontend/src/styles/typography.css) remove negative Latin tracking (`letter-spacing: 0 !important`), disable `text-transform: uppercase`, and enforce generous `--leading-ml-heading` and `--leading-ml-reading` line heights across self-hosted `Noto Sans Malayalam` and fallback glyphs.
- [base.css](../../frontend/src/styles/base.css) pairs `--color-focus-ring` outlines with `scroll-padding-top/bottom: 84px` and `:focus-visible` `scroll-margin-top/bottom: 84px` so keyboard focus clears fixed `72px`/`64px` headers and mobile bottom navigation bars.
- Core palette and status container tokens pass mathematical WCAG 2.2 AA contrast thresholds (`4.5:1`–`15.01:1` text/surfaces; `>= 3:1` UI borders `#737873`), paired with `320px` responsive Malayalam header refinements in `PublicShell`, `OwnerShell`, and `StaffShell` (`44x44` compact intake trigger). See [Phase 5.12 Report](PHASE_5_12_LOCALIZATION_ACCESSIBILITY_REPORT.md).

## Phase 5.13 Motion & Visual Refinement Alignment

- Authoritative CSS-first motion scales (`press 100ms`, `hover 150ms`, `state 190ms`, `modal/drawer 240ms`, `entrance 280ms`, `result stagger 40ms`, `recovery success 420ms`) and `prefers-reduced-motion: reduce` overrides are documented in [MOTION_DESIGN_SYSTEM.md](MOTION_DESIGN_SYSTEM.md) and enforced via static CSS variable tests in [motion-and-refinement.test.tsx](../../frontend/tests/motion-and-refinement.test.tsx).
- Server-confirmed completed recovery panels use tonal sage `--color-secondary-container` + `--color-success` framing (`.recoverySignatureCard` in [claims.module.css](../../frontend/src/features/claims/claims.module.css)) paired with bilingual `"Together again."` / `"വീണ്ടും ഒത്തുചേർന്നു."` copy. See [Phase 5.13 Report](PHASE_5_13_VISUAL_REFINEMENT_REPORT.md).
