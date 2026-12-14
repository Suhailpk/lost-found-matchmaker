# Current Task

**Phase 3.2 — Organization Foundation complete on `feature/core-database-models`**

Phase 2 was merged into `develop` at `8eefbce00468cbbfd8b99a5013df7ede52278ef0`. The owner reviewed Phase 3.1 and confirmed seven architecture decisions. The design now has 19 V1 models including User, one V2 model and one V3 model. [Approved database design](database/DATABASE_DESIGN.md)

## Phase 3.2 deliverables

- [x] Commit the approved architecture decisions separately from implementation.
- [x] Add Organization, Location, OrganizationMembership and StaffLocationAssignment.
- [x] Enforce organization scope in PostgreSQL and provide authorization helpers for an explicitly selected organization.
- [x] Run system, migration and backend tests on disposable PostgreSQL 16. Verify reversal and reapplication.
- [x] Document usage and interview examples. [Phase 3.2 explanation](learning/PHASE_3_2_EXPLANATION.md)

## Next milestone

Phase 3.3 is the audit foundation. Use the organization model as the audit tenant and the existing User as the human actor. Add scoped membership and assignment commands with atomic audit events. [Implementation order](database/IMPLEMENTATION_PLAN.md)
