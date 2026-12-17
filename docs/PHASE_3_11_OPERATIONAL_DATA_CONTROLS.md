# Phase 3.11 — Operational data controls

## Retention policy and operator entry point

`python backend/manage.py process_retention --batch-size 100` reports how many records have reached their retention threshold before checking holds. The default dry run changes neither rows nor files. Use the existing Django environment configuration to connect to the intended database. `--execute` additionally requires `OPERATIONAL_RETENTION_EXECUTION_ENABLED = True` in trusted Django settings. The default is disabled. No scheduler or deployment role is installed.

| Data | Eligibility | Phase 3.11 behavior |
| --- | --- | --- |
| Ownership evidence | 30 days from the claim's terminal transition | Hide at the threshold unless an active hold preserves authorized access. Commit a deletion request, recheck policy and holds under locks, remove any private attachment and delete the evidence leaf. |
| Found-item photographs | 90 days from return or retirement | Revoke access when staging, then remove the original and derivative and delete the image row after a second eligibility and hold check. |
| Closed owner lost reports and images | 90 days from resolution, withdrawal or expiry | Remove media and location hints. Delete an unreferenced report. If a claim or hold history protects its key, retain a stub with the stable key, owner, category, status and timestamps. Remove descriptions and loss dates from the stub. |
| Verification records | One calendar year from creation | Report the count for review. The immutable history remains preserved pending a separately approved mechanism. |
| Minimal audit logs | Two calendar years from creation | Report the count for review. PostgreSQL append-only protections remain enabled. |
| Temporary search images | After processing | Future feature. Plan immediate cleanup after processing including failed attempts. |
| Chat history | 90 days | Future feature. Confirm the retention clock when chat is designed. |
| Future embeddings and match artifacts | Affected by the source's hold and deletion policy | Future feature. Add hold-aware cleanup when derived records exist. Public image derivatives already follow their originals. |

The existing lifecycle commands set `updated_at` at each terminal transition. Retention uses it as the closure clock for existing and new rows. Staging and redaction preserve that clock. Terminal writes introduced later must preserve it or add a dedicated closure timestamp. A saved report stub remains in owner history but cannot be linked to a new claim.

Only tenant-owned evidence and found photos are configurable. Organization administrators can GET or PUT `/api/v1/organizations/{org}/manage/retention/`, passing `evidence_retention_days` and `found_photo_retention_days`. A null value inherits the platform default. The platform defaults also serve as the minimums until narrower bounds are approved. Trusted Django settings can define a lower approved minimum per field through `OPERATIONAL_RETENTION_MINIMUM_DAYS`. Values are whole positive days capped at the respective default. The current prototype does not authorize extensions or shorter live periods. If a stored override later falls below the configured floor, the stricter floor applies on the next check. Owner-owned reports and their images always follow platform policy.

The command scans in primary-key batches and uses per-record transactions. Counts disclose neither identifiers nor filenames. File errors leave queued records hidden and retryable. Missing files count as successfully removed. The existing manual image retry command handles manual requests only. It rechecks holds and cannot process a request staged by retention. A storage failure between deleting two variants can leave one already gone, so the next run retries both. This pattern does not recover bytes deleted before an operator places a hold.

## Dispute holds and access

Tenant administrators can POST an empty body to `/api/v1/organizations/{org}/manage/items/{item}/dispute-holds/` and to the same path with `{hold}/release/` appended to release that hold. The selected organization must be active. These operations create tenant audit events with the internal hold reference and no dispute narrative.

An active platform account with the explicit direct permission `audit.manage_owner_dispute_holds` can POST to `/api/v1/platform/lost-reports/{report}/dispute-holds/` and its `{hold}/release/` path. Owner report holds capture the actor and timestamp for creation and release in protected hold history. They have no tenant audit row because owner reports can span organizations. Tenant staff scope still grants no access to the private lost report.

A found-item hold protects its media, claims and evidence, plus linked owner reports. An owner-report hold also protects its linked claims and associated item media. Verification history remains protected by its append-only trigger. Multiple independent holds can coexist. Release names a single hold and has no effect on any other active hold. A released hold remains in history. Holds constrain destructive retention. They grant no media access and do not restore earlier revoked visibility.

Tenant maintenance acquires a shared organization lock, item lock, linked report locks in primary-key order, then any claim or image locks it needs. Owner-report-only operations lock the report. New claim links lock their referenced report after the found item. If a hold commits first, cleanup rechecks and skips. Cleanup holding the relevant parent lock performs its storage operation before a competing hold can commit. PostgreSQL also guards deletes of held evidence, images and reports and updates of the report redaction marker. Raw file access remains an operating system and storage-permission boundary.

Direct media URLs recheck the current account and owner or custody assignment scope. Public previews also recheck organization opt-in, active location, listed item and approved image. The URLs are private or public according to those checks and carry no cache-store permission. Bytes a client already downloaded cannot be recalled.

## Restricted CSV export

The only new export is a synchronous POST to `/api/v1/organizations/{org}/manage/inventory-export/` with an empty JSON body. It requires an active tenant administrator with an active custody assignment for each exported row, plus session CSRF. Output is capped at 1,000 rows and discloses only the item UUID, status and receipt timestamp. It is served as an attachment with no-store headers and records an audit event for the selected tenant. CSV cells with formula-leading characters are escaped. There is no evidence, report text, discovery detail, media link, storage path or account identifier in the projection.

## PostgreSQL benchmark

See [measured query plans and bilingual search results](#measured-query-plans-and-bilingual-search).

## Phase 3.12 readiness

The repository can proceed to the scoped backend readiness review. Live retention still requires approval of narrower tenant bounds, verification and audit purge authority, and operating procedures for storage, maintenance roles and backups. The Phase 3.11 search evaluation used synthetic listed rows. Phase 3.11.1 subsequently resolved KI-012 with the staff publication workflow. [Publication workflow](PHASE_3_11_1_PUBLICATION_WORKFLOW.md)

## Measured query plans and bilingual search

Ran read-only `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` after `ANALYZE` on disposable PostgreSQL 16.16. Four synthetic organizations had three locations each. The corpus had 12,000 each of found items, found reports, lost reports, lost-report location links, claims, evidence rows and verification decisions, plus 3,000 scheduled handovers. It included active and terminal records and eight recurring descriptions, including similar bags and NFC/NFD variants. Times are medians of five executions and buffers are representative shared hits for the median plan. The measured plans reported zero shared reads. Times are database execution only and vary with hardware and cache state.

| Query shape | Median ms | Hit buffers | Plan detail |
| --- | ---: | ---: | --- |
| Assigned inventory API-style by ID | 0.209 | 9 | Found item primary key scan |
| Assigned inventory by location, state and receipt date | 0.271 | 43 | `found_item_custody_queue` |
| Assigned intake API-style by ID | 0.229 | 9 | Found report primary key scan |
| Pending intake by site and date, newest first | 0.161 | 9 | `found_report_intake_queue` |
| Owner lost reports API-style by ID | 0.208 | 77 | Lost report primary key scan |
| Owner lost reports by status, date and location | 0.997 | 674 | `lost_report_owner_status` and location-pair index |
| Pending assigned claims | 4.062 | 2,836 | Custody and claim indexes with sort |
| Recent verification queue | 6.278 | 4,336 | Custody and claim indexes, then verification timeline with sort |
| Verification timeline for one claim | 0.040 | 3 | `verification_claim_timeline` |
| Scheduled assigned handovers | 9.139 | 5,336 | Custody and claim indexes, handover claim FK index and sort |
| Tenant-only inventory | 0.061 | 3 | Found item primary key scan with tenant filter |
| Evidence candidates using fixed 30-day cutoff, first 100 | 1.572 | 1,516 | Evidence and claim primary keys |
| Evidence candidates with new tenant-aware cutoff, first 100 | 2.803 | 1,323 | Evidence and claim primary keys, organization lookup |
| Closed lost-report retention candidates, first 100 | 0.738 | 159 | Lost report primary key scan |

The API-style and targeted queue rows compare query shapes on the same corpus. The tenant-aware policy comparison measures the new lookup against the fixed default, not a schema index change. No performance index was added. Existing keys serve selective queues, while the broad handover queue visits more pages to combine current custody, claim state and schedule across rows. Re-measure that query with real cardinalities before adding an index. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/16/sql-explain.html)

The search experiment ran literal case-insensitive substring queries over both description fields, with existing public item eligibility. The comparison applies NFC to both the query and the stored descriptions at read time. Both variants used sequential scans for the description predicate.

| Query | Raw matches | NFC matches | Raw / NFC median ms |
| --- | ---: | ---: | ---: |
| Black backpack with red zip | 376 | 376 | 17.780 / 24.416 |
| Blue water bottle | 372 | 372 | 9.456 / 27.123 |
| കറുത്ത ബാഗ് | 752 | 752 | 22.954 / 32.506 |
| ചുവന്ന സിപ്പുള്ള കറുത്ത ബാഗ് | 376 | 376 | 9.725 / 20.307 |
| നീല വെള്ളക്കുപ്പി | 372 | 372 | 8.351 / 18.470 |
| Black ബാഗ് | 376 | 376 | 11.918 / 25.075 |
| കോട്ട (NFC input, decomposed stored data) | 0 | 372 | 18.587 / 23.970 |
| കോട്ട (NFD input) | 372 | 372 | 7.601 / 19.490 |
| black backpack red zipper | 0 | 0 | 5.878 / 15.042 |

The broad Malayalam bag phrase found both red- and blue-zip variants. The fuller phrase narrowed the results. Normalization made composed and decomposed input equivalent and added execution cost when applied to every candidate. Literal search has no typo tolerance, translation, ranking, stemming or semantic matching. These findings inform the later matching phase. The evaluation helper is internal and has no public search endpoint.
