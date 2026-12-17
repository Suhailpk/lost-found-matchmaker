# Phase 3.4 explained

A **found report** says someone found an item. A **found item** says the organization has actually received it. A finder can submit a private report, including English or Malayalam text. Assigned staff confirm physical receipt to convert the report into a held item, or record direct intake when someone arrives without a report. Conversion uses a new staff description and keeps the finder’s original text on the report.

**Discovery location** answers where the item was found. **Custody location** answers where staff currently hold it. A transfer changes custody and records both location IDs in the audit log. Staff need active assignments at both sites. Serial numbers and verification notes live in a separate one-to-one row with its own staff-scoped lookup.

## Where to look

| Files | Purpose |
| --- | --- |
| [Inventory models](../../backend/inventory/models.py) and [migrations](../../backend/inventory/migrations/) | Create the four tables and PostgreSQL checks. A converted item references its report's exact organization, reviewer and receipt timestamp. Its source report is unique. |
| [Inventory services](../../backend/inventory/services.py) and [authorization](../../backend/inventory/authorization.py) | Submit, receive, review, transfer or update private details under the correct account and organization. |
| [Audit registry](../../backend/audit/events.py) and [audit migration](../../backend/audit/migrations/0003_register_inventory_events.py) | Register six inventory events and protect their payloads and tenant-specific subjects at the database level. |
| [Inventory tests](../../backend/inventory/tests.py) | Exercise permissions, database integrity, concurrent acceptance and revocation, and rollback when audit writing fails. |

Two workers can receive the same acceptance request at once. The report row lock lets the first worker record receipt, create the item, and write the audit event together. The waiting worker reads the new status and returns the same item only if still authorized. PostgreSQL's unique source report field prevents a second item even if a writer bypasses the service.

**Verification:** 86 backend tests passed on disposable PostgreSQL 16.16. System checks, migration consistency, a Phase 3.3 upgrade, rollback before new audit rows existed, and reapplication passed.

**Limits:** Transfers in this phase cover held items. Physical receipt relies on staff attestation. Publication, photos, APIs, claims, handover, matching and lost reports are later work. Once new audit events exist, the prior audit allowlist prevents a schema-only downgrade that would invalidate those rows.
