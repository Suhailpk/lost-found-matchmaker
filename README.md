# Lost & Found Matchmaker

An AI-powered lost and found platform supporting **English, Malayalam, Manglish and mixed-language** search, **multimodal image-text matching**, **ownership verification**, and **item recovery**.

---

## Problem Statement

Traditional lost-and-found workflows rely on manual spreadsheets, fragmented messaging groups, or unindexed bulletin boards. Finders and owners struggle with language barriers, vague item descriptions, and verifying true ownership without exposing sensitive item details publicly.

## Proposed Solution

Lost & Found Matchmaker provides a centralized, privacy-aware platform where users can report lost or found items with photos and descriptions in English, Malayalam, Manglish or mixed language, receive ranked candidate matches, and complete structured ownership verification before item handoff.

---

## Project status

The Lost & Found Matchmaker local prototype is completed and integrated on `develop` across backend (Phases 1–4.18) and frontend (Phases 5.1–5.15, merged via [Pull Request #4](https://github.com/Suhailpk/lost-found-matchmaker/pull/4)). Django + PostgreSQL 16 enforce tenant-scoped custody, publication review, ownership verification, and atomic recovery handovers; the bilingual React + Vite SPA (*Rediscover × The Archive*, English and Malayalam) integrates authentication, owner reporting, AI multimodal search, staff inventory workflows, and accessibility/responsive compliance; and the AI engine combines local multilingual TF-IDF with pinned CPU OpenCLIP ViT-B/32 retrieval. For **local prototype and portfolio demonstration**, the system is **READY WITH DOCUMENTED LIMITATIONS**. For **production deployment**, it remains **NOT READY** due to pilot-only AI evaluation (`5/30` primary staged items, `2/4` absent-item FPR, LAION research model card), single-process rate limits, unverified local-only email recovery, external landing photography clearance (`FE-A01`), and pending manual Orca / native Malayalam copy review.

[Phase 3 summary](docs/PHASE_3_FINAL_SUMMARY.md) · [Phase 4 final readiness review](docs/ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) · [Phase 5 finalization report](docs/frontend/PHASE_5_FINALIZATION_REPORT.md) · [Phase 5.15 review](docs/frontend/PHASE_5_15_FINAL_FRONTEND_REVIEW.md) · [AI guide](docs/ai/README.md) · [Current task](docs/CURRENT_TASK.md)

---

## Technology Stack

- **Frontend:** React 19 (`react-router-dom`), Vite, TypeScript, modular CSS design tokens & self-hosted SIL OFL typography (`Fraunces`, `Manrope`, `IBM Plex Mono`, `Noto Sans Malayalam`) with CSS-only motion
- **Backend:** Django, Django REST Framework, Django Session Authentication & CSRF protection
- **Database:** PostgreSQL 16 (via Docker Compose)
- **Architecture:** Modular Monolith (`accounts`, `organizations`, `inventory`, `claims`, `audit`, `operations`, `matching`)
- **AI experiments and inference:** NumPy, SciPy, scikit-learn, CPU PyTorch, pretrained LAION/OpenCLIP ViT-B/32, JupyterLab

---

## Architecture Overview

```text
lost-found-matchmaker/
├── backend/
│   ├── config/        # Django settings, URLs, ASGI/WSGI
│   ├── accounts/      # Custom User model & session auth
│   ├── organizations/ # Tenants and site assignments
│   ├── audit/         # Protected event history
│   ├── operations/    # Holds, retention and restricted exports
│   ├── inventory/     # Lost & found item models and APIs
│   ├── matching/      # Multilingual multimodal retrieval & API
│   └── claims/        # Ownership verification and recovery
├── frontend/          # React + Vite + TypeScript SPA (port 5174 -> proxies to 8002)
├── docs/              # Shared AI agent context, architecture, decisions, progress
├── compose.yaml       # PostgreSQL 16 container (port 55432)
├── setup.sh           # First-time local environment setup
└── start.sh           # Start DB, Django (8002), and Vite (5174)
```

---

## Development Roadmap

1. **Phase 2.1:** Ubuntu development environment setup & verification *(Completed)*
2. **Phase 2.2:** Project initialization, Git/GitHub setup & shared agent docs *(Completed)*
3. **Phase 3:** Core domain models, session-authorized service APIs and readiness review *(completed)*
4. **Phase 4:** Multilingual multimodal AI matching and evaluation ([4.1–4.18 roadmap](docs/ai/IMPLEMENTATION_PLAN.md), completed and integrated into develop with limitations)
5. **Phase 5:** Frontend development and end-to-end integration ([5.1–5.15 roadmap](docs/frontend/FRONTEND_IMPLEMENTATION_PLAN.md), **completed and integrated into `develop`** via PR #4 `1503b91` with **522 / 522** passing post-merge automated checks across bilingual EN/ML accessibility, CSS-only motion, and isolated PostgreSQL + OpenCLIP Playwright E2E coverage)

---

## Local Setup Instructions

### Prerequisites
- Ubuntu 24.04+ (or compatible Linux)
- Python 3.12+, Node.js 20+, npm 10+
- Docker & Docker Compose v2

### Setup & Run
1. Clone the repository and enter the project directory:
   ```bash
   git clone https://github.com/Suhailpk/lost-found-matchmaker.git
   cd lost-found-matchmaker
   ```
2. Run the setup script (generates `.env`, starts PostgreSQL on port `55432`, creates `.venv`, installs Python & Node dependencies, runs migrations, and builds frontend):
   ```bash
   bash setup.sh
   ```
3. Start the development servers (Django on `http://127.0.0.1:8002`, Vite on `http://127.0.0.1:5174`):
   ```bash
   bash start.sh
   ```

## AI experiments

Run `bash experiments/setup_ai.sh` and `bash experiments/start_jupyter.sh` from the repository root. Select **Lost & Found Matchmaker AI** and use the authenticated local URL. [Setup, security and smoke checks](docs/ai/PHASE_4_4_ENVIRONMENT.md). The dataset remains pilot-ready only. Follow the pinned [model recipe](experiments/selected_model_recipe.json) and [hardware instructions](docs/ai/HARDWARE_AND_DEPENDENCIES.md) before provisioning local artifacts. Model weights, source photos and manifests are intentionally omitted from Git.


## Running local matching

With the database and approved model artifacts available, use the local pilot launcher in place of the ordinary backend process. Stop or avoid duplicate instances of this project's backend on port 8002.

```bash
bash experiments/setup_ai.sh
bash experiments/start_matching_backend.sh
```

The API requires a signed-in Django session, valid CSRF token and eligible location UUIDs. Publish an approved fixture and refresh versioned gallery embeddings through the documented management command:

```bash
.venv-ai/bin/python backend/manage.py refresh_embeddings --help
```

Use the [matching API contract](docs/ai/MATCHING_API_CONTRACT.md) for JSON text, multipart photo or combined searches and saved-report requests. The default policy is v4.14; v4.16 is the explicitly selected frozen pilot evaluation policy. Both are provisional. No raw query results are persisted, original photos remain private, and users submit claims separately for staff verification.

## Measured pilot evidence

The committed [evaluation](docs/ai/PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md) and [optimization](docs/ai/PHASE_4_17_PERFORMANCE_OPTIMIZATION.md) reports describe separate calibration, diagnostic and held-out cohorts. Four of four independently captured held-out image queries (two physical objects) retrieved the correct item. The corrected authored diagnostic obtained 9/10 Top-1 and Top-3, with 2/4 false acceptances on absent-item queries (50%, above the <=10% goal). The original primary data requirement remains 5/30; 25 distinct staged objects are missing. The previous warm combined p95 was 492.19 ms (20 requests) on the local CPU pilot. [Final review and updated measurements](docs/ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).

Portfolio description: a Django/PostgreSQL and React scaffold with multilingual multimodal retrieval, versioned pretrained CLIP embeddings, reproducible notebooks, measured CPU optimization and privacy-aware human-controlled recovery workflows. Local demonstration is via the authenticated APIs. Production requires further independent evaluation, final threshold approval, operational security controls and documented licensing obligations.

## Frontend design and roadmap

The approved `matchmaker.` *Rediscover × The Archive* Stitch design includes 40 desktop and 40 mobile references consolidated into 22 original responsive React route templates plus four Phase 5.4 additions ([ROUTE_MAP.md](docs/frontend/ROUTE_MAP.md)). The local Stitch ZIP and `.stitch-reference/` directory remain ignored.

- **Production Public Route (`http://127.0.0.1:5174/`):** Editorial public landing page inside `PublicShell`, using centralized tokens, self-hosted OFL typography (`Fraunces`, `Manrope`, `IBM Plex Mono`, `Noto Sans Malayalam`), responsive navigation, fail-closed auth routing (real `/sign-in` and current session capability guard), and original vector archival still-life visual pending external photography license review.
- **Dev-Only Previews & Diagnostics (excluded from `vite build`):**
  - Component Gallery: `http://127.0.0.1:5174/?gallery=1`
  - Owner Shell Layout Preview: `http://127.0.0.1:5174/__dev/preview/owner`
  - Staff Shell Layout Preview: `http://127.0.0.1:5174/__dev/preview/staff`
  - Connection Diagnostics: `http://127.0.0.1:5174/__dev/diagnostics` (or `/?diagnostics=1`)
- **Testing, E2E & Bilingual Localization:** `cd frontend && npm test` (`96/96` Vitest + `axe-core` across `16` files) and `cd frontend && npm run test:e2e` (`9/9` isolated Chromium Playwright E2E tests against disposable PG16 `55444` and real CPU OpenCLIP, alongside `353` Django, `15` dataset, `8` pretrained, and `41` AI/ML tests — **`522/522` post-merge automated checks**). [Phase 5 finalization report](docs/frontend/PHASE_5_FINALIZATION_REPORT.md) · [Phase 5.15 final frontend review](docs/frontend/PHASE_5_15_FINAL_FRONTEND_REVIEW.md) · [Frontend architecture](docs/frontend/FRONTEND_ARCHITECTURE.md) · [E2E testing guide](docs/frontend/E2E_TESTING_GUIDE.md) · [Motion design system](docs/frontend/MOTION_DESIGN_SYSTEM.md) · [Component catalogue](docs/frontend/COMPONENT_CATALOGUE.md) · [Frontend roadmap](docs/frontend/FRONTEND_IMPLEMENTATION_PLAN.md)

- **Accounts:** Visit `/sign-in`, `/register`, `/forgot-password`, `/account` or `/staff` from the local frontend. [Authentication API](docs/frontend/AUTHENTICATION_API_CONTRACT.md) · [Local setup, provisioning and recovery](docs/frontend/AUTHENTICATION_ARCHITECTURE.md) · [Phase 5.4 report](docs/frontend/PHASE_5_4_AUTHENTICATION_REPORT.md) · [Phase 5.11 report](docs/frontend/PHASE_5_11_ADMINISTRATION_REPORT.md). Recovery is local-only; tenant/platform administration stays in Django Admin (`/admin/`) until a dedicated UI is approved.

- **Owner workspace & lost reporting:** Authenticated owners manage lost-item reports (`/owner`, `/owner/reports`, `/owner/reports/new`, `/owner/reports/:reportId`) with bilingual English/Malayalam/Manglish descriptions, multi-organization location selection, draft recovery, and private JPEG/PNG reference photos. [Phase 5.5 report](docs/frontend/PHASE_5_5_OWNER_DASHBOARD_AND_REPORTING_REPORT.md).

- **AI multimodal search (`/search`) & comparison detail (`/search/match/:itemId`):** Authenticated English/Malayalam/Manglish text search, transient JPEG/PNG photo matching, combined hybrid search, and open saved-report matching via `POST /api/v1/matching/search/` using pinned OpenCLIP + TF-IDF with explicit `"No close match."` rejection, live `GET /api/v1/catalog/{item}/` re-verification, accessible multi-photo zoom gallery, session-scoped side-by-side query & candidate comparison, unavailable/`404` handling, and explicit claim entry (`/owner/claims/new?item=<uuid>`). [Phase 5.6 report](docs/frontend/PHASE_5_6_AI_SEARCH_REPORT.md) · [Phase 5.7 report](docs/frontend/PHASE_5_7_SEARCH_RESULTS_AND_ITEM_COMPARISON_REPORT.md).

- **Staff inventory, claims, custody transfer & handover release:** Assigned staff manage intake, held-item custody transfers, derivative photos, and revision-bound publication (`/staff/:orgId`, `/staff/:orgId/inventory/*`), human claim/evidence verification and reservation (`/owner/claims/*`, `/staff/:orgId/claims/*`), and pickup scheduling, cancellation/rescheduling, atomic in-person release, and owner recovery completion history (`/staff/:orgId/handovers`, `/staff/:orgId/handovers/:handoverId/release`, `/owner/handover/:handoverId`, `/owner/recovery`). [Phase 5.8 report](docs/frontend/PHASE_5_8_STAFF_DASHBOARD_AND_INVENTORY_REPORT.md) · [Phase 5.9 report](docs/frontend/PHASE_5_9_CLAIMS_AND_OWNERSHIP_VERIFICATION_REPORT.md) · [Phase 5.10 report](docs/frontend/PHASE_5_10_CUSTODY_AND_HANDOVER_REPORT.md).
