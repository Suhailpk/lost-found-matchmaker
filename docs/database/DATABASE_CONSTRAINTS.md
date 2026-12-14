# Database constraints and access

## Database rules

| Rule | Proposed enforcement |
| --- | --- |
| Identity and required columns | BigAutoField PKs, non-null required fields and unique public UUIDs. Add FKs for all typed relationships. Optional values with a same-row check need explicit null handling because a SQL check also passes an unknown result. |
| Organization structure | Unique organization slug, location code per organization, membership per organization/user and assignment per membership/location. Organization slugs and location codes use lowercase ASCII slug characters. LostReportLocation is unique per report/location. |
| Tenant agreement | Add supporting non-partial unique pairs `(id, organization_id)` on Location, OrganizationMembership and FoundItem. Use composite FKs from StaffLocationAssignment to membership and location, FoundReport to intake and registered discovery location, FoundItem to registered discovery/current custody locations, and Claim and MatchResult to their found item. LostReport is owner-scoped. LostReportLocation uses ordinary FKs to the report and location, and Claim and MatchResult use ordinary FKs to the report. FoundItem and FoundReport still require organization when the optional FK is null. A converted FoundItem also references the source report's unique receipt tuple `(id, organization_id, reviewed_by_id, received_at)`. A pending or rejected report has no matching receipt tuple. |
| Handover agreement | Handover stores organization, found item, claim and location. Enforce `(claim_id, found_item_id, organization_id)` against Claim's unique `(id, found_item_id, organization_id)` and `(location_id, organization_id)` against Location. The location remains a record of the attempt even if custody later changes. |
| Intake and descriptions | FoundItem.source_report is unique when set. Allowed status codes are explicit. FoundReport pending has no review or receipt fields, rejected requires reviewer, review time and reason without receipt, and accepted requires reviewer, review time and receipt time without a rejection reason. Check that the accepting reviewer differs from the reporter. On each bilingual record, at least one trimmed description is nonempty. A found location must have a registered location or a nonempty discovery hint. Dates and intervals use same-row chronological checks. |
| Photos, evidence and vocabularies | ItemImage has exactly one parent. Public images require a found-item parent and nonempty derivative key. Unique positions per parent through two conditional constraints. ClaimEvidence requires text or an attachment. Validate role, visibility, event type and state codes with checks where those vocabularies are closed. |
| Duplicate active claims | Conditional unique `(found_item_id, claimant_id)` for `submitted`, `under_review`, `approved`. Terminal claims remain in history and a later application can be evaluated independently. |
| Competing approvals | Conditional unique `(found_item_id)` for `approved`. Require approver and approval timestamp together. Require them for `approved` and `fulfilled`, allow historical approval on `cancelled`, and keep them absent on other states. Check `approved_by_id IS NULL OR approved_by_id <> claimant_id`. |
| Repeat handover | Conditional unique `(found_item_id)` for `completed` across all claims, plus a conditional unique for one `scheduled` handover per item. Require completion actor, time and confirmation reference exactly when completed. |
| Versioned derived data | Unique embedding recipe code and `(image_id, model_version_id)`. Unique match result per report/item/model version/ranker version, updated on rerun. Similarity score in [0, 1] for the proposed normalized API. One V3 eligibility case per credited report. Future award persistence must enforce one grant per credited report and stage, including custody points, recovery points and optional monetary award. |

Composite FKs can be added by reversible PostgreSQL migrations alongside ordinary Django fields. In Phase 3.2, prove the migration pattern on PostgreSQL 16 and cover it with database tests. ORM relations keep their normal single-column FK and joins. Nullable composite relationships use standard `MATCH SIMPLE` behavior. Each repeated scope key is immutable after creation, with scoped lookups in the service as well. The extra unique indexes and migration maintenance are the cost of protecting crucial joins against bad writes outside the normal app path. [PostgreSQL constraints](https://www.postgresql.org/docs/16/ddl-constraints.html), [Django constraints](https://docs.djangoproject.com/en/5.2/ref/models/constraints/)

Phase 3.3 adds the `audit_event_schema`, `audit_actor_matches_source`, and `audit_subject_id_positive` checks plus insert and append-only triggers. The database enforces a same-organization subject on insert. Organization and actor FKs are protected. [Audit controls](AUDIT_LOGGING.md#database-controls-and-retention)

## Service rules

- Resolve the tenant from an authorized route and derive it and related keys on the server. Check membership, role and assignment against the current location on each staff operation. Require authorization at both locations when transferring custody. Django `is_staff` and user-provided IDs confer no tenant authority.
- Staff record physical receipt before creating a FoundItem and approve a citizen submission in the same transaction. A valid acceptance has a corresponding FoundItem. Check that approvals and releases are legitimate transitions, the item is still held, an ownership verification exists, the approving/releasing actor differs from the claimant, and a handover corresponds to the approved claim at the current custody location. Some of these require reading other rows. The same-row approver check is an additional backstop.
- Require at least one active location in an active participating organization before opening a lost report. Change links via the locked report and prevent removing the last eligible selection while open. A location later leaving the catalog is excluded from matching. Authorize the private report and all its links and images by owner. A staff member's location assignment grants no access to them. A claim can link to the claimant's report without exposing the link or report to tenant staff.
- Validate canonical codes, real-world dates, MIME/content, data sizes, normalized safe public text and the actor's ability to reference each record. Approval, manual admin actions and background jobs call the same services. Interpret ownership verification via VerificationLog under the claim lock. Recheck risk at approval and release. Require an additional authorized verifier, distinct from the primary reviewer and claimant, for high-value, suspicious or disputed claims. If risk rises after approval, block release pending independent verification. Require a reviewer distinct from the credited finder for intake and rewards.
- A check constrains facts visible in a single row. A foreign key confirms identity and agreement of stored keys. Neither proves that an item physically arrived, that an actor is currently assigned, or that a transition from an earlier state is allowed. Generic audit subject references are intentionally historical and validated when written.

## Concurrency

Use short `transaction.atomic()` commands. For Phase 3.3 commands, use a shared organization lock for child operations and a conflicting organization row lock for lifecycle and catalog edits. Lock acting and target memberships in PK order before a location and assignment, and recheck authorization after waits. Intake locks the organization in shared mode, then the staff membership and the selected report or item. It locks the required locations in PK order and the assignments before rechecking access. Future claim workflows must follow a compatible order before taking claim and handover locks. Standalone lost-report edits lock the report only. Recheck location eligibility when matching. A handover that also resolves a linked lost report locks it after the tenant-owned rows. Owner-only report commands never acquire organization locks while holding the report lock. Future custody and claim services must also lock the memberships, assignments and locations whose continued activity they depend on. A shared organization lock alone does not serialize those child-row changes. Re-read state, membership, custody and evidence after acquiring locks. Check active status after acquiring the organization lock and use narrower row locks for mutable child records. [Organization command lock order](AUDIT_LOGGING.md#transactions-and-lock-order) [Django row locking](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)

| Operation | Transaction behavior |
| --- | --- |
| Accept report | Lock organization, membership, report, intake location and assignment. Recheck state and receipt, then accept, create the item and record the audit event together. A repeated acceptance of that report can return the existing item. |
| Submit or approve claim | Lock organization and item before inspecting claim state. A duplicate submission returns an appropriate conflict or existing record for an idempotent retry. Approval records verification and reserves the item atomically. Competing applicants stay pending until a successful handover or can be reviewed if the approval is cancelled. |
| Complete handover | Lock organization, item, claims and handover. Recheck current custody, claim approval, claimant identity and proof. Complete the attempt, fulfil the winning claim, expire other live claims, return the item and write audit together. Retry the same completed operation safely. A different completion conflicts. |
| Transfer or retire | This phase transfers held items only. Lock the item and verify both location assignments. The later listing/disposition workflows extend this behavior. Cancel any approval and scheduled attempt using the regular workflow before transfer or retirement if reserved. Keep audit history and expire live claims on retirement. |

Treat database uniqueness as the final guard against competing inserts. Map only recognized uniqueness conflicts to domain errors after rollback to an inner savepoint or after leaving the outer transaction. Commit before email, image processing, AI jobs or destructive media cleanup. An after-commit callback alone lacks durable delivery. Use an outbox if the eventual feature must survive callback or worker failure. PostgreSQL transaction tests should use independent connections, with contention scenarios for duplicate claims, approvals, handovers, staff revocation and report acceptance.

## Indexes

| Path | Initial PostgreSQL index |
| --- | --- |
| Staff intake queue | FoundReport `(organization_id, intake_location_id, status, -created_at)` |
| Custody queue | FoundItem `(organization_id, custody_location_id, status, -created_at)` |
| Public listing feed | FoundItem partial `(organization_id, -created_at, -id)` where listed. Benchmark any broader public feed separately. |
| Location and staff lookups | StaffLocationAssignment partial `(location_id)` where active, LostReportLocation `(location_id, lost_report_id)` |
| Owner's lost reports | LostReport `(owner_id, status, -created_at)` |
| Claim and verification queues | Claim `(found_item_id, status, -created_at)`, Claim `(claimant_id, -created_at)`, VerificationLog `(claim_id, -created_at, -id)` |
| Audit timeline | AuditLog `(organization_id, -created_at, -id)` and `(organization_id, subject_type, subject_id, -created_at, -id)` |
| V2 candidate ranking | MatchResult `(lost_report_id, model_version_id, ranker_version, -score)` |

Account for uniqueness-owned and Django FK indexes before adding another index on the same leading key. Use actual query plans and representative bilingual data before adding trigram, full-text or vector indexes. Keep indexed keys and queue sorts aligned with read queries.

## Isolation, private media and retention

- Scope every staff queryset, filter, export, search, cache key, background job and admin action. For authenticated owners, check resource ownership and expose only their view. Use allowlisted public fields and derivatives on staff-approved listed items from active organizations with publication enabled. Cross-organization matching reads only this projection and rechecks selected active locations before returning results. A reserved or returned item is removed from public results. Use a role-restricted PostgreSQL app login. Consider row-level security as defense in depth only when connection pool tenant context, public projections, privileged jobs, database ownership and bypass behavior have been designed and tested. [PostgreSQL row security](https://www.postgresql.org/docs/16/ddl-rowsecurity.html)
- Store originals and evidence in private storage. Persist opaque storage keys. Authorize each access and issue short-lived signed URLs or stream through an authenticated endpoint. Limit MIME/types and size, inspect the contents, strip EXIF from derivatives, and keep face, serial number and contact details out of public versions. Signed URLs may be usable until expiry after revocation. Start with a short lifetime and avoid public bucket URLs or shared caches for sensitive media.
- Use PROTECT for business parents and actors with historical references. Django `on_delete` governs ORM deletion; migration tests must also verify database FK behavior. Keep historical actors connected by the stable account ID and use controlled deactivation and, where policy permits, anonymization. Schedule restricted purge of eligible leaf records and media after approved retention periods and legal-hold checks. Purge derived match results and embeddings before source media and keep a minimal stub or redacted historical row when retained references preclude removal. Archive terminal records by lifecycle and exclude them from default queues. Avoid cascading deletion of an organization's business history.
- AuditLog has ORM guards and a PostgreSQL UPDATE/DELETE trigger. Apply a compatible policy to VerificationLog when implemented. Deploy a non-owner runtime role without destructive table privileges and use separate authorized migration/retention access. Store limited structured facts and references in audit, with no evidence text, file keys, passwords or session identifiers. Retention purges require separate authority and controls. Failed actions log only permitted reason codes. Backups, audit exports and derived AI records inherit the relevant access and retention policy.

### Prototype retention defaults

Use platform-defined defaults with organization configuration bounded by approved limits for tenant-owned data. Platform policy governs owner-scoped data covering multiple organizations. Active disputes suspend deletion of affected records, media and derived data. Review these defaults before real-world deployment.

| Data | Default |
| --- | --- |
| Temporary search images | Delete after processing |
| Ownership evidence | 30 days after closure |
| Private item photographs | 90 days after closure |
| Closed lost reports | 90 days after closure |
| Chat history | 90 days |
| Verification records | 1 year |
| Minimal audit logs | 2 years |
