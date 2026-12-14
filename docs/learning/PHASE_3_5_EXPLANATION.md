# Phase 3.5 explained

A **lost report belongs to its owner**. It can contain English, Malayalam, or both. A **location link** records one selected location and an optional private hint. One report can cover a railway desk and an airport desk even when different organizations operate them. An organization administrator assigned to both desks still needs to be the report owner to see its private text or hints.

A draft can have no locations. Opening requires a selected active location in an active organization that has opted into the public catalog. An owner can add locations to an open report and remove a location if another eligible one remains. Later opt-out or deactivation preserves the owner's saved choices. The owner can add an eligible location or close the report.

## Why two checks?

The service checks who owns the report and whether locations are currently eligible. It locks the report row before changing status or links, so competing removals see the latest selection. The PostgreSQL constraint triggers protect the minimum stored-link count even for direct SQL. They run at transaction completion, so replacing all links in one transaction is valid if at least one remains. Direct removals that affect different links also compete to write the same report row. At PostgreSQL repeatable read, a stale writer can receive a serialization error. [PostgreSQL constraint triggers](https://www.postgresql.org/docs/16/sql-createtrigger.html), [Transaction isolation](https://www.postgresql.org/docs/16/transaction-iso.html)

| Files | Purpose |
| --- | --- |
| [Inventory models](../../backend/inventory/models.py), [report tables migration](../../backend/inventory/migrations/0003_lost_reports.py), [location guard migration](../../backend/inventory/migrations/0004_require_open_report_location.py) | Define owner reports, unique location links, date and text constraints, and the PostgreSQL commit-time guard. |
| [Lost report commands](../../backend/inventory/lost_reports.py) and [authorization](../../backend/inventory/authorization.py) | Apply owner-only access, validate eligible locations, and manage draft, open, withdrawn and resolved states. |
| [Lost report tests](../../backend/inventory/test_lost_reports.py) | Verify private access, cross-organization links, lifecycle, and concurrent removals through the service and direct SQL. |

**Verification:** 104 backend tests passed on disposable PostgreSQL 16.16. System checks, migration consistency, upgrade from Phase 3.4, trigger reversal, and full migration rollback and reapplication passed.

**Limits:** Organization and location status changes can make previously selected locations ineligible. The future matcher must recheck eligibility when it reads them. Expiration scheduling and media remain later work. Full schema reversal removes the Phase 3.5 tables, so preserve their contents before any future production downgrade.
