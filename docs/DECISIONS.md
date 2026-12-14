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

## TD-006: Tenant membership and location scope

Use a shared PostgreSQL database and shared User identity. The proposed organizations app owns tenant membership and explicit staff-to-location assignments. Use scoped queries and authorization services, with PostgreSQL multi-column foreign keys for critical tenant and item agreement. Organization roles are independent of Django admin access. [Design and trade-offs](database/DATABASE_DESIGN.md), [Constraints](database/DATABASE_CONSTRAINTS.md)

## TD-007: Separate submission, custody, ownership and handover

Accept a public submission and confirm receipt when creating the physical inventory record. Keep discovery location distinct from custody location. Use transactional claim approval, an append-only verification log, conditional uniqueness, and a separate handover record for the final transfer. [Status workflows](database/STATUS_WORKFLOWS.md)

## TD-008: Restricted storage and historical events

Serve listings through a public field allowlist and approved image derivatives. Keep originals, evidence and identifying details access-controlled. Use tenant-scoped audit events for operational history and finder attribution. Defer matching persistence and reward workflow models to later releases. [Design and trade-offs](database/DATABASE_DESIGN.md)
