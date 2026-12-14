# Current Task

**Phase 3.4 — Found Item Intake and Custody complete locally on `feature/core-database-models`**

Phase 3.4 implements Category, FoundReport, FoundItem and ItemPrivateDetail. A pending report remains separate from custody. Assigned staff record physical receipt through direct intake or by accepting a report, and can transfer held inventory between locations they are assigned to.

## Phase 3.4 deliverables

- [x] Add tenant-scoped inventory models and PostgreSQL receipt and location constraints.
- [x] Add scoped submission, review, receipt, custody transfer and private-detail commands.
- [x] Write audit events in the same transaction as inventory changes.
- [x] Verify authorization, constraint enforcement, concurrent acceptance, rollback and migration compatibility on disposable PostgreSQL 16.
- [x] Record the results and known limitations. [Phase 3.4 learning notes](learning/PHASE_3_4_EXPLANATION.md)

## Next milestone

Phase 3.5 is lost reports and their cross-organization location selections. The [implementation order](database/IMPLEMENTATION_PLAN.md) records its dependencies.
