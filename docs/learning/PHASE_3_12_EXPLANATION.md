# Phase 3.12 explained

A readiness review asks whether the whole system still works when we combine features. For example, a location administrator could previously close a desk holding someone's backpack. The staff would then lose access to the desk before they could return the bag. The new check makes the administrator finish intake and move or close the inventory first.

## Follow one item

1. In `config/test_operations.py`, follow `_recover_backpack`. A finder reports a bag. Staff record receipt, inspect a prepared photo and approve the actual preview. Only a separate reviewed listing makes the bag searchable.
2. Two users claim it. Staff reject one claim. The other owner still needs evidence. Approval reserves the bag and hides it. Retrying pickup returns the same completed attempt.
3. In `config/test_readiness.py`, compare the sensitive wallet. Publication and ownership are different decisions. An administrator can allow a listing with no photo. That permission says nothing about who owns the wallet. Elevated verification still needs another reviewer.
4. In `inventory/test_publication.py`, see two transactions try to withdraw the listing and approve ownership. When withdrawal wins, approval sees a held item and stops. When approval wins, withdrawal cannot undo the reservation.

## Why the fixes work

**A queryset can wait.** Python can construct a queryset before Django sends SQL. If we check an administrator's role only while constructing it, the role might disappear before the read. In `inventory/publication.py`, the database checks current admin membership or an authorized location as part of the item query. Never reuse an already evaluated result as permission for a later request.

**A lock protects the decision.** In `organizations/services.py`, the closure command locks the site, then asks whether pending reports or live items exist. Intake needs that site lock too. The second operation waits and sees what the first one committed. The service raises a validation error before recording a successful closure when work remains.

**A page can hide hundreds of database calls.** Previously a page of 25 reviews ran 25 separate photo queries. In `inventory/publication_api.py`, Prefetch loads the page's approved photos together. Each review still checks its approved tokens. The complete request went from 31 queries to 6. In `inventory/api.py`, select_related joins each report link to its one location. The 12-site detail went from 16 to 4.

**A migration test needs two starting points.** An empty database proves installation. The older schema with users, a permission and a signed session proves upgrade compatibility. Keep the same temporary signing key through the test. A different key makes an intact signed session unreadable.

## Practical interview questions

1. **What does lazy evaluation mean?** Building a queryset usually describes a future query. Iteration or calling `.exists()` executes SQL.
2. **How would you test revocation?** Construct the scoped query, revoke membership, then evaluate a fresh read and expect no unauthorized rows.
3. **Why use select_related and prefetch_related differently?** A join works well for a single related row. Prefetch batches a collection without repeating each parent in the main result.
4. **How do you detect N+1 queries?** Count statements with CaptureQueriesContext while increasing the number of child records. Assert correct output as well as a stable count.
5. **Does atomic alone prevent competing approvals?** No. Lock the shared item, recheck the state and keep a conditional unique constraint for the approved row.
6. **Why use TransactionTestCase for lock tests?** Separate connections need real transaction boundaries. A wrapping test transaction can hide setup data from another connection.
7. **How do you know a command actually waited?** Inspect PostgreSQL's pg_blocking_pids for the second connection before releasing the first transaction.
8. **Why keep model checks when the service validates inputs?** A bulk write can skip service validation. A database check still rejects invalid values. The service provides a useful error first.
9. **Why can a failed downgrade be a good result?** The old event vocabulary cannot represent later activity. Refusing it preserves the audit history.
10. **Does a sequential scan mean an index is missing?** Small tables can be cheaper to scan. Compare actual time, rows and buffer activity on representative data.
11. **Does a dispute hold make a file public?** No. It blocks premature deletion. Existing access checks still apply.
12. **Why can a high matching score never approve ownership?** Similar items look alike. Only authorized staff can evaluate private evidence and record an ownership decision.

[Results and commands](../PHASE_3_12_BACKEND_READINESS_REPORT.md) · [System summary](../PHASE_3_FINAL_SUMMARY.md)
