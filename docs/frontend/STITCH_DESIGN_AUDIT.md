# Google Stitch design audit — Phase 5.1

## Evidence and extraction

The owner-provided archive is `frontend/stitch_lost_found_matchmaker_ui_ux.zip` (about 120 MiB; SHA-256 `f2f94ae6e0ec58b1f17d59aa9e06114f810e16074fe9fd26af6d48dfc20c9f1e`). The original remains intact. It was inspected with Python zipfile before extraction. All 321 entries passed CRC, path, case-insensitive duplicate-name, symlink and encryption checks. The entry root is consistent; extraction used exclusive creation of each file under a new dedicated directory, with total uncompressed size 128,547,537 bytes and adequate disk headroom. Nothing was executed from the export.

Local extraction root: `frontend/.stitch-reference/stitch_lost_found_matchmaker_ui_ux/`. Both the ZIP and reference directory are explicitly Git-ignored. The actual design specification filename is `matchmaker._design_system.md` (extra dot after brand), which was read in full. It references a canonical `components/` directory that is absent from this export. Use the per-screen component markup as evidence and build reusable components from the documented tokens in 5.2. Preserve the original ZIP as the reference source; individual media/brand assets require rights and privacy review before committing.

| Artifact check | Actual |
| --- | --- |
| Desktop HTML screens | 40 |
| Mobile HTML screens | 40 |
| Named pairs | 40 of 40, no orphan variants |
| Unique HTML hashes | 80 of 80; no duplicate screens by content hash |
| PNG files | 99, all decoded and verified with Pillow |
| Unique PNG hashes | 9 (90 repeated copies across screens) |
| PNG sizes | 97 at 1200×896, 2 at 896×1200 |
| Referenced images | 104 relative occurrences; 0 missing local paths, all alt attributes present |
| Full rendered screen screenshots | None identified; PNGs are object/editorial image assets, repeated across designs |
| Separate CSS/fonts/component sheets | None. 80 embedded Tailwind CDN configurations and Google Fonts links; inline styles/classes |
| Standalone scripts | None as files. HTML includes external scripts and inline config; not executed |

The audit parsed HTML statically with BeautifulSoup, compared headings, labels, controls, image references, token definitions and layout class patterns for each pair; sampled desktop/mobile landing object images locally. Both landing variants share the same photographic composition of watch, wallet, glasses and bottle on a warm cloth. Inventory imagery follows repeated staged-object photography. A full rendered comparison is deferred to the safe React implementation, because the export uses executable CDN scripts and remote font loads and provides no standalone full-page screenshots. Do not open exported pages as trusted code or copy CDN scripts into the application.

## Identity and visual consistency

The actual document names the design **matchmaker. — Rediscover & The Archive**. Branding uses a Fraunces wordmark with period and recognition-frame/central-object-marker original logo treatment. Warm editorial public/owner recovery design complements precise Swiss archive staff workflow.

All 80 HTML files contain the three exact core colors (#1D4035, #F5F2E9, #BA6747). Extracted hex token configuration is identical across all 80. All four intended font families appear in every export. The HTML links fonts remotely; the audit verifies declared families, not successful loading or rendered Malayalam metrics. No gradient or glass/backdrop-blur patterns found in the static scan; no explicit invented AI confidence percentage pattern found. Rounded-full classes appear in 64 screens (inspect actual status/icon/segmented instances when recreating). The design uses restrained 6–16px control/panel radii, tonal surfaces, hairline borders and object imagery, not generic dashboard layouts. The [design system specification](DESIGN_SYSTEM_SPEC.md) transcribes exact roles and notes measured contrast.

## Pair comparison and consistency register

Every pair is listed in [Screen Inventory](SCREEN_INVENTORY.md) with route/state, API dependencies, component and gap. Static comparisons show desktop navigation often uses the top owner shell or staff left sidebar, mobile uses compact header/bottom tabs and reduced or stacked metadata. The desktop inventory table becomes mobile item rows/cards; gallery becomes a single or smaller-column sequence; filter sidebars become mobile filter controls. Staff decision and error designs switch from multiple side-by-side panels to compact vertical panels. Maintain the same actions and permissions even if some are collapsed.

| Finding | Evidence | Required reconciliation |
| --- | --- | --- |
| A–D identity/auth/report differences | Desktop sign-in help link absent from mobile; desktop account has email edit vs mobile only display name; lost report form labels differ and include title/private verification note. | Account workflow 5.4 must supply truthful auth/recovery actions; use actual bilingual description and owner-only report fields. |
| E search and results | Desktop additional context and filter panel, mobile condensed controls; both show three candidate cards as examples. All nine search-related pairs present. | Use explicit modes, valid scope, exact backend no-match punctuation, fewer than three when returned, no fake confidence. |
| F–G staff archive | Desktop table vs mobile rows and a distinct gallery pair; intake/edit/photo mobile variants omit h1; publication screens show prerequisites and preview. | One inventory route with adaptable layout; accessible heading, current role checks, real revision workflow. |
| H claims | Desktop review summary has more sections; mobile collapses or stacks evidence. Competing-claims examples have named mock claimants, decision mockups show reserved state. | Staff scope only, available claim/evidence fields, real review workflow, keep confirmation/error states in same route. |
| I handover/recovery | Owner detail has reschedule control; both release variants have attestations, recovery history sample. | No owner reschedule API, no arbitrary release; use the actual pickup/claim statuses and required staff attestations. |
| J error designs | Desktop showcases multiple errors/empty states, mobile compressed cards; some have no semantic heading. | Shared variants in 5.2, exercise within real pages including stale permissions, 429, 503 and invalid inputs. |
| Reference spec count | Document calls E 16 screens but enumerates nine pairs (18); H 14 but enumerates eight pairs (16); I 10 but enumerates four pairs (8); J includes states already counted. | Authoritative physical pairing count is 40 desktop/40 mobile; inventory lists each pair once, and route map consolidates states. |
| Missing designs | Registration, password reset/recovery, owner public-found-report submission, staff found-report decision, separate tenant/platform admin. | Design extensions only for approved backend/business scope in 5.4/5.5/5.8/5.11, use common design language pending review. |
| Mock fields/routes | Item titles, archive numbers, storage drawer, custody history, verification names, expiry counters, photo readiness and reschedule not all exposed by live APIs. 611 anchor hrefs are fragments. | Use [actual API matrix and gaps](API_INTEGRATION_MATRIX.md); no fake endpoints or data. |

## Accessibility and responsive static findings

Static parsing found all 80 had header and main landmarks; 77 nav. Six HTMLs lack h1 (desktop staff dashboard and mobile intake, editing, photography, staff states, claim/handover errors). 18 of 146 input/select/textarea controls had no explicit associated label, wrapping label or ARIA name by a simple static heuristic. 54 of 80 contain explicit focus/focus-visible utility strings, 26 lack them; this is not a computed focus test. All 104 img elements have alt attributes; text quality and decorative/meaningful treatment need runtime review. No prefers-reduced-motion rule string found in HTML. All desktop references include some fixed-width utility patterns; 320px, 375px, 390px, tablet, laptop and desktop reflow remains untested. Sticky navigation and modal layouts need focus visibility and safe-area checks.

Palette contrast calculations (sRGB relative luminance, unmodified colors): Forest Ink/white 11.43:1, Graphite/Warm Canvas 13.22:1, Burnt Terracotta/Warm Canvas 3.66:1, Burnt Terracotta/white 4.10:1, Stone/white 1.48:1, outline #737873/Warm Canvas 4.02:1, success/white 5.90:1, warning/white 4.41:1, error/white 6.57:1, information/white 6.10:1. Ordinary small terracotta or warning text on white needs darker semantic foreground, Stone hairlines alone are insufficient for required control boundaries. Use palette roles and tested contrasts, not changed brand identity.

Target WCAG 2.2 AA: text 4.5:1 (large 3:1), essential non-text controls/focus 3:1, reflow at 320 CSS px, target minimum 24×24 CSS px subject to standard exceptions (project proposes 44px controls); 200% zoom, keyboard focus not obscured, all error and status announcements, focus trap/return, accessible authenticating and reduced-motion. Runtime checks are planned in 5.2, 5.3, 5.12 and 5.14. No conformance claim. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

## Asset and safety handling

Treat code.html, mock names, images, placeholder data and all scripts as local reference, never source of live domain truth. Avoid remote fonts/CDN calls in production: self-host verified licensed font subsets with Malayalam coverage, and preserve original logo with owner/asset rights review. Deduplicate only individually reviewed assets; no bulk export screenshots/photos or unverified external font files are approved for Git. Use server-provided approved derivatives for real catalog and private media routes for originals. Do not transfer local design archive or dataset externally. No additional design assets downloaded, original archive preserved.
