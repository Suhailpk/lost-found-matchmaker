# Known Issues & Constraints

## KI-001: Port 6380 Occupied on Development Host
- **Status:** Open (informational)
- **Details:** Port `6380` is currently bound by an existing `fumus_redis` container.
- **Workaround:** Use port `6381` (verified available) when Redis is introduced in a later phase.

## KI-002: Tight Root Disk Space (~11 GB Free)
- **Status:** Monitoring
- **Details:** Root partition (`/`) has ~11 GB free after `postgres:16` image pull and `.venv`/`node_modules` installation. Installing heavy ML packages (PyTorch/CLIP) later will require careful disk management or clearing additional caches.

## KI-003: Starter Dependencies Not Yet Installed
- **Status:** Resolved in Phase 2.4–2.6
- **Details:** `setup.sh` has been executed; `.venv/` and `node_modules/` are installed and verified locally (and excluded from Git).

## KI-004: Proposed tenant constraints require PostgreSQL verification

- **Status:** Open for Phase 3.2.
- **Details:** The design uses ordinary Django foreign keys plus selected PostgreSQL composite foreign keys. Check reversibility, ORM behavior and tenant mismatch rejection on a disposable PostgreSQL 16 database before extending the pattern.
- **Tracking:** [Implementation plan](database/IMPLEMENTATION_PLAN.md)

## KI-005: Prototype policies require production review

- **Status:** Open for production readiness.
- **Details:** The approved prototype policies cover tenant access, catalog visibility, verification, rewards, retention, V1 matching and cross-organization lost reports. Review retention limits and dispute holds before real-world deployment. Confirm risk thresholds and financial controls before enabling the relevant workflows.
- **Tracking:** [Approved decisions](database/DATABASE_DESIGN.md#confirmed-operating-decisions)
