# Responsive route map

There are 40 screen pairs and **26 route templates** (22 from Phase 5.3 plus four Phase 5.4 additions), with reusable states and nested content rather than one page per export. Route paths are frontend navigation only; [API matrix](API_INTEGRATION_MATRIX.md) has actual backend URLs. Each path uses the same React component tree across desktop/mobile, with layout primitives adapting. Staff context always explicit via opaque organization UUID in the URL.

| Route template | Access / shell | Design states and tabs | API groups |
| --- | --- | --- | --- |
| `/` | public / PublicShell | landing, public information, sign-in CTA | A/C optional |
| `/sign-in` | guest or authenticated / PublicShell | real sign-in, invalid, loading | A |
| `/register` | public / PublicShell | owner registration | A |
| `/forgot-password` | public / PublicShell | local recovery request | A |
| `/password-reset` | public / PublicShell | token confirmation | A |
| `/account` | authenticated / OwnerShell | profile/password/logout | A |
| `/staff` | authenticated / OwnerShell | explicit assigned organization selection | A |
| `/owner` | owner / OwnerShell | dashboard | R Q H |
| `/owner/reports/new` | owner | form, draft/edit staged steps | R C M |
| `/owner/reports` | owner | list, pagination, empty | R |
| `/owner/reports/:reportId` | owner | detail, edit/open/withdraw/resolve | R M |
| `/search` | owner/authenticated | text/photo/combined/saved-report tabs, loading, errors, matched/no_match | X R C |
| `/search/match/:itemId` | authenticated | live public detail, comparison, stale | C M Q |
| `/owner/claims` | owner | claim list | Q H |
| `/owner/claims/new` | owner | item query param, form and review | C Q R M |
| `/owner/claims/:claimId` | owner | confirmation/detail/evidence status | Q H |
| `/owner/handover/:handoverId` | owner | collection detail from scoped pickups | H Q |
| `/owner/recovery` | owner | completed recovery/history | H Q R |
| `/staff/:orgId` | active membership/site scope / StaffShell | archive dashboard, organization switch | A I V H |
| `/staff/:orgId/inventory` | staff | table/gallery toggle, filters, queue states | I M C |
| `/staff/:orgId/inventory/new` | staff | direct intake/receipt | I C M P |
| `/staff/:orgId/inventory/:itemId` | staff, publication admin as scoped | overview, private details, photos and revision-bound publication (custody history and claims deferred) | I M P V D |
| `/staff/:orgId/claims` | staff | pending queue, empty/errors | V |
| `/staff/:orgId/claims/:claimId` | staff | verification, competitors, decision/reserved panels | V I H |
| `/staff/:orgId/handovers` | staff | handover queue and schedule/cancel | H V |
| `/staff/:orgId/handovers/:handoverId/release` | staff | release review, completion/error | H V |

Proposed non-sensitive URL state `mode=text|image|combined`, `source=report`, `view=table|gallery`, `tab=photos|edit|publication|custody`, `item=<public UUID>` for explicit selected item. Do not put query text/image, evidence, private hints, profile fields or role flags in navigation parameters. Process confirmations in the same feature route; result details re-fetch live public projection by UUID; reload after claim creation routes to its actual UUID. Stale/back/forward navigation drops private in-memory query or file content as needed. On refresh deep links fetch scoped data (staff item read implemented in Phase 5.8; pickup detail endpoint still tracked). Site/role selection comes from the verified auth/me/ session capability read, not hardcoded nav links. Public landing search CTA directs authenticated search or sign-in, catalog endpoints remain public as backend already permits reviewed projection.

```mermaid
flowchart TD
    Landing["Public landing"] --> Auth["Sign-in"]
    Auth --> Owner["Owner shell"]
    Auth --> Staff["Explicit organization staff shell"]
    Owner --> Reports["Reports"]
    Owner --> Search["Search modes"]
    Reports --> Search
    Search --> Detail["Eligible result detail"]
    Detail --> Claim["Owner claim and evidence"]
    Claim --> Tracking["Claim status and pickup"]
    Staff --> Intake["Intake and inventory"]
    Intake --> Review["Publication"]
    Staff --> Verify["Claims and human verification"]
    Verify --> Pickups["Handover scheduling"]
    Pickups --> Release["Release verification"]
    Release --> Tracking
```

Desktop public/owner 72px header, staff 260px sidebar/64px top bar. Mobile owner/staff 60px headers and 64px bottom navigation. Owner mobile Home/Search/Reports/Account, claims reachable via account/dashboard. Staff Desk/Catalog/Intake/Claims, handovers reachable via dashboard/claims or secondary menu. No admin link unless authorized server role and approved design. Shared feedback states (loading/search empty/no-match/invalid upload, claim and handover errors, no inventory, forbidden, not found and error boundary) live inside respective layouts/routes, not standalone pages. Plan generic not-found fallback and auth guard, no mock links.

Registration and recovery routes are implemented design extensions under the approved local account policy. Separate administration route is deferred pending design and server capability review in 5.11; existing Django admin remains. Owner public found-report and staff acceptance examples can be incorporated into 5.5/5.8 upon approved design adaptation, no unreviewed pages.

## Phase 5.3 Implementation Status

- All **22 route templates** above are registered in [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) and [routeConfig.ts](../../frontend/src/routing/routeConfig.ts) using React Router (`react-router-dom@7.18.8`) nested layout routes (`PublicShell`, `OwnerShell`, `StaffShell`), `RouteErrorBoundary`, `RouteEffects` (`document.title` + `aria-live` navigation announcement), and `NotFoundPage`.
- Protected routes (`/account`, `/owner/*`, `/search/*`, `/staff/:orgId/*`) enforce [ProtectedRoute.tsx](../../frontend/src/routing/ProtectedRoute.tsx) and fail closed until Phase 5.4 connects verified session/capability endpoints.
- Development-only tools (`/?gallery=1`, `/__dev/diagnostics`, `/__dev/preview/owner`, `/__dev/preview/staff`) run exclusively under `import.meta.env.DEV` and are stripped from production `dist/` bundles. See [Phase 5.3 Report](PHASE_5_3_LAYOUT_AND_NAVIGATION_REPORT.md).

## Phase 5.4 implementation status

Real session initialization and capability guards replace the historical Phase 5.3 placeholder. Safe post-login return uses known route templates and verified scope. Owner shell uses mobile navigation below 1024px. See [auth report](PHASE_5_4_AUTHENTICATION_REPORT.md).

## Phase 5.5 implementation status

Implemented `/owner`, `/owner/reports/new`, `/owner/reports`, and `/owner/reports/:reportId` against live Django lost-report, category, lost-location, private lost-image, and owner claim/pickup endpoints without altering Phase 5.4 authentication or Phase 5.6+ placeholders. See [Phase 5.5 report](PHASE_5_5_OWNER_DASHBOARD_AND_REPORTING_REPORT.md).

## Phase 5.6 implementation status

Implemented `/search` (`?mode=text|image|combined` and `?source=report[&report=<uuid>]`) in [SearchWorkspacePage](../../frontend/src/pages/SearchWorkspacePage.tsx) connected to live `POST /api/v1/matching/search/`, keeping results capped at `3`, enforcing non-sensitive URL params and transient in-memory photo/query lifecycle, and linking into `/search/match/:itemId` (Phase 5.7). See [Phase 5.6 report](PHASE_5_6_AI_SEARCH_REPORT.md).

## Phase 5.7 implementation status

Implemented `/search/match/:itemId` in [MatchDetailPage](../../frontend/src/pages/MatchDetailPage.tsx) with live `GET /api/v1/catalog/{item}/` rechecks ([catalogApi.ts](../../frontend/src/api/catalogApi.ts)), keyboard-navigable multi-photo zoom ([PublicImageGallery.tsx](../../frontend/src/features/search/PublicImageGallery.tsx)), session-memory query & up-to-3 candidate comparison ([SearchSessionContext.tsx](../../frontend/src/features/search/SearchSessionContext.tsx), [CandidateComparisonPanel.tsx](../../frontend/src/features/search/CandidateComparisonPanel.tsx)), `404`/revoked preview invalidation, non-re-submitting return to `/search`, and explicit Phase `5.9` claim entry (`/owner/claims/new?item=<uuid>`). See [Phase 5.7 report](PHASE_5_7_SEARCH_RESULTS_AND_ITEM_COMPARISON_REPORT.md).


## Phase 5.8 implementation status

Staff dashboard, inventory table/gallery, receipt and scoped item detail use actual assigned inventory and publication endpoints. The owner approved GET staff/{org}/items/{item}/ and a submitted found-report queue within the dashboard. The dashboard exposes only authorized review projections, and the staff operational item route is assignment-scoped. See [Phase 5.8 report](PHASE_5_8_STAFF_DASHBOARD_AND_INVENTORY_REPORT.md).

## Phase 5.9 implementation status

Replaced all five claim and verification placeholders (`/owner/claims/new`, `/owner/claims`, `/owner/claims/:claimId`, `/staff/:orgId/claims`, `/staff/:orgId/claims/:claimId`) with real owner claim submission/tracking and staff human-verification workspaces backed by `claimsApi.ts`, ephemeral magic-byte-verified attachment previews (`EvidenceAttachmentViewer.tsx`), duplicate-safe two-step evidence retry, competing-claim visibility without claimant identity exposure, and dual-reviewer elevated verification guards. See [Phase 5.9 report](PHASE_5_9_CLAIMS_AND_OWNERSHIP_VERIFICATION_REPORT.md).

## Phase 5.10 implementation status

Replaced all four handover and recovery placeholders (`/owner/handover/:handoverId`, `/owner/recovery`, `/staff/:orgId/handovers`, `/staff/:orgId/handovers/:handoverId/release`), added `held`-only custody transfer to `/staff/:orgId/inventory/:itemId`, and removed `WorkspacePlaceholderPage`. Resolved single handover targets through bounded (`limit=100`, up to `5` pages) `owner/pickups/` and `staff/{org}/pickups/` list reads (`pickupsApi.ts`) without unapproved endpoints or fabricated OTPs/QR/custody history. See [Phase 5.10 report](PHASE_5_10_CUSTODY_AND_HANDOVER_REPORT.md).

## Phase 5.11 implementation status

Verified all remaining auth, guard, and error states (`/sign-in`, `/register`, `/forgot-password`, `/password-reset`, `/account`, `/staff`, `403`, `invalid_org`, `404`), removed unused `WorkspacePlaceholderPage.tsx`, added verified capability recovery navigation and unassigned `org_admin` guidance (`ProtectedRoute.tsx`, `AuthPages.tsx`, `NotFoundPage.tsx`), surfaced verified role context in `StaffShell.tsx`, and retained Django Admin (`/admin/`) + existing REST administration endpoints until a custom admin design is approved. See [Phase 5.11 report](PHASE_5_11_ADMINISTRATION_REPORT.md).

## Phase 5.12 implementation status

Localized all `26` route templates, navigation shells (`PublicShell`, `OwnerShell`, `StaffShell`), route guards, validation errors, `document.title` / `aria-live` route announcements (`RouteEffects.tsx`), and shared UI primitives for English (`en`) and Malayalam (`ml`) via `frontend/src/i18n/` (`1,685` keys across `45` namespaces) and `LanguageSwitcher.tsx`. Preserved clean URLs without encoding UI locale in route paths, left backend search/report inputs untransformed, synced `<html lang="en|ml">`, and resolved Malayalam header overflow at `320px` and `1024px–1359px`. See [Phase 5.12 report](PHASE_5_12_LOCALIZATION_ACCESSIBILITY_REPORT.md).
