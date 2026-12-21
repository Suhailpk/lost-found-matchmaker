# Architecture — Lost & Found Matchmaker

## Architectural Style

The project follows a **modular monolithic architecture** with a clear separation between the React/TypeScript SPA frontend and the Django REST Framework backend.

## Backend Modules (`backend/`)

- `config/` — Django project settings, root URL routing, WSGI/ASGI entrypoints, and shared API and Django admin controls. The versioned API delegates writes to domain services. [Phase 3.10 API and admin](PHASE_3_10_API_ADMIN.md)
- `accounts/` — Custom `User` model (`AUTH_USER_MODEL = 'accounts.User'`) and session-based authentication.
- `organizations/` — Tenant lifecycle, locations, staff memberships and assignments, and authorization for an explicitly selected organization.
- `audit/` — Registry-validated tenant event history, scoped reads, and PostgreSQL append-only enforcement. Organization services write mandatory events in the same transaction as the business change.
- `inventory/` — Private found reports, held inventory, scoped custody operations and separate restricted item details. Owner-only lost reports can select locations across participating organizations. Item images use private storage and guarded read routes. Public descriptions and derivative URLs are tied to the current reviewed publication revision. Sensitive listings need independent tenant administrator approval. [Publication workflow](PHASE_3_11_1_PUBLICATION_WORKFLOW.md) [Image operation and deployment](learning/PHASE_3_6_EXPLANATION.md)
- `operations/` — Prototype retention review and guarded cleanup, dispute holds, bounded tenant controls and restricted inventory export. [Operational controls](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)
- `matching/` — Multilingual (English, Malayalam, Manglish and mixed-language) multimodal retrieval. Implements scoped candidate selection, lexical and paired CLIP encoders, versioned PostgreSQL embeddings, hybrid retrieval, calibrated pilot rejection and authenticated matching API. [Phase 4 AI architecture](ai/AI_ARCHITECTURE.md)
- `claims/` — Claim submission and withdrawal, claimant-side lost-report linkage, and private evidence with current-custody staff access. Assigned staff verify claims and reserve items transactionally. Assigned custodians schedule or cancel pickups and record an acknowledged release. Completion updates inventory and claims with a mandatory recovery audit event.

## Frontend (`frontend/`)

- React 19 + TypeScript + Vite 7 (`frontend/vite.config.ts` proxies `/api`, `/admin`, and `/static` to `http://127.0.0.1:8002` and serves on `127.0.0.1:5174`).
- Planned UI stack: Tailwind CSS, shadcn/ui, Motion.

## Data & Infrastructure

- **PostgreSQL 16** runs inside Docker Compose (`compose.yaml`) bound to `127.0.0.1:55432:5432` with persistent volume `pgdata`.
- **Django Session Authentication** with CSRF protection is configured as the default DRF authentication class.

## Organization isolation

Staff privileges follow their active membership in the selected active organization. Operational location access also requires an active assignment at an active location. PostgreSQL uses two composite foreign keys to ensure an assignment's organization agrees with both its membership and its location. The authorization helpers check current state before returning scoped results. Organization administrators can manage organization-wide records and read its audit history. Operational work at a site requires a location assignment. Separately granted platform permissions cover lifecycle actions and exceptional audit review. [Audit architecture](database/AUDIT_LOGGING.md) Public catalog participation defaults to disabled and catalog visibility also requires listed inventory. Cross-organization lost-report searches will read the approved public projections while keeping the owner report private. [Database design](database/DATABASE_DESIGN.md)

## Phase 3 readiness

The [final inventory](PHASE_3_FINAL_SUMMARY.md) lists 19 implemented project models and 58 versioned routes. The publication read query evaluates tenant administration and custody assignment at execution time. Location and organization lifecycle commands check for unfinished work under their existing locks. The [readiness report](PHASE_3_12_BACKEND_READINESS_REPORT.md) records tested boundaries. The [Phase 3 AI readiness assessment](AI_MATCHING_READINESS.md) is the historical starting point for Phase 4 implementation.

## Phase 4 implementation

The AI feature branch starts from the Phase 3 merge. [Phase 4 requirements](ai/AI_REQUIREMENTS.md) define independently evaluated keyword, text-image, image-image and hybrid retrieval. The [AI architecture](ai/AI_ARCHITECTURE.md) uses current approved public descriptions and sanitized images, owner-private ephemeral query processing, explicit scope filters and fresh eligibility checks before returning up to three items. The pinned CPU FP32 model and provisional policies were independently evaluated on a limited pilot. The runtime defaults to v4.14; explicit v4.16 selects the frozen pilot evaluation. The [final review](ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) documents the incomplete full evaluation and production gates. The [AI documentation index](ai/README.md) provides the authoritative plan.

The frontend currently provides only a connection-check screen. Real API-based matching to claim/handover is verified in backend tests; browser workflows require later frontend work.

## Phase 5 frontend planning

Phase 5.1 completed on feature/frontend-development from integrated develop. The React/TypeScript/Vite architecture remains unchanged at runtime. The [approved Stitch audit](frontend/STITCH_DESIGN_AUDIT.md) and [frontend architecture](frontend/FRONTEND_ARCHITECTURE.md) define responsive feature modules, 22 route templates and safe session/CSRF integration. Existing browser authentication and role APIs and guarded media proxy are documented prerequisites in [API matrix](frontend/API_INTEGRATION_MATRIX.md); implementation follows the [Phase 5 roadmap](frontend/FRONTEND_IMPLEMENTATION_PLAN.md).
