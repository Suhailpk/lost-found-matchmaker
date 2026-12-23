# Frontend architecture — Phase 5.1

## Starting point and scope

Develop baseline `b08997d21ee16d57864393d15d9d1186cb2d43f2` includes merged Phase 4 PR #3 (`96a3a16c1a2114ab04d5252d2d705f1aeaa67280`). Phase 5.2 implemented centralized CSS tokens (`src/styles/`), self-hosted OFL fonts, reusable UI primitives (`src/components/`), Vitest + `axe-core` tests (`tests/`), and the dev-only component gallery. Phase 5.3 implemented React Router (`react-router-dom@7.18.8`), `src/auth/sessionContract.ts` (fail-closed guard), `src/routing/` (`AppRoutes`, `ProtectedRoute`, `RouteEffects`, `RouteErrorBoundary`), responsive layout shells (`src/layouts/`), the production public landing page (`src/pages/PublicLandingPage.tsx`), dev diagnostics/shell previews (`src/dev/`, excluded from production bundles), removal of legacy `src/style.css`, and same-origin `/item-images` Vite proxy verification against Django (`8002`).

| Layer | Verified installed version |
| --- | --- |
| React / React DOM | 19.3.1 |
| TypeScript | 5.9.3 |
| Vite | 7.3.8 |
| Node / npm | 20.20.2 / 10.8.2 |
| Python | 3.12.3 |
| Django / DRF | 5.2.20 / 3.18.3 |
| PostgreSQL (isolated verification) | 16.14, dev target PostgreSQL 16 |

`frontend/package.json` scripts dev and build (tsc --noEmit then vite build), npm lockfile preserved. No frontend test or ESLint command in current package. `tsconfig.json` ES2022, ESNext, Bundler, strict, react-jsx. Vite localhost 5174 with strict port, backend 8002, proxy /api, /admin, /static. Compose PostgreSQL 55432 persistent. Reviewed `.env.example` and configuration without exposing secrets; only public frontend config, relative API URLs, no credentials in VITE_ variables. Add `/item-images/` same-origin proxy in 5.3 and verify; current missing proxy is documented. Deployment needs SPA fallback only for client routes, never intercept backend API/media/admin routes.

## Proposed organization

Create folders as actual feature work begins, no empty scaffolding. Keep `main.tsx` entry, add Router and app providers when navigation lands. No framework migration.

```text
frontend/src/
  app/                 App composition, router, session provider, top-level error boundary
  assets/              individually reviewed brand/icon/font assets (no raw Stitch files)
  components/          primitives, accessible shared UI and feedback
  features/
    auth/              login/register/account/session
    owner/             dashboard, recovery summary
    reports/           private reports, locations and photos
    search/            input modes, filters, results, comparison
    inventory/         staff intake, catalog, photos, publication, restricted details
    claims/            owner claims/evidence, staff verification and decisions
    custody/           transfer and custody presentation
    handover/          owner and staff pickup workflows
  hooks/               truly shared UI hooks (e.g. media query, abortable requests)
  layouts/             PublicShell, OwnerShell, StaffShell, responsive nav
  lib/                 shared HTTP/error/validation helpers
  routes/              route components, guards and route declarations
  services/            common session/media HTTP contracts; domain calls colocated in features
  styles/              tokens.css, base.css, typography.css, responsive rules
  types/               shared primitives (UUID, Page<T>, ApiError, roles); domain types colocated
  i18n/                English/Malayalam locale dictionaries and formatting
  tests/               shared fixtures/mocks and integration flows; unit tests near features
```

Use feature public entry points where helpful, direct clear imports, one dependency direction: app/routes compose layouts and features; features consume shared components/lib/types/services; primitives know nothing about domain services. Avoid generic data repository layers, oversized context, duplicate desktop/mobile pages, global state for every form. Style with CSS custom tokens as authoritative source. Use shared types and discriminated unions for state. Domain status labels map actual enums; UUID remains opaque string, never invent archive code or numeric ID. DTOs match API allowlists at the boundary; adapter maps matching `item_id` and catalog `public_id` to safe view model, preserving only fields expected for the current role. No unsafe TypeScript assertions to bypass validation; handle null/optional fields, runtime validation of unknown response shapes where needed.

## Routing and layouts

Use a single responsive route per workflow and route-level lazy imports for large feature modules. [Route map](ROUTE_MAP.md) groups 80 references into 22 original route templates plus four Phase 5.4 extensions. Layouts match Stitch token/spacing, owner top nav and staff sidebar on desktop, bottom nav on mobile. Explicit `/staff/:orgId` context. Same user may be member of multiple organizations; user must select current eligible org and assignment, admin rights independent of staff operational assignment. A session/capability provider supplies the server-provided identity and current membership/permissions via the implemented Phase 5.4 auth/me/ contract. Store selected org as an opaque route parameter; check on entry, switch, mutation and stale session. On session expiry clear feature and private state and redirect to sign-in; return only validated same-origin safe route (exclude private data from query strings). Handle authenticated forbidden and permission-masked not-found separately with safe UX. Guest sees landing/auth; owner never sees staff ops. Do not derive all roles from Django global is_staff. Admin-only action controls can be shown only when server capabilities confirm eligibility; unfetched/unavailable states remain restricted.

## API and state architecture

```mermaid
flowchart LR
    UI["Responsive React route"] --> Form["Typed feature form or view"]
    Form --> Client["Same-origin fetch client"]
    Client --> Auth["Django session and CSRF"]
    Auth --> Service["Scoped domain service"]
    Service --> DB[("PostgreSQL")]
    Auth --> Media["Guarded media routes"]
    Service --> Model["Local CPU matching"]
    Service --> DTO["Allowlisted response"]
    DTO --> UI
```

[API integration matrix](API_INTEGRATION_MATRIX.md) is authoritative for paths, methods, permission and DTOs. A small shared fetch wrapper sets same-origin credentials, Accept and `cache: no-store` for private reads, attaches current masked CSRF token to unsafe requests, uses JSON or FormData (browser sets multipart boundary), supports AbortSignal, handles 204 and safe file downloads, validates response type and distinguishes status codes and safe error shape. Never log request bodies, raw responses, private images or evidence. No bearer tokens or localStorage session IDs. Authentication gap includes pre-login CSRF, session rotation and current role retrieval. Reject unknown same-origin redirects and no direct cross-origin media requests.

Use React useState/useReducer for local input, tabs, dialogs, draft flow and explicit request lifecycle states (idle/loading/success/empty/error). Server state is owned by feature-specific read/query hooks; start with fetch, explicit invalidation/refetch on writes and route changes, short-lived in-memory cache only where demonstrated. No persisted cache or global query history. Key nonprivate list reads by org/session/filters and limit/offset; clear on logout, session rotation, org switch and permission failure. Private evidence, media, own report and AI payloads use no-store and no durable caching. Fetch scoped data lazily per page; cancel old requests and guard against stale response races. Session cookies are HttpOnly under appropriate production config. No token or private query in storage; optional locale preference non-sensitive. Do not persist ad hoc query text, uploaded files, query embeddings, result history or screenshots. Revoke blob URL on remove/replacement/unmount; discard buffers/inputs at end or explicit cancel. Stale image 404 removes preview and shows safe fallback. Refresh live item detail before claim, server rechecks eligibility.

Use native forms with control-level validation mirroring known constraints and backend field errors on submit. For multi-step lost report, intake and claim/evidence require separate commands; report draft and item held states allow resume, no fictional transactional guarantee over multiple HTTP calls. Disable submit while pending, use explicit confirmation for approve, transfer, unpublish, release; on uncertain result refetch current known UUID/state, no blind repeat. Generic optimistic state changes forbidden for claims/reservations/custody. For permission changes, membership revoked, stale revision or stale claim, re-read and confirm fresh. ErrorBoundary handles rendering failure; API error boundaries in feature state handle 400 field details (allowlisted labels), session/403, 404, 429 Retry-After, 503, other 5xx/network and cancelled. Show per-panel failures instead of whole page blank where safe. Never reveal private existence through 404 or render unauthorized detail from old cache.

## Dependencies decision

No added or upgraded dependency in 5.1. Existing React/TS/Vite/npm lock retained. Phase 5.2 may introduce Tailwind CSS compatible with current Vite/Node after checking official setup, licenses and lockfile; use design CSS variables as source of truth. shadcn/ui primitives can be copied/used selectively where accessible (review package and style, avoid a generic theme), native button/field first. Phase 5.3 should add React Router for nested layouts, deep links and guards after compatibility/size review; core React state is adequate. No extra state/form library at baseline; consider server-state library only after repeated invalidation/complexity evidence. Phase 5.13 may use Motion only if CSS transitions cannot meet the required purposeful interactions; reduced motion supported. Propose Vitest + React Testing Library for component/integration tests (5.2/5.3), browser E2E runner for 5.14 if existing browser/binary and resource budget allow. Explain each dependency and pin lock at its implementation stage; no new separate project or heavy stack.

## Privacy, security and AI safeguards

- Session auth and backend domain permissions, explicit selected organization and assigned custody scope. No UI-only authorization.
- CSRF on writes, including login/logout via implemented authentication endpoints. Sanitize errors, use React escaped text and safe links, never dangerouslySetInnerHTML from exported HTML or user content. Validate same-origin URL prefix; use native DOM and approved image media routes. Avoid query inputs or private metadata in URL/analytics and no unsafe SVG/HTML uploads.
- Match exact API contract and bounds (512 Unicode characters, JPEG/PNG one frame ≤8 MiB and 8.25 MiB multipart, ≤12M pixels and ≤6000 edge). Client prechecks assist users; server validation authoritative, do not decode very large images unbounded. Preserve English, Malayalam, Manglish and mixed input verbatim for server Phase 4 preprocessing; no silent translation or normalization. Scope/date expansion explicitly controlled by user. Provide indeterminate spinner and cancel client wait; server deadline cannot interrupt native inference. No automatic retry after rate limit; respect Retry-After (5/account,20/IP/minute), single heavy slot. Exact `No close match.`, max three distinct possible items, human verification notice and explicit claim initiation only. API-provided scores absent; never add invented scores/reasoning or state mutation.
- Current policy default v4.14, explicit v4.16 frozen pilot, both provisional. SHA-256 v4.16 `a2b9d4c99c9d47d19916d83e2cf3f00454e9b6efcc1f54b74e83fcbf32609384`. Full independent evaluation and production blocked (5/30 primary objects, 2/4 negative FPR and model card research/English scope). Only controlled local demos using approved assets, local .venv-ai backend launcher; no threshold/model/database changes. [Final Phase 4 review](../ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md)
- For staff images: fetch protected preview token only inside approval action; no token in logs/URLs/data storage. Private owner report images/evidence may be attachments; do not reuse public links. On stale permission withdraw preview and clear state. Server irreversible handover/approval audit and hold semantics intact.

## Localization, responsive and accessibility QA

Use message keys with English and Malayalam dictionaries, Intl for date/time/numbers with timezone/locale, `lang` on document and Malayalam fragments where appropriate, CSS font stack with Noto Sans Malayalam (verify glyphs and rights), flexible wrapping and sufficient line height. Translate interface text only; submitted report/search language not altered; canonical API enum mapped to localized label. Screen reader labels/translations for error/state and hidden icon text. Locale choice independent of search language, no assumption Manglish equals English. Test 320/375/390 phone, 768 tablet, 1024 laptop, 1440 and larger desktop; use grid/flex responsive components and no separate markup when possible, table fallback stacked/mobile, focus remains accessible with sticky bars. No horizontal content overflow at 320 except genuinely essential data table with labeled scroll; touch target project goal 44px, WCAG AA minimum 24px with exceptions, 200% zoom and reflow. WCAG 2.2 AA checklist [design audit](STITCH_DESIGN_AUDIT.md) and official [W3C standard](https://www.w3.org/TR/WCAG22/).

## Testing strategy

Unit test tokens/controls and DTO adapters, state reducer, URL scope and translations. Integration tests for forms, roles, CSRF, session timeout, cancellation, stale/out-of-scope, multi-step failure, image validation and rate-limit responses via synthetic fixtures. E2E via real local Django disposable PG16 with assigned staff, owner and authorized admin plus foreign/inactive actor; use real publish→match→claim→verify→handover and rejected paths, test no unauthorized exposure; run no private dataset upload. Use keyboard/manual screen reader and automated accessibility tests; compare approved desktop/mobile reference layouts at viewport matrix. Keep build/typechecks and existing backend/AI suites intact. No frontend code in 5.1; implementation begins after approval of [Phase 5.2 roadmap](FRONTEND_IMPLEMENTATION_PLAN.md).

## Phase 5.4 session integration

[Authentication architecture](AUTHENTICATION_ARCHITECTURE.md) specifies the implemented React context, validated session response, CSRF bootstrap and lifecycle, permission-scoped routes, local recovery and rate limits. Feature pages remain placeholders pending their respective phases.
