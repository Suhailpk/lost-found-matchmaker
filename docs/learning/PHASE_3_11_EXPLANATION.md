# Phase 3.11 — Operational data controls

## Why these changes exist

A lost-and-found service can keep a record that a claim existed while removing an expired photo or confidential ownership statement. Retention is the set of rules that determines when those sensitive details are eligible for removal. A dispute hold pauses removal when the material could still be needed.

A hold points to one found item or one private lost report. Claim records link found items to their optional owner-owned lost reports. The hold can therefore protect associated evidence and files through those relationships. The foreign keys also keep the hold's subject and the people who placed or released it identifiable in the protected records.

## Walk through the code

1. **Find candidates.** `operations/retention.py` uses the closure timestamp, status and approved duration. A claim closed 29 days ago is outside the 30-day default. At exactly 30 days it becomes eligible for review.
2. **Check for a hold.** `operations/holds.py` checks the item or report and the claim links. Imagine two open disputes over a recovered bag. Releasing one still leaves the other active.
3. **Stage deletion.** The command commits a deletion request before removing storage objects. A previously saved link therefore stops working even if storage is temporarily unavailable.
4. **Recheck before deleting.** The next transaction locks the parent and checks current holds and policy again. If a hold was placed after the deletion request, the files remain in storage.
5. **Keep required history.** A closed report linked to an older claim can become a minimal stub. PostgreSQL keeps the claim's foreign key valid. Immutable verification and audit records still use their existing protections.

`operations/api.py` is the boundary for the export and hold actions. Its <code>inventory_export</code> function selects just three typed columns from the user's current tenant and custody assignments. It records the export with the existing audit service. `inventory/image_services.py` shares its hold-aware purge with the retention command and the existing manual retry command.

## What a management command does

A Django management command is a server-side operation run with <code>manage.py</code>. <code>process_retention</code> defaults to a dry run. It lets an operator see candidate counts without deleting anything. Explicit execution needs the platform setting as well as the command flag. The command walks rows in batches and reports counts if a storage failure makes a later retry necessary.

## Indexes and PostgreSQL query plans

An index can help PostgreSQL find a small range of rows without scanning every row. The existing custody index starts with organization, custody location and status. That matches a queue for a specific site and status. A general list sorted by ID may instead use the primary-key index. Each additional index costs storage and maintenance on writes.

<code>EXPLAIN (ANALYZE, BUFFERS)</code> runs the read query and reports the plan, time, and page accesses. A shared hit means a page was already in PostgreSQL's shared buffers. Look at the selected index, number of rows and buffer counts together. Unicode NFC normalization makes canonically equivalent Malayalam sequences searchable, while a literal search still depends on the words appearing together. [PostgreSQL query plans](https://www.postgresql.org/docs/16/using-explain.html)

## Interview questions

| Question | Answer |
| --- | --- |
| Why start with a dry run? | An operator can review the count for each policy before enabling data removal. |
| Why use a row lock when checking a hold? | The check stays valid while the cleanup transaction owns the same parent lock used by hold creation. |
| Can a database rollback restore a deleted file? | The database and filesystem commit separately. That is why the file is first hidden by a committed request and a missing file is safe on retry. |
| How does the project stop a released hold clearing other holds? | Each hold has its own row, and deletion checks whether any applicable hold is still active. |
| Why keep a lost-report stub? | It keeps a protected historical reference valid after removing the sensitive descriptions, times and location details. |
| How can CSV output leak data even if the query is scoped? | Old links or free-text cells can carry information outside their intended context. The export uses a fixed projection, formula escaping and a no-store response. |
| Why does an eligible preview need another check on every read? | Catalog opt-out, return, suspension or image revocation can happen after the caller saves the URL. |
| What does a sequential scan tell you? | PostgreSQL estimated reading the table was cheaper for that query shape. Measure the cost on representative data before adding an index. |

[Operational reference and benchmark](../PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)
