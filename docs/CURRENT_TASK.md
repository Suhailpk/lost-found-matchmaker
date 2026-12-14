# Current Task

**Phase 3.9 — Handover and finder event trail implemented locally on `feature/core-database-models`**

Assigned staff can schedule or cancel a pickup for an approved claim and release its reserved item at the current custody site. Completion rechecks staff scope, ownership verification, recipient and acknowledgement. The release, claim outcomes and recovery audit event commit together.

- [x] Add Handover, scoped pickup commands and database constraints for tenant agreement and duplicate release.
- [x] Verify cancellation with and without revocation, evidence and risk changes, current custody and concurrent completion.
- [x] Keep verified custody and recovery as separate events for future finder recognition.
- [x] Run the full backend suite and check migration upgrade, reversal and reapplication on disposable PostgreSQL 16.
- [x] Record the implementation and limits. [Phase 3.9 learning notes](learning/PHASE_3_9_EXPLANATION.md)

## Next milestone

Phase 3.10 covers APIs and Django admin. It can expose the scoped service commands using existing session authentication and CSRF protections after scope approval. [Implementation order](database/IMPLEMENTATION_PLAN.md)
