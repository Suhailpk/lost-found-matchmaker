# Phase 3.12 backend readiness review

**Verdict — READY WITH LIMITATIONS for the prototype.** The tested foundation can support a separate matching experiment. Production deployment remains unapproved. No AI, UI, dependency, schema, deployment or live-data changes were needed.

## Baseline and scope

The clean local and remote `feature/core-database-models` branch started at `34705a0f9c4eb68e03b059792c4397078ed2b521`. Git ancestry confirmed Phase 2 merge `8eefbce00468cbbfd8b99a5013df7ede52278ef0`. Before edits, the reported 228 tests passed again in 44.829 s. See the [final inventory](PHASE_3_FINAL_SUMMARY.md) and [issue register](KNOWN_ISSUES.md).

| Review | Finding, impact and disposition |
| --- | --- |
| 3.1 design | The model count omitted PublicationReview and DisputeHold. Corrected the dictionary, ERD, proposed indexes and release counts. |
| 3.2 organizations | **High, fixed.** Archiving could strand live operations permanently. Deactivating an intake or custody site could also strand work. Both commands now check pending intake and live custody under the existing parent lock. Archive additionally checks active claims and scheduled pickups. Suspension still works. |
| 3.2 and 3.10 inputs | **Medium, fixed.** Uppercase location codes reached a PostgreSQL check and raised an unhandled IntegrityError. The service now returns a field validation error via HTTP 400. The database guard remains. |
| 3.3 audit | Reviewed typed schemas, mandatory writes, subject checks, exceptional grants and downgrade safety. No generic mutation route. Database owner and TRUNCATE privileges remain deployment boundaries. |
| 3.4–3.6 inventory | Checked receipt versus submission, transfers, private cross-tenant owner selections, minimum open links and original/derivative separation. Fixed repeated location queries on owner detail. |
| 3.7–3.9 recovery | Checked claim ownership, evidence freshness, primary and independent reviewers, release acknowledgement and idempotent recovery. Risk classification and recipient checks depend on trained humans. |
| 3.10 API/admin | Session and CSRF checks, explicit fields, current roles, selected tenant and read-only records tested. Built-in user/permission administration is a trusted administrative boundary. Grant it sparingly. |
| 3.11 operations | Checked hold propagation, protected report stubs, retries, evidence expiry and CSV scope. Retention execution stays off. KI-013 remains open. |
| 3.11.1 publication | **High, fixed.** A lazy queryset constructed as an admin could still see items after revocation. Admin membership and assigned-location alternatives now run inside the item query. Existing evaluated data cannot be recalled. Fixed the pending queue's per-review photo lookup. KI-012 remains resolved. |

### Architecture and maintainability

The seven project apps share one database. Views parse allowlisted inputs and project responses. Services own writes, role checks and transaction boundaries. Model checks and versioned SQL enforce durable invariants. The shared endpoint wrapper maps known scope, permission and validation errors. Unexpected database errors remain visible to operators. Matching contains only the scaffold. `pip check` found no broken requirements. All four direct backend dependencies serve existing paths.

Cross-app imports deserve care. Image cleanup and evidence visibility defer imports of retention helpers, and claim verification uses inventory custody locking. Startup, URL loading and test discovery succeeded. Keep these dependencies narrow. Several empty generated views and unused scaffold imports remain harmless. Repeated test setup across domains and underscore-prefixed helpers shared between apps are low-priority maintenance debt. No package or large refactor was justified. The two ordinary recovery tests now share the same session workflow.

## Validation record

Ubuntu 24.04.5, Python 3.12.3 in the existing virtual environment, Django 5.2.20, PostgreSQL 16.16, Node 20.20.2, npm 10.8.2 and Vite 7.3.8. A dedicated Docker container used a loopback-only random port, 384 MiB tmpfs data limit and 32 MiB shared buffers. Both private storage roots and the build output were temporary. Use freshly generated test settings, an isolated database and a stable signing key across migration checks. Never point these procedures at an existing development database.

| Check | Executed result |
| --- | --- |
| Fresh `python manage.py migrate --noinput` from backend | 49 migrations on empty PostgreSQL. Health and introspection succeeded. |
| Upgrade | Extracted only `backend` via `git archive` of the verified Phase 2 merge. Ran its 19 migrations, seeded two accounts with opposite active flags, a shared group, a permission and a signed session. Current code applied 30 migrations. IDs, usernames, synthetic emails, flags, memberships, permission and session payload survived. |
| Reverse and reapply | On the upgraded auth-only fixture, inspected a 30-step reverse plan via MigrationExecutor targeting zero for operations, audit, claims, inventory and organizations. All 19 baseline migrations remained. Reapplied all 30, checking baseline data after each direction. |
| Populated downgrade | On separate populated data, `manage.py migrate audit 0006 --noinput` failed as expected on `audit_event_schema`. All 234 events including 31 publications remained and `migrate --check` stayed current. No trigger bypass. |
| Django | `check` clean. `makemigrations --check --dry-run` found no changes. `migrate --check` found no pending migrations. |
| Deployment | `check --deploy` with debug off reported security.W004, W008, W012 and W016. Configure HSTS after HTTPS rollout, HTTPS redirect, and secure session and CSRF cookies for deployment. Local HTTP settings were preserved. |
| Backend | `python manage.py test --noinput -v2` passed 239/239 in 37.194 s, zero failures, errors or skips. This includes the workflows below. A separate repeat of the nine concurrency test classes passed 22/22 in 10.167 s. These are already in the total. |
| Frontend smoke | `npm run build -- --outDir <temporary-directory>` ran `tsc --noEmit` and the Vite build, 28 modules. Vite correctly left the external output directory uncleared. No UI edits or browser acceptance testing. |
| Live HTTP smoke | Started only temporary `runserver --noreload` and Vite processes with port overrides on loopback. Direct port 37281 and proxy port 43831 both returned HTTP 200 at `/api/health/` with database ready and signed_in false. The normal development ports were unused by this exercise. |

The first reversal harness rotated the signing key between shell runs, so its session check failed. A complete rerun on a new empty database with one ephemeral key passed. The first eight focused tests produced three failures and two errors. They exposed the closure, stale scope, query growth and invalid-code defects. One test tried claiming after changing an approved photo, which correctly withdrew the listing. Its fixture now submits before the photo change. All eight then passed. No existing assertion was dropped.

### Repeating the targeted checks

Use the existing virtual environment in `backend/` with POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, DJANGO_SECRET_KEY, PRIVATE_ITEM_IMAGE_ROOT and PRIVATE_CLAIM_EVIDENCE_ROOT supplied for a **disposable** instance. The normal test runner creates and drops a separate test database. The migration exercises above also need independent empty databases. Do not use the persistent Compose volume.

```bash
python manage.py test --noinput -v2 \
  claims.tests.ConcurrentClaimTests claims.test_verification.ConcurrentApprovalTests \
  claims.test_handover.HandoverConcurrencyTests inventory.test_item_images.ImageConcurrencyTests \
  inventory.test_lost_reports.ConcurrentLostReportTests inventory.test_publication.PublicationConcurrencyTests \
  inventory.tests.ConcurrentIntakeTests operations.tests.RetentionConcurrencyTests \
  organizations.test_services.OrganizationCommandConcurrencyTests
```

The workflow tests are included in the full suite under `config.test_readiness` and `config.test_operations`. The first is also the regression check for constant query counts. Documentation validation compared the app registry, URL resolver, audit actions and overall ER diagram entity count and checked local file links, table widths and code fences. It did not render diagrams in GitHub.

### PostgreSQL inspection

Queried public-schema catalogs `pg_tables`, `pg_index`, `pg_constraint`, `pg_trigger` and migration history. The 28 tables include framework, join and migration tables. Found 142 valid indexes including 12 partial, 28 primary keys, 36 unique constraints, 47 checks, 72 foreign keys including 11 composite, two constraint-trigger entries and 23 enabled non-internal triggers in total. No invalid indexes or unvalidated constraints. UUIDs identify client-addressed records. Internal numeric joins and protected parents preserve history.

Bulk, raw SQL and queryset tests bypass application validation for assignment scope, receipt identity, owner links, open-report location minimum, listed-item guards, photo parent and keys, competing approvals, release uniqueness, hold deletion, audit schema and immutable histories. Services still establish actor authority, physical receipt, evidence quality and the permitted transition. Database row checks alone cannot establish these facts.

All Phase 3 migration operations declare reverse support. Reversing table creation destroys those tables. Inventory 0011 deliberately moves legacy listings to held and reversing it also withdraws listings. It cannot reconstruct publication approval. Old audit schemas reject newer event types. Never treat schema reversal as data recovery. Prefer a compatible forward fix with retained history, and back up private storage and the database together.

## Workflow and contention evidence

| Scenario | Evidence and outcome |
| --- | --- |
| A. Ordinary recovery | `config.test_operations.OperationsTests` runs finder report, assigned receipt, synthetic photo upload and moderation, reviewed backpack publication, two claimants, written evidence, incorrect claim rejection, genuine approval, catalog withdrawal, pickup and retry. One recovery event. The original alternate case still expires an undecided competitor. |
| B. Sensitive item | `config.test_readiness.ReadinessTests` denies ordinary publication, obtains independent administrator exception and approval, serves reviewed Malayalam with no photograph, denies premature approval and self-verification, then independently verifies and completes elevated release. |
| C. Withdrawal | Mandatory reason, immediate catalog and old preview 404, fresh review and new reachable preview. Pending claim and evidence survive. |
| D. Retention | Withdrew a real synthetic claim. Hold blocked removal at 30 days. Release still excluded it one microsecond early, then permitted deletion at the cutoff in temporary storage. Separate tests cover retry, multiple holds and immutable records. |
| E. Tenant separation | One account with assignments in two tenants and admin rights in one got separate inventories. Wrong-tenant claim, original, audit and export reads failed. Admin selection and account disablement were rechecked. |

Independent PostgreSQL connections competed on submissions by one or two users, different approvals, both orders of approval versus withdrawal, duplicate handover, photo removal, custody transfer, catalog opt-out, assignment and membership revocation, intake versus closure and hold versus cleanup. Publication tests poll `pg_blocking_pids` to prove waiting. Other tests use barriers or transaction coordination. No deadlock or intermittent failure was observed in these runs. Injected audit failures rolled back intake, publication, approval and handover. This is bounded contention coverage, not sustained load testing.

## Performance

The [Phase 3.11 benchmark](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md#measured-query-plans-and-bilingual-search) used 12,000 synthetic items before publication review was implemented. It found the broad scheduled queue most expensive at 9.139 ms. The following smaller run uses real publication commands and measures a different workload.

Start with `claims.tests.ClaimFixtures.create_fixtures()` on disposable storage. At the first custody site receive 60 more items, prepare and approve one synthetic PNG derivative each and request review. Leave 30 pending and publish 30 through a separate admin. Submit one claim and statement per new publication. Leave ten submitted, request evidence on ten and approve and schedule ten. This gives 61 items, 21 listed including the initial fixture, 30 claims, 20 verification decisions and 234 audit events. Link 12 additional active locations to the owner's report. Run ANALYZE. On the same records compare the baseline and current views using Django Client and CaptureQueriesContext, with login outside capture, one warm-up and five timed requests per path. Times are local median milliseconds including request processing. Query counts are the more reliable comparison.

| Request | SQL before → after | Median ms before → after |
| --- | ---: | ---: |
| Assigned publication reviews, limit 1 | 7 → 6 | 29.63 → 21.84 |
| Assigned publication reviews, limit 25 | 31 → 6 | 73.47 → 25.93 |
| Owner report detail with 12 locations | 16 → 4 | 21.46 → 13.63 |

The queue batches approved photos, checking each review's token set. The report joins links to locations, with a batch prefetch for lists. A regression test compares query growth at one, two and three children. The public catalog used three statements. Assigned items, claims, pickups and tenant audit used five each. API lists default to 25 and cap at 100. Exports cap at 1,000. Embedded child lists and deep offsets may grow expensive. Reassess with deployment traffic.

For each main queryset, take 25 rows and run `query.explain(format="json", analyze=True, buffers=True)` five times. Below are the median execution plan and its shared buffer hits. Shared reads were zero. These SQL times exclude authentication, separate prefetch queries and rendering.

| Read shape | Rows | ms | Hits | Plan observation |
| --- | ---: | ---: | ---: | --- |
| Public items by PK with review and category | 21 | 0.389 | 29 | Location and review indexes with small table scans |
| Assigned held items at one site, receipt cutoff, newest created first | 25 | 0.160 | 7 | Small inventory scan |
| Assigned submitted claims by PK | 10 | 0.204 | 8 | Claim and custody scans |
| Assigned verification log by descending time | 20 | 0.295 | 58 | Scoped joins and ordering |
| Pending publication reviews by PK | 25 | 0.582 | 14 | Tenant membership and item checks |
| Assigned scheduled pickups by scheduled time | 10 | 0.179 | 9 | Handover and claim scans |
| Tenant audit by descending time and ID | 25 | 0.098 | 6 | audit_org_timeline |
| Due evidence by PK | 10 | 0.082 | 3 | Hash joins to claims and policy |

For the last row only, add ten competing claims with evidence, withdraw them through the service, ANALYZE again and evaluate the cutoff 31 days ahead. No cleanup was needed for this measurement. Small sequential scans do not justify new indexes. Existing FK and uniqueness indexes also support integrity. Keep the current lock order. Category and site locks can serialize unrelated reviews, but these tests did not establish a throughput bottleneck.

## Release boundary

See [known issues](KNOWN_ISSUES.md) for deployment gates and [AI readiness](AI_MATCHING_READINESS.md) for the next experiment. No real claims, personal media, production identities, backup restore, production proxy, hardware inference or production privileges were tested.
