# Lost & Found Matchmaker

An AI-powered lost and found platform supporting **English, Malayalam, Manglish and mixed-language** search, **multimodal image-text matching**, **ownership verification**, and **item recovery**.

---

## Problem Statement

Traditional lost-and-found workflows rely on manual spreadsheets, fragmented messaging groups, or unindexed bulletin boards. Finders and owners struggle with language barriers, vague item descriptions, and verifying true ownership without exposing sensitive item details publicly.

## Proposed Solution

Lost & Found Matchmaker provides a centralized, privacy-aware platform where users can report lost or found items with photos and descriptions in English, Malayalam, Manglish or mixed language, receive ranked candidate matches, and complete structured ownership verification before item handoff.

---

## Project status

The core backend includes organization scopes, private inventory media, claims, ownership verification, pickup, audited write services and versioned APIs. Phase 3.11 adds retention safeguards, dispute holds and restricted inventory exports. Phase 3.11.1 adds secure found-item publication and resolves KI-012. Phase 3.12 verified 239 backend tests on PostgreSQL 16. The prototype is ready with limitations. Production deployment remains unapproved. Phase 3 has been merged into develop. Phase 4.1 defines the AI architecture and experiments on the AI feature branch. Phase 4.3 provides a pilot dataset awaiting personal-photo rights and privacy confirmation. Phase 4.4 completed the isolated CPU experiment environment. The frontend remains a development scaffold.

[Phase 3 summary](docs/PHASE_3_FINAL_SUMMARY.md) · [Readiness report](docs/PHASE_3_12_BACKEND_READINESS_REPORT.md) · [Phase 4 AI design](docs/ai/README.md) · [Capture guide](docs/ai/PHASE_4_2_CAPTURE_GUIDE.md) · [Current task](docs/CURRENT_TASK.md) · [Operational controls](docs/PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)

---

## Technology Stack

- **Frontend:** React, Vite, TypeScript, Tailwind CSS *(planned)*, shadcn/ui *(planned)*, Motion *(planned)*
- **Backend:** Django, Django REST Framework, Django Session Authentication
- **Database:** PostgreSQL 16 (via Docker Compose)
- **Architecture:** Modular Monolith (`accounts`, `organizations`, `inventory`, `claims`, `audit`, `operations`, `matching`)
- **Future ML Stack:** Scikit-learn, PyTorch, CLIP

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
│   ├── matching/      # Bilingual & multimodal matching (scaffolded)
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
4. **Phase 4:** Multilingual multimodal AI matching and evaluation ([4.1–4.18 roadmap](docs/ai/IMPLEMENTATION_PLAN.md), 4.1 completed)
5. **Later phase:** Frontend UI (Tailwind CSS, shadcn/ui, Motion) and end-to-end integration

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

Run `bash experiments/setup_ai.sh` and `bash experiments/start_jupyter.sh` from the repository root. Select **Lost & Found Matchmaker AI** and use the authenticated local URL. [Setup, security and smoke checks](docs/ai/PHASE_4_4_ENVIRONMENT.md). The dataset remains pilot-ready only.
