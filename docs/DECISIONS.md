# Technical Decisions

## TD-001: Local Port Allocation
- **Decision:** Use `8002` for Django, `5174` for Vite/React, `55432` for PostgreSQL, and `6381` (recommended) for future Redis.
- **Reason:** Ports `8000`, `5173`, and `6380` are currently occupied by existing local containers (`jobagent_backend`, `fumus_frontend`, `fumus_redis`), which must remain untouched.

## TD-002: Modular Monolithic Architecture
- **Decision:** Keep `accounts`, `inventory`, `matching`, and `claims` as modular Django apps inside a single backend service.
- **Reason:** Simplifies local development on 8 GB RAM hardware while maintaining clean domain boundaries.

## TD-003: Deferred ML Dependencies
- **Decision:** Do not install PyTorch, CLIP, or Scikit-learn during Phase 2.1/2.2.
- **Reason:** Keeps initial setup fast and lightweight on 12 GB available disk space and 8 GB RAM; ML will be added in its dedicated phase.

## TD-004: GitHub No-Reply Commit Email
- **Decision:** Configure local `user.email` to `85439501+Suhailpk@users.noreply.github.com`.
- **Reason:** Protects personal email privacy in public commit history.

## TD-005: Environment-Variable-Driven DB & Port Defaults
- **Decision:** Use `os.getenv` / shell parameter defaults in `backend/config/settings.py`, `compose.yaml`, `start.sh`, and `frontend/vite.config.ts` while preserving default ports (`8002`, `5174`, `55432`).
- **Reason:** Keeps configuration consistent with `.env.example` without exposing backend secrets to Vite client bundles.
