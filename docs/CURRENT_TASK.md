# Current Task

**Phase 3.5 — Lost Reports and Locations complete locally on `feature/core-database-models`**

Phase 3.5 adds private lost reports and a through table for choosing locations across participating organizations. Owners can create and edit drafts, open a report with at least one eligible location, and withdraw or resolve it.

## Phase 3.5 deliverables

- [x] Add LostReport and LostReportLocation with bilingual descriptions and private location hints.
- [x] Scope report and location-link access to the active owner.
- [x] Require at least one eligible selection to open and serialize location edits on the report row.
- [x] Verify PostgreSQL's last-location guard, including concurrent direct SQL removal, and test migration upgrade, reversal and reapplication.
- [x] Record the verified results and limits. [Phase 3.5 learning notes](learning/PHASE_3_5_EXPLANATION.md)

## Next milestone

Phase 3.6 is private images for found items and lost reports. The [implementation order](database/IMPLEMENTATION_PLAN.md) records its dependencies.
