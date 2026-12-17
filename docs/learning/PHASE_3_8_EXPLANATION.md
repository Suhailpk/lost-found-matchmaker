# Phase 3.8 explained

Only staff assigned to the item's current active custody location can review a claim, and claimants cannot review their own claims. Starting review records a primary reviewer and the current risk. The primary reviewer can ask for evidence, reject the claim, or escalate it. Staff classify high-value, suspicious and disputed cases as elevated. No automatic risk score or monetary threshold is used in this phase.

An elevated claim needs a second authorized verifier. The second verifier must differ from the claimant and primary reviewer. Approval checks that the verifier still has current custody access and that no new evidence or request has made their decision stale. Claimants can see evidence request markers and add evidence, while staff notes stay private. The existing claim evidence queries continue to use current custody scope and leave the owner's linked private report out of staff results.

## Why approval is one transaction

The command locks the organization, relevant staff memberships, found item, custody location and assignments, then the claim. It checks the current workflow state and records verification, updates the winning claim and reserves the listed item. If any write fails, all these changes roll back. Two simultaneous approvals for the same item share its row lock, and the existing partial unique index gives PostgreSQL a final check on competing approvals. Reserved items drop out of the existing listing and public-image filters. [Django transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/), [PostgreSQL explicit locking](https://www.postgresql.org/docs/16/explicit-locking.html)

An assigned staff member can revoke an approved claim, including when the claimant requests cancellation. Revocation records the decision, preserves the earlier approval and returns the item to **held** so it needs review before publication again. Handover and release are outside this phase.

| Files | Purpose |
| --- | --- |
| [Claim and verification models](../../backend/claims/models.py), [schema migration](../../backend/claims/migrations/0003_ownership_verification.py), [history guards](../../backend/claims/migrations/0004_protect_verification_history.py) | Store the primary reviewer, current risk, and append-only verification history. PostgreSQL rejects conflicting actor attribution and mutations to the log. |
| [Verification services](../../backend/claims/verification.py) | Apply current-custody authorization, record decisions, approve/reject claims and reserve or unreserve items atomically. |
| [Audit registry](../../backend/audit/events.py), [claim audit migration](../../backend/audit/migrations/0004_register_claim_verification_events.py) | Record scoped review events with risk level. The audit trail carries no notes, evidence text, file keys or private lost-report links. |
| [Verification tests](../../backend/claims/test_verification.py) | Cover review roles, independent verification, stale evidence, revocation, PostgreSQL guards and concurrent approvals. |

**Verification:** All 169 backend tests passed on disposable PostgreSQL 16.16. Django system and migration checks, upgrade from Phase 3.7, guard reversal, and full Phase 3.8 schema rollback and reapplication passed. The audit migration refused a rollback that would invalidate an existing Phase 3.8 event.

**Limits:** Risk thresholds and formal reassignment of a primary review remain policy decisions. If the primary reviewer loses access, they cannot complete that review. Future handover commands must check current risk and independent authority again before release. Direct SQL writers still rely on restricted database privileges and the service for workflow sequencing. Full schema reversal removes verification history and reviewer/risk fields, so preserve those records before a production downgrade.
