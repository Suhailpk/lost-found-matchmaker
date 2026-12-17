# Lost & Found Matchmaker

An AI-powered lost and found platform supporting **English and Malayalam** search, **multimodal image-text matching**, **ownership verification**, and **item recovery**.

---

## Problem Statement

Traditional lost-and-found workflows rely on manual spreadsheets, fragmented messaging groups, or unindexed bulletin boards. Finders and owners struggle with language barriers, vague item descriptions, and verifying true ownership without exposing sensitive item details publicly.

## Proposed Solution

Lost & Found Matchmaker provides a centralized, privacy-aware platform where users can report lost or found items with photos and descriptions in English or Malayalam, receive ranked candidate matches, and complete structured ownership verification before item handoff.

---

## Project status

The core backend includes organization scopes, private inventory media, claims, ownership verification, pickup, audited write services and versioned APIs. Phase 3.11 adds retention safeguards, dispute holds and restricted inventory exports. The publication workflow from held to listed remains tracked as KI-012. The frontend remains a development scaffold and AI matching is planned. [Current task](docs/CURRENT_TASK.md) · [Operational controls](docs/PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)

---

## Technology Stack

- **Frontend:** React, Vite, TypeScript, Tailwind CSS *(planned)*, shadcn/ui *(planned)*, Motion *(planned)*
- **Backend:** Django, Django REST Framework, Django Session Authentication
- **Database:** PostgreSQL 16 (via Docker Compose)
- **Architecture:** Modular Monolith (`accounts`, `inventory`, `matching`, `claims`)
- **Future ML Stack:** Scikit-learn, PyTorch, CLIP

---

## Architecture Overview

```text
lost-found-matchmaker/
├── backend/
│   ├── config/        # Django settings, URLs, ASGI/WSGI
│   ├── accounts/      # Custom User model & session auth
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
3. **Phase 3:** Core domain models, authentication, and item CRUD APIs
4. **Phase 4:** Frontend UI (Tailwind CSS, shadcn/ui, Motion) & bilingual support
5. **Phase 5:** Multimodal matching (CLIP / PyTorch / Scikit-learn) & ownership verification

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
