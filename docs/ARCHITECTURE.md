# Architecture — Lost & Found Matchmaker

## Architectural Style

The project follows a **modular monolithic architecture** with a clear separation between the React/TypeScript SPA frontend and the Django REST Framework backend.

## Backend Modules (`backend/`)

- `config/` — Django project settings, root URL routing, WSGI/ASGI entrypoints.
- `accounts/` — Custom `User` model (`AUTH_USER_MODEL = 'accounts.User'`) and session-based authentication.
- `inventory/` — Lost & found item listings, metadata, and media references (scaffolded).
- `matching/` — Bilingual (English/Malayalam) search and multimodal image-text matching logic (scaffolded; ML models deferred to later phases).
- `claims/` — Ownership verification and item recovery workflows (scaffolded).

## Frontend (`frontend/`)

- React 19 + TypeScript + Vite 7 (`frontend/vite.config.ts` proxies `/api`, `/admin`, and `/static` to `http://127.0.0.1:8002` and serves on `127.0.0.1:5174`).
- Planned UI stack: Tailwind CSS, shadcn/ui, Motion.

## Data & Infrastructure

- **PostgreSQL 16** runs inside Docker Compose (`compose.yaml`) bound to `127.0.0.1:55432:5432` with persistent volume `pgdata`.
- **Django Session Authentication** with CSRF protection is configured as the default DRF authentication class.
