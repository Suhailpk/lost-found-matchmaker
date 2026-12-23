# Phase 5.15 Explanation — How the Frontend, Backend, Database, and AI Fit Together

## Why Phase 5.15 Exists
Building every screen one milestone at a time makes sure individual pages work. Phase 5.15 steps back and audits the *entire* house after the wiring, plumbing, paint, and bilingual signs are up—checking whether anything slipped between phases, making sure all promises to users stay honest, confirming all tests run after the very last edit, and packaging a clean pull request for the owner to review before merging into `develop`.

---

## 1. The Four Working Layers of Lost & Found Matchmaker

```text
+-------------------------------------------------------------------+
| 1. React + TypeScript SPA (frontend/, Vite :5174)                 |
|    - PublicShell, OwnerShell, StaffShell (EN <-> ML instant toggle) |
|    - Fail-closed routes, no tokens in Web Storage, CSS-only motion |
+-------------------------------------------------------------------+
                  | Same-origin JSON / Multipart / Media Proxy (/api/v1/, /item-images/)
                  v
+-------------------------------------------------------------------+
| 2. Django REST API & Auth Layer (backend/, :8002)                 |
|    - Session cookies + CSRF, organization & location scoping       |
|    - EXIF stripping, upload caps, separation of duty, audit logs   |
+-------------------------------------------------------------------+
        |                                       |
        v                                       v
+-------------------------------+   +-------------------------------+
| 3. PostgreSQL 16 (:55432)     |   | 4. Multilingual Hybrid AI     |
| - 21 models / 30 public tables|   | - EN / ML / Manglish cleanup  |
| - CHECKs, PROTECT FKs, triggers|  | - TF-IDF + CPU OpenCLIP ViT-B |
| - Stored 512-D ItemEmbeddings |   | - Max 3 matches / "No close   |
+-------------------------------+   |   match." rejection gate      |
                                    +-------------------------------+
```

---

## 2. Two Real Bugs Caught Only at Final Review

Even after `522` unit and integration checks existed in Phase 5.14, our final Phase 5.15 audit surfaced two realistic details:

1. **A bilingual edge case in the staff workspace bar (`DEF-515-01`):** Every page inside `/staff/:orgId` translated into Malayalam cleanly, *except* the surrounding frame badge (`"Assigned staff"` / `"Organization administrator"`) in `ScopedStaffShell` inside `AppRoutes.tsx`. Connecting that shell directly to the existing translation keys fixed it across every staff route in one stroke.
2. **A subtle UI refresh ordering bug during handover rescheduling (`DEF-515-02`):** In `StaffHandoversPage.tsx`, when staff cancelled or rescheduled an appointment, the React dialog closed and announced `"Appointment rescheduled cleanly."` a split second *before* the ledger finished fetching the updated PostgreSQL rows. Waiting for `await loadHandovers(true)` first guarantees users never briefly see stale `"Scheduled"` status right after seeing a success banner.

---

## 3. Why Separate Readiness Verdicts Matter

A common software mistake is giving a single green `"READY"` badge to an entire prototype. In this project, different layers genuinely sit at different maturity stages:

- **Prototype & Portfolio Demonstration:** **READY WITH DOCUMENTED LIMITATIONS** — Every core workflow from reporting a lost item in Malayalam/English to AI multimodal matching, staff intake, EXIF sanitization, dual-reviewer sensitive publication, private claim evidence, and atomic in-person item handover works end-to-end against PostgreSQL 16.
- **Production Deployment:** **NOT READY** — And saying that clearly is good engineering. Production requires distributed multi-worker rate limiting (instead of process-local memory), real verified email delivery, HTTPS deployment termination, external stock photo license clearance (`FE-A01`), native Malayalam proofreading, an interactive Orca screen-reader session, and a larger calibrated dataset beyond the current 5/30 primary items.

---

## 4. Safe Git Workflow (Why Stop at PR Creation)

Instead of pushing directly onto shared `develop`, Phase 5.15 updates documentation, runs all **`522` automated checks** after the final code edit, pushes cleanly to `feature/frontend-development`, and opens a pull request targeting `develop`. That gives the project owner one clear diff, reproducible test evidence, and explicit control over when `feature/frontend-development` merges into `develop`.
