# Current Task

**Phase 3.6 — Private Images complete on `feature/core-database-models`**

Phase 3.6 adds ordered photographs to found items and lost reports. Originals stay in private storage. Found-item previews are sanitized and reviewed individually before becoming eligible for public access.

## Phase 3.6 deliverables

- [x] Add ItemImage with exactly one immutable parent and a unique position within it.
- [x] Validate decoded JPEG and PNG uploads before retention and scope private reads to current authorized staff or the active lost-report owner.
- [x] Add sanitized found-item previews, explicit approval and revocation, and recheck item and tenant visibility on public reads.
- [x] Queue committed deletion requests and retry failed storage cleanup safely.
- [x] Verify the backend suite, access boundaries, and migration upgrade, rollback and reapplication on disposable PostgreSQL 16.
- [x] Document [Phase 3.6 operation and deployment limits](learning/PHASE_3_6_EXPLANATION.md).

## Next milestone

Phase 3.7 is claims and evidence. The [implementation order](database/IMPLEMENTATION_PLAN.md) records its dependencies.
