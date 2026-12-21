# Responsive route map

There are 40 screen pairs and **22 proposed route templates**, with reusable states and nested content rather than one page per export. Route paths are frontend navigation only; [API matrix](API_INTEGRATION_MATRIX.md) has actual backend URLs. Each path uses the same React component tree across desktop/mobile, with layout primitives adapting. Staff context always explicit via opaque organization UUID in the URL.

| Route template | Access / shell | Design states and tabs | API groups |
| --- | --- | --- | --- |
| `/` | public / PublicShell | landing, public information, sign-in CTA | A/C optional |
| `/sign-in` | guest / AuthShell | sign-in, invalid, loading | A gap |
| `/account` | authenticated / appropriate shell | settings/logout | A gap |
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
| `/staff/:orgId/inventory/:itemId` | staff, publication admin as scoped | overview, edit/private, photos, publication, custody/history, related claims | I M P V D |
| `/staff/:orgId/claims` | staff | pending queue, empty/errors | V |
| `/staff/:orgId/claims/:claimId` | staff | verification, competitors, decision/reserved panels | V I H |
| `/staff/:orgId/handovers` | staff | handover queue and schedule/cancel | H V |
| `/staff/:orgId/handovers/:handoverId/release` | staff | release review, completion/error | H V |

Proposed non-sensitive URL state `mode=text|image|combined`, `source=report`, `view=table|gallery`, `tab=photos|edit|publication|custody`, `item=<public UUID>` for explicit selected item. Do not put query text/image, evidence, private hints, profile fields or role flags in navigation parameters. Process confirmations in the same feature route; result details re-fetch live public projection by UUID; reload after claim creation routes to its actual UUID. Stale/back/forward navigation drops private in-memory query or file content as needed. On refresh deep links fetch scoped data (missing staff item and pickup detail endpoints tracked). Site/role selection comes from the proposed server session/capabilities read, not hardcoded nav links. Public landing search CTA directs authenticated search or sign-in, catalog endpoints remain public as backend already permits reviewed projection.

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

Registration and password recovery routes are **deferred proposed additions** (no exported screens/API). Decide paths/design in 5.4 with owner-approved account and recovery policy. Separate administration route is deferred pending design and server capability review in 5.11; existing Django admin remains. Owner public found-report and staff acceptance examples can be incorporated into 5.5/5.8 upon approved design adaptation, no unreviewed pages.

## Phase 5.3 Implementation Status

- All **22 route templates** above are registered in [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) and [routeConfig.ts](../../frontend/src/routing/routeConfig.ts) using React Router (`react-router-dom@7.18.8`) nested layout routes (`PublicShell`, `OwnerShell`, `StaffShell`), `RouteErrorBoundary`, `RouteEffects` (`document.title` + `aria-live` navigation announcement), and `NotFoundPage`.
- Protected routes (`/account`, `/owner/*`, `/search/*`, `/staff/:orgId/*`) enforce [ProtectedRoute.tsx](../../frontend/src/routing/ProtectedRoute.tsx) and fail closed until Phase 5.4 connects verified session/capability endpoints.
- Development-only tools (`/?gallery=1`, `/__dev/diagnostics`, `/__dev/preview/owner`, `/__dev/preview/staff`) run exclusively under `import.meta.env.DEV` and are stripped from production `dist/` bundles. See [Phase 5.3 Report](PHASE_5_3_LAYOUT_AND_NAVIGATION_REPORT.md).
