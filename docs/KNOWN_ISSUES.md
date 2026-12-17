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

## KI-004: Tenant composite foreign key verification

- **Status:** Resolved in Phase 3.2.
- **Details:** Verified the two assignment foreign keys on disposable PostgreSQL 16.16, including bulk and direct-SQL mismatch rejection and migration reversal and reapplication.
- **Tracking:** [Implementation plan](database/IMPLEMENTATION_PLAN.md)

## KI-005: Prototype policies require production review

- **Status:** Open for production readiness.
- **Details:** The approved prototype policies cover tenant access, catalog visibility, verification, rewards, retention, V1 matching and cross-organization lost reports. Review retention limits and dispute holds before real-world deployment. Confirm risk thresholds and financial controls before enabling the relevant workflows.
- **Tracking:** [Approved decisions](database/DATABASE_DESIGN.md#confirmed-operating-decisions)

## KI-006: Audit deployment roles and authorized retention

- **Status:** Open for deployment and retention work.
- **Details:** Provision separate non-owner runtime and migration roles before deployment. Grant the runtime audit table read and insert privileges only, with sequence usage. The append-only trigger blocks UPDATE and DELETE, while TRUNCATE and trigger/schema changes require separate privilege controls. An authorized retention process must apply the approved schedule and honor dispute holds.
- **Tracking:** [Audit database controls and retention](database/AUDIT_LOGGING.md#database-controls-and-retention)

## KI-007: Downgrading after inventory audit events exist

- **Status:** Open for deployment planning.
- **Details:** Reversing the audit registry migration reinstates the Phase 3.3 allowlist. PostgreSQL rejects that downgrade when inventory audit rows exist. The migration preserves that history. Plan a compatible schema rollback or use a forward fix once inventory has generated audit events.
- **Tracking:** [Phase 3.4 learning notes](learning/PHASE_3_4_EXPLANATION.md)

## KI-008: Location eligibility can change after a lost report opens

- **Status:** Expected lifecycle behavior.
- **Details:** Organization opt-out, suspension or location deactivation can leave an open report with no currently eligible candidates, while its owner-private links remain intact. The owner can add an eligible location or close the report. The eventual matcher must recheck eligibility at read time.
- **Tracking:** [Lost report workflow](database/STATUS_WORKFLOWS.md#lost-reports)

## KI-009: Production image storage and cleanup operations

- **Status:** Open for deployment planning.
- **Details:** Give the app a private durable volume outside web-server and static-file roots. Schedule the authorized image purge command after verifying retention and dispute-hold policy. Operators need storage reconciliation for process crashes or failures during upload compensation. Revocation controls subsequent reads. Bytes already downloaded or part of an in-progress response cannot be recalled.
- **Tracking:** [Phase 3.6 operation and deployment](learning/PHASE_3_6_EXPLANATION.md)

## KI-010: Claim evidence retention and attachment scope

- **Status:** Follow-up for release and retention planning.
- **Details:** Phase 3.7 accepts statements and bounded JPEG or PNG attachments. Additional document formats require format-specific validation. Private evidence uses a dedicated root inside the same private storage pattern as inventory images. Phase 3.11 implements dispute-aware attachment cleanup. Production scheduling and maintenance authority remain open.
- **Tracking:** [Phase 3.7 learning notes](learning/PHASE_3_7_EXPLANATION.md)

## KI-011: Verification operations and rollback boundaries

- **Status:** Follow-up for later workflows.
- **Details:** Staff classify risk using approved high-value, suspicious and disputed categories. Numerical thresholds and reviewer reassignment after loss of access require policy decisions. Release rechecks observed risk and current independence. Deployment procedure for retained handover history and dispute handling remains open. Audit migrations block downgrade when a recorded verification or handover event would become invalid.
- **Tracking:** [Phase 3.8 learning notes](learning/PHASE_3_8_EXPLANATION.md)

## KI-012: Held items have no publication command

- **Status:** Open.
- **Details:** Public catalog reads require an already listed item, an active custody location and an active organization that opted in. Intake leaves an item held. Staff do not yet have an approved command to review the public description and list the item. The Phase 3.10 workflow test sets this state on a synthetic fixture before starting the claim. Phase 3.11 measurements use synthetic listed rows. Phase 3.12 cannot demonstrate a fully service-driven path through publication while KI-012 is open.
- **Tracking:** [Phase 3.10 API and admin](PHASE_3_10_API_ADMIN.md#scope-limits)

## KI-013: Prototype retention deployment decisions

- **Status:** Open for production readiness.
- **Details:** Confirm whether any tenant-owned retention may be shorter than the platform default. Approve separate verification and audit purge authority, operating roles, backups and hold reconciliation before enabling destructive retention. Existing evidence and photo deletion requests are separately retryable. Temporary search uploads, chat and AI-derived records will need lifecycle integration when implemented.
- **Tracking:** [Phase 3.11 operational controls](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)
