# Phase 5.11 Learning Guide — Administration, Role Boundaries & Route Guards

This guide explains why Phase 5.11 intentionally keeps full tenant and platform administration inside **Django Admin** and backend REST endpoints instead of inventing an unapproved React admin portal, and how React route guards and PostgreSQL/Django permission boundaries work together.

---

## 1. Why React Guards Alone Never Enforce Security

In any web application, React runs inside the user's browser—which means anyone can open developer tools or send HTTP requests directly to `/api/v1/...`.

Therefore, Lost & Found Matchmaker separates responsibilities strictly:

1. **React Route Guards (`ProtectedRoute.tsx`) — Usability Only:** Checks verified server capabilities returned by `/api/v1/auth/me/`. If a user opens `/staff/:orgId` with an invalid UUID (`invalid_org`), without an active location assignment (`forbidden`), or for another organization, React fails closed, explains what happened honestly, and offers verified recovery links (`Open owner workspace`, `Choose archive desk`, `Account & memberships`, `Return to public home`).
2. **Django & PostgreSQL Boundaries — Authoritative Security:** Every backend API endpoint and Django Admin view independently locks and checks the active session user, tenant membership (`OrganizationMembership`), active operational assignments (`StaffLocationAssignment`), and explicit platform permission codenames (`audit.manage_platform_organizations`, `audit.view_platform_auditlog`, `audit.manage_owner_dispute_holds`). Unauthorized callers receive `403` or `404` even if they craft raw HTTP requests.

---

## 2. Three Distinct Levels of Administrative Privilege

Many systems blur "staff", "org admin", and "superuser" together. Matchmaker keeps them separate so a compromise or configuration mistake in one layer does not expose another:

- **Assigned Staff (`role="staff"` + active `StaffLocationAssignment`):** Can work operationally inside the React Staff Archive (`/staff/:orgId/...`) strictly for items, claims, and pickups at their assigned locations. They **cannot** view tenant audit logs, edit locations, manage memberships, change retention days, place dispute holds, or export inventory (`404`).
- **Organization Administrator (`role="org_admin"`):** Can perform independent sensitive publication decisions on items and manage their *own* organization's settings, locations, memberships, retention floors, dispute holds, and tenant audit projection (`action`, `subject_type`, `created_at` only). However, even an `org_admin` **cannot** access another organization (`404`), **cannot** escalate or deactivate their own membership (`403`), and **cannot** open the operational React Staff Archive (`/staff/:orgId`) or export CSV rows without an active `StaffLocationAssignment`!
- **Platform Operator (Explicit `audit.*` Permissions):** Even a Django `is_superuser=True` account **cannot** provision organizations, change tenant status, bootstrap lost admins, inspect platform audit summaries, or place owner-report dispute holds unless granted explicit `audit.manage_platform_organizations`, `audit.view_platform_auditlog`, or `audit.manage_owner_dispute_holds` permissions.

---

## 3. Keeping Privileged Tools Honestly Scoped Without Fake Controls

When an exported design system (`matchmaker.`) does not yet cover tenant administration or platform provisioning screens, adding improvised React admin panels risks:

- Bypassing privacy boundaries (for instance, exposing user search directories or unredacted metadata).
- Shipping inconsistent UI that does not match approved archival design standards.

Instead, Phase 5.11 retains Django Admin (`/admin/`—already hardened with session-scoped organization selection via `OrganizationAdmin`, redacted `AuditLogAdmin`, and disabled history views) while updating `/account`, `/staff`, `StaffShell`, `ProtectedRoute`, and `NotFoundPage` so organization administrators clearly understand their exact capabilities and operational requirements.

---

## 4. Accessibility Landmark Discovery During Automated Verification

Running `axe-core` against open `Drawer` panels and multi-table pages (`StaffDashboardPage`) caught two subtle HTML Accessibility Tree rules:

- Placing `<header>` or `<footer>` elements inside a `<div>`-based modal (`Drawer` / `Dialog`) caused browsers and screen readers to expose multiple page-level `banner` / `contentinfo` landmarks while open. Replacing modal chrome headers/footers with `<div>` elements eliminated that duplicate landmark error cleanly.
- Showing two paginated sections (`Found reports` and `Publication reviews`) with identical default `aria-label="Pagination"` triggered WCAG `landmark-unique`. Adding per-instance descriptive labels makes keyboard and screen-reader landmark navigation unambiguous.
