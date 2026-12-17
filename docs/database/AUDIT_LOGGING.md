# Audit logging

Audit records administrative history for organizations, locations, memberships and staff location assignments, plus intake, custody, publication, claim decisions, handover and tenant operational controls. The current registry contains 43 actions. AuditLog keeps the organization, actor, action, subject type, numeric subject ID, metadata and creation time. Existing User and Organization rows are protected while referenced. The subject ID is a historical reference. PostgreSQL checks it against the applicable tenant when an event is inserted. Later removal of a subject does not erase its history.

## Event registry

The Python registry defines each action's subject, the exact metadata keys and value types, and its actor policy. Every field listed below is required for that action. Actions with no keys store an empty JSON object. Inventory identifier metadata uses JSON integers between 1 and PostgreSQL's signed BIGINT maximum.

| Actions | Subject | Metadata |
| --- | --- | --- |
| `organization.created` | organization | Empty object |
| `organization.activated`, `organization.archived` | organization | `previous_status` as a registered organization status |
| `organization.suspended` | organization | `source` as `platform_operator` or `automated_policy` |
| `organization.catalog_changed` | organization | `enabled` as a boolean |
| `location.created`, `location.activated`, `location.deactivated` | location | Empty object |
| `location.updated` | location | `name_changed`, `public_label_changed` as booleans |
| `membership.created` | membership | `role` as a registered membership role |
| `membership.role_changed` | membership | `previous_role`, `role` as registered roles |
| `membership.activated`, `membership.deactivated` | membership | Empty object |
| `assignment.created`, `assignment.activated`, `assignment.deactivated` | assignment | Empty object |
| `found_report.submitted` | found report | Empty object |
| `found_report.accepted` | found report | `found_item_id` and `finder_id` |
| `found_report.rejected` | found report | `reason` as an approved rejection code |
| `found_item.received` | found item | `custody_location_id` |
| `found_item.custody_transferred` | found item | `from_location_id` and `to_location_id` |
| `found_item.private_detail_changed` | found item | Empty object |
| `claim.review_started`, `claim.risk_escalated`, `claim.evidence_requested`, `claim.independently_verified`, `claim.approved`, `claim.rejected`, `claim.approval_revoked` | claim | `risk_level` as ordinary or elevated |
| `handover.scheduled`, `handover.cancelled` | handover | Empty object |
| `handover.completed` | handover | `found_item_id`, plus both `source_report_id` and `finder_id` when the item came from an accepted finder report |
| `organization.retention_policy_changed`, `organization.inventory_exported` | organization | Empty object |
| `found_item.dispute_hold_created`, `found_item.dispute_hold_released` | found item | Positive internal `hold_id` |
| `found_item.publication_requested`, `found_item.publication_approved` | found item | Boolean `sensitive` |
| `found_item.publication_rejected`, `found_item.unpublished`, `found_item.photo_exception_approved` | found item | Approved `reason` code |
| `found_item.published`, `found_item.republished` | found item | Empty object |

Owner-report hold placement and release retain attributed history on DisputeHold itself. These reports have no single tenant. The separate direct grant is `audit.manage_owner_dispute_holds`.

Human actions require an actor. The internal automated policy suspension command is the only actorless path. It records its fixed source and only performs a permitted active-to-suspended transition. No scheduler invokes it in this phase. Future domain actions add registry entries and migrations to extend the database allowlist and subject trigger. Future value types must preserve strict allowlisting.

Claim evidence and private review notes remain outside tenant audit metadata. Metadata contains no arbitrary strings, request bodies, model snapshots, credentials, contact data, private media or claim evidence. An updated location records which fields changed. A private-detail change records the item reference only. Names, labels, discovery hints, serial numbers and notes stay out of metadata.

## Authorization and commands

- Platform provisioning and lifecycle operations require the direct Django permission `audit.manage_platform_organizations`. Provisioning requires a named active initial administrator and creates the pending organization and admin membership atomically. Activation requires an active administrator. An explicitly granted operator can recover a non-archived organization with no active administrator. Grants are made by a trusted platform operator or deployment process after checking identity. General Django staff or superuser status does not imply either special grant.
- Tenant administrators can manage locations, membership and assignment state, and the catalog flag within the explicitly selected active organization. Staff members need an assignment for operational access. An administrator cannot change their own role or membership activity. Deactivating a location or membership suppresses operational access immediately. Explicit reactivation restores access through assignments that remain active. Create retries can return existing matching records without another audit row. A changed role or conflicting location description requires the corresponding update command.
- `organization_audit_events(user, organization_id)` checks active administration in the returned query. Ordinary users and tenant staff receive no audit rows. `platform_audit_events(user, organization_id)` requires the separately granted `audit.view_platform_auditlog` permission and an explicit tenant. This exception can inspect history even when tenant access is suspended or archived. Raw ORM reads are trusted server operations. Phase 3.10 exposes scoped audit summaries through the API and a read-only tenant-admin screen. Those projections omit actor, subject IDs and metadata. [Phase 3.10 API and admin](../PHASE_3_10_API_ADMIN.md)

## Transactions and lock order

Each organization command uses `transaction.atomic()`. Authorization and domain checks run before writing. The command writes the business state and audit row synchronously. An exception aborts both, while a repeated command that makes no change produces no new event. Signals are available to future nonessential integrations. Mandatory history is part of each command. [Django transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)

Child operations acquire a shared PostgreSQL lock on the organization row. Lifecycle and catalog edits take a conflicting row lock through `select_for_update(no_key=True)`. This lets unrelated child commands from different admins run concurrently while preventing tenant suspension from racing those writes. Child commands then lock acting and target memberships in primary-key order, recheck authorization, and lock the target location and assignment when needed. The membership recheck stops a command that waited behind a revocation. The audit insert takes a shared lock on its subject. All services acquire their relevant business locks before writing the event. [PostgreSQL explicit locking](https://www.postgresql.org/docs/16/explicit-locking.html)

## Database controls and retention

- Django blocks instance updates, deletes, and normal queryset bulk mutations. The model validates action, subject scope, actor requirements and metadata before insertion. Normal audit creation happens through the corresponding domain service.
- PostgreSQL enforces a positive subject ID, allowed action/subject/JSON combinations, and actor/source consistency. An insert trigger checks subject existence and tenant scope even for direct writes. A separate trigger rejects SQL UPDATE and DELETE statements. The two timeline indexes support queries by tenant and by tenant plus subject, ordered by creation time and ID. [PostgreSQL triggers](https://www.postgresql.org/docs/16/sql-createtrigger.html)
- For a recovery event, PostgreSQL also checks the completed handover, its actor and the exact item and finder attribution. A partial unique index permits one recovery event per handover. Proof references and identity details stay outside the audit payload. An SQL writer with INSERT privileges can still submit a well-formed event using an existing actor ID. Trusted commands establish business authorization and provenance. Deployment must separate the non-owner runtime role and the migration role. For the audit table, grant the runtime role SELECT and INSERT plus sequence usage, with no UPDATE, DELETE, TRUNCATE or trigger/schema control. A table owner or superuser can change database protections.
- Phase 3.11 reports the count of aged audit and verification rows for review. Both immutable history triggers stay enabled. A future controlled purge requires explicit policy and authority, expiry and dispute-hold checks, and a protected maintenance record. Tenant hold changes, retention policy changes and inventory export use append-only audit events. [Operational controls](../PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)
