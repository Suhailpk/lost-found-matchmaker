# Phase 3.7 explained

A **claim** is a registered user's application to recover a found item. It takes its organization from the item. Someone can optionally link a lost report they own. An item can have several claimants, while the database allows each person only one active claim for that item. A withdrawn claim stays in history and frees that person's active slot. [PostgreSQL partial indexes](https://www.postgresql.org/docs/16/indexes-partial.html)

The database checks two distinct relationships. The item's ID and organization must match, and a linked report's owner ID must equal the claimant ID. That second check preserves privacy for reports that can span several organizations. Staff see their assigned claim and evidence through the item's current custody location. The staff projection omits the private report link and file storage keys. A staff member can access their own claim as a claimant.

## Evidence and rollback

The claimant can supply a nonblank statement, a validated single-frame JPEG or PNG attachment, or both. Statements are limited to 4,000 characters. Attachments reuse the 8 MiB byte limit and decoded dimensions and pixel limits from item images. They are stored under opaque keys in `PRIVATE_CLAIM_EVIDENCE_ROOT`, which defaults to the ignored `backend/private/claim-evidence` directory. The server checks claim and evidence scope before opening a file handle. There is no evidence URL or new HTTP entry point in this phase.

Submitting uses an item lock to check up-to-date listing and custody eligibility. The PostgreSQL unique index still decides conflicts. Evidence append and withdrawal both lock the claim. The private-file helper removes a new file if the command fails before committing the evidence row. A process crash or a failed compensating delete can leave an orphaned private file. See the existing [private storage deployment notes](PHASE_3_6_EXPLANATION.md#storage-and-deletion).

| Files | Purpose |
| --- | --- |
| [Claim and evidence models](../../backend/claims/models.py), [initial migration](../../backend/claims/migrations/0001_initial.py), [relationship guards](../../backend/claims/migrations/0002_protect_claim_relationships.py) | Define claim statuses, uniqueness, tenant and owner safeguards, and immutable identity links. |
| [Lost-report owner key](../../backend/inventory/migrations/0007_lost_report_owner_key.py) | Supports the composite reference from a claim to an owner-private report. |
| [Commands](../../backend/claims/services.py), [read scopes](../../backend/claims/authorization.py), [private evidence storage](../../backend/claims/evidence_storage.py) | Submit and withdraw, append evidence, and read claims and attachments under the correct scope. |
| [Tests](../../backend/claims/tests.py) | Verify concurrent submissions, owner linkage, scoped evidence, validation, and storage rollback. |

**Verification:** All 149 backend tests passed on disposable PostgreSQL 16.16. Django checks, migration consistency, Phase 3.6 upgrade, guard reversal with existing rows and a fixture file, and full Phase 3.7 rollback and reapplication passed.

**Limits:** JPEG and PNG are the implemented attachment formats. Additional document formats need a validation decision before support is added. Apply the existing evidence retention schedule and dispute holds through future authorized maintenance. Verification, item reservation and handover remain later phases. Full schema downgrade removes claim/evidence rows and leaves storage external, so preserve associated files and data before a real downgrade.
