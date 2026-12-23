# Phase 5.3 Learning Guide — Responsive Layouts, Routing & Public Landing Page

Phase 5.3 introduces client-side routing (`react-router-dom`), three responsive application shells (`PublicShell`, `OwnerShell`, `StaffShell`), the complete production-facing `matchmaker.` public landing page, fail-closed route authorization boundaries, and the Vite `/item-images` media proxy.

## 1. Nested layouts and `<Outlet />` in React Router

Instead of repeating `<header>`, navigation links, mobile menus, and `<footer>` in every screen, React Router v7 lets a **layout route** wrap multiple child routes using `<Outlet />`:

- `/` and `/sign-in` render inside `PublicShell` (editorial `72px` desktop / `60px` mobile header + accessible mobile `Drawer` menu + public footer).
- `/owner`, `/owner/reports/*`, `/search/*`, `/owner/claims/*`, `/account` render inside `OwnerShell` (`72px` desktop header + `60px` mobile header + fixed `64px` 4-item mobile bottom navigation bar with safe-area padding).
- `/staff/:orgId/*` renders inside `StaffShell` (`260px` sticky desktop sidebar showing explicit organization context + `64px` top header, switching smoothly below `1024px` to a compact `60px` mobile top bar + drawer + fixed `64px` 4-item mobile bottom nav).

Desktop and mobile viewports render the **exact same React component tree and routes**—CSS responsive rules (`@media (min-width: 768px)` / `(min-width: 1024px)`) adjust headers, sidebars, and drawers cleanly without fragmenting routes or hiding essential actions.

## 2. Why frontend route guards must fail closed

A React route guard (`ProtectedRoute.tsx`) improves navigation clarity, **never** backend security. Until Phase 5.4 implements actual Django session login, current-user, and per-organization capability endpoints:

- Calling `GET /api/health/` returns only `{"database": "ready", "signed_in": boolean}`. A `signed_in: true` response cannot prove whether a user has an active account, a `staff` vs `org_admin` membership, or an assignment at a specific organization desk.
- `evaluateRouteAccess()` therefore separates `"guest"`, `"unavailable"`, and `"authenticated_unresolved"` from `"authenticated"` with verified server capabilities. Even `"authenticated_unresolved"` fails closed (`403 Access Restricted`) on protected `/owner` and `/staff/:orgId` routes.
- Staff routes additionally validate that `:orgId` is a canonical UUID and check explicit organization capability membership—never granting staff UI access solely from URL parameters.

## 3. Keeping search queries private and backend-independent landing pages

The landing page search form never sends `?q=...` inside browser navigation URLs (`navigate("/sign-in?next=%2Fsearch")`). Putting descriptions of lost valuables or serial numbers into URL query strings risks exposing sensitive user details in browser history and server access logs. Furthermore, `PublicLandingPage` stays completely functional even when Django/PostgreSQL are temporarily offline.

## 4. Same-origin `/item-images` Vite proxy & image provenance

During local development, Vite runs on `http://127.0.0.1:5174` and forwards `/api`, `/admin`, `/static`, and `/item-images` to Django on `http://127.0.0.1:8002` ([vite.config.ts](../../frontend/vite.config.ts)). Keeping requests same-origin ensures browser session cookies (`sessionid`) and `X-CSRFToken` headers forward automatically so Django enforces:

1. Public approved sanitized item photos (`/item-images/public/<revision>/<image_id>/`) return `200 image/jpeg` with `no-store` cache headers when published, and immediately return `404` once revoked or unpublished.
2. Private found originals (`/item-images/found/...`) and owner lost-report uploads (`/item-images/lost/...`) return `404` to guests and unauthorized users, and `200` only to the scoped authorized session.

Separately, external Stitch stock still-life image (`image_1.png`, SHA-256 `c1332973b5ca`) contains visible third-party branding (`KEEGO`) without an accompanying photographer license file. Phase 5.3 renders an original vector archival illustration (`ArchiveStillLifeFigure.tsx`) inside the Stitch editorial card frame until upstream photography rights are approved by the owner.

## 5. Self-test review questions

1. **Why does clicking Search on the landing page redirect to `/sign-in?next=%2Fsearch` instead of running `POST /api/v1/matching/search/` directly?**
   Django's matching endpoint requires an authenticated session + CSRF token + eligible location selection (`Phase 4.15`), and the landing page never exposes search inputs in URL query parameters or fakes unauthenticated results.
2. **If `GET /api/health/` returns `signed_in: true`, why does `ProtectedRoute` still block `/staff/<uuid>`?**
   `signed_in: true` carries no user role, active organization membership, or location assignment (`Phase 5.4` capability APIs are still unimplemented), so the UI fails closed rather than guessing staff privileges.
3. **Why test the Vite `/item-images/` proxy with a revoked image as well as a valid public image?**
   To verify the Vite proxy preserves Django's live cache headers (`no-store`) and server-side revocation check (`404`) rather than caching stale files in dev middleware.
