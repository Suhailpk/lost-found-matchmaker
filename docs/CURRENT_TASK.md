# Current Task

**Phase 3.7 — Claims and Evidence complete locally on `feature/core-database-models`**

Phase 3.7 lets an active account submit a claim against an eligible listed item, optionally link its own private lost report, and attach private evidence.

## Phase 3.7 deliverables

- [x] Implement Claim and ClaimEvidence with PostgreSQL tenant, ownership and active-claim constraints.
- [x] Add claimant submission, withdrawal and evidence commands, with separate owner and staff read scopes.
- [x] Validate statement and photo evidence and compensate private storage writes if the database transaction fails.
- [x] Verify direct SQL safeguards, concurrent claims, access revocation, upgrade and rollback on disposable PostgreSQL 16.
- [x] Update the architecture and record [Phase 3.7 learning notes](learning/PHASE_3_7_EXPLANATION.md).

## Next milestone

Phase 3.8 is ownership verification. The [implementation order](database/IMPLEMENTATION_PLAN.md) records its dependencies.
