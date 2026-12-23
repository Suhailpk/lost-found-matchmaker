# Phase 5.8 — Staff dashboard and inventory management

**Verdict — READY WITH DOCUMENTED LIMITATIONS** for Phase 5.9 after owner review.

Phase 5.7 baseline `6a3e8e7` on `feature/frontend-development` had 56 frontend and 395 combined Django/dataset/AI tests. Existing user notebook changes are outside this scope. The original Matchmaker landing, owner reporting, public result detail, live catalog revalidation, temporary search state and frozen AI engine were preserved.

## Delivered scope

| Route | Functional behavior |
| --- | --- |
| /staff/:orgId | Verified organization and assigned locations, bounded status counts, recently received loaded records, pending publication reviews and submitted found-report queue |
| /staff/:orgId/inventory | 25-row paginated inventory, table and gallery, page-local category/status/location/text filters, lazy first-photo fetch for gallery cards |
| /staff/:orgId/inventory/new | Physical receipt, bilingual intake description, known/unknown discovery data, explicit assigned custody location, optional private details and individual photograph uploads |
| /staff/:orgId/inventory/:itemId | Scoped single-item overview, private detail form, original and sanitized photograph management, current publication review, request/publish/reject/approve/photo-exception/withdraw decisions |

Staff navigation reuses the verified organization chooser and responsive archive sidebar/bottom navigation. An organization/account change remounts staff components, aborts pending reads/actions and discards private form/preview state. A detail page also rechecks its assignment when a hidden document becomes visible. An ordinary account, inactive membership, missing assignment or invalid/foreign organization still fails closed. Django checks scope again for every request. Organization admin publication scope remains distinct from assigned operational inventory scope: an administrator can view the organization's authorized review queue and independently decide sensitive revisions, but cannot read the raw item or private images without a current location assignment. Staff desk entry requires at least one current assignment.

The desktop/mobile Stitch references for dashboard, table, gallery, intake, item detail, photography, publication preview and operational feedback were reviewed. The UI uses existing cream/ivory, forest and terracotta token palettes, editorial headings, self-hosted fonts, reusable forms/dialogs and explicit feedback. Unavailable archive IDs, storage bins, fabricated titles/history, retired/draft states and fictional global statistics were omitted. The owner explicitly approved a small submitted-report queue adaptation within the dashboard.

## API addition (owner approved)

`GET /api/v1/staff/{org}/items/{item}/` returns exactly the established staff list projection: `public_id,status,category,description_en,description_ml,created_at,found_on,found_location_hint,received_at,custody_location,found_location`. Both path IDs are UUIDs. The view uses the existing `staff_context` and `assigned_found_items` queryset, selects related display identifiers and returns no-store JSON. An authenticated user without current matching operational scope receives 404 (anonymous 403). The endpoint is read-only; unsupported methods return 405. No serializer/model changes, migrations, generic editing, arbitrary status or broad permissions were introduced. Three dedicated database-backed tests exercise projection equivalence and tenant, role, assignment, membership and organization revocation.

The [API integration matrix](API_INTEGRATION_MATRIX.md) documents all reused routes. Writes use fresh guest-compatible session CSRF and same-origin no-store requests; response data and media URL shapes are validated at runtime.

## Receipt and partial success

The backend creates a held item in one transaction. Photos and private verification details are subsequent commands. The UI keeps the returned identifier immediately, prevents concurrent submission and preserves the link to the held record if subsequent steps fail. Confirmed uploads are removed from the pending queue. An ambiguous receipt response disables automatic re-creation; staff must check inventory before beginning another receipt. Failed or uncertain photo upload requires inspecting the current item photographs before manually uploading missing files; the existing receipt is never repeated. Optional private details can be resumed on that record. True idempotency keys for uncertain receipt outcomes are not currently supported.

The approved report queue reads existing assigned found reports, shows pending rows on the current page, and requires explicit confirmation of physical receipt or a typed rejection reason. Accept passes the report's actual descriptions and received-at timestamp, uses the report intake location/category, and relies on the transactional duplicate acceptance guard. No owner-facing report creation route was added.

## Photographs and publication

A photo original is uploaded privately, one JPEG/PNG per request, maximum 8 MiB, one frame, 12 million decoded pixels, 6000 pixels per edge. Client validation checks MIME and bytes; the authoritative decoder checks content and dimensions. Preparing creates a sanitized derivative. Inspection retrieves that derivative with no-store and reads its guarded response token. The dialog displays the same blob, requires human confirmation, then approves with that token. The object URL is revoked when the dialog closes. Preview approval and deletion/revocation respect the existing server state and hold constraints. A preview is explicitly withdrawn or deleted with confirmation.

The review form requires reviewed public-safe descriptions (max 240 characters each), a sensitive flag and explicit confirmation. The server can force sensitivity from category or past review. Review projection includes the exact revision, reviewed text, approximate location, current approved preview URLs and photo exception reason. Decisions send the revision only, approved reason enums and review confirmation. A stale decision disables repeat and rechecks authorized current state; staff must refresh before another decision. Ordinary publishing is available from the assigned item; sensitive approval/rejection/photo exception requires independent organization-admin authorization. Unpublish returns the item to held under existing rules. Existing claims, verified release, historical data and retention remain unchanged.

## Embedding lifecycle and local review

Publication makes approved content eligible for matching, but immediate model refresh is an explicit operator action. Run from the project root after publication with the intended database selected and existing pinned CPU environment:

```bash
set -a
source .env
set +a
.venv-ai/bin/python backend/manage.py refresh_embeddings --dry-run
.venv-ai/bin/python backend/manage.py refresh_embeddings --threads 2
```

Use the current recipe and frozen runtime policy. No inference is triggered from React. After unpublish/revocation, candidate eligibility immediately excludes the withdrawn item even before reconciliation; the command can later reconcile stale embeddings. No embedding-ready status is exposed by existing APIs. Do not display percentages or assume matching success from publication.

### Demo account preparation (owner approval required before persistent changes)

Read-only review confirmed 8 active categories, Demo Campus Archive organization, 3 active locations, 6 received and listed synthetic items, 6 embeddings, two active memberships (staff and org_admin), 6 active location assignments and both demo account passwords unusable.

Actual local organization route: [Demo Campus Archive](http://127.0.0.1:5174/staff/38c63b2f-602c-437f-b21a-21e1a959d783). Visit [sign-in](http://127.0.0.1:5174/sign-in) then [staff selector](http://127.0.0.1:5174/staff). Owner accounts without assigned staff membership cannot enter.

If the owner explicitly authorizes preparing existing synthetic staff accounts, run the following from the project root, with the established local environment. Django prompts privately for distinct passwords; choose strong values without putting them in commands, logs or Git.

```bash
set -a
source .env
set +a
.venv/bin/python backend/manage.py changepassword demo_archive_staff
.venv/bin/python backend/manage.py changepassword demo_archive_admin
```

The accounts already have the scoped memberships and assignments needed for the demo. No superuser promotion or persistent account changes were performed. If different staff accounts are needed, use the existing authorized organization membership and assignment services (or authorized Django administration). A separate organization administrator performs independent sensitive decisions.

## Verification evidence

Disposable PostgreSQL 16 and temporary private media only for mutation and browser tests. No personal evaluation photos or production credentials were used. Initial test runs overlapped CPU-intensive ML and browser work; some prior frontend cases exceeded their timeouts, and an initial complete Django run was interrupted before it printed a result. Final isolated verification results are recorded below after completion.

- Django system check and migration consistency passed; fresh migration applied to two isolated databases.
- Dataset 15/15, AI integration 41/41 and pretrained 8/8 passed.
- Real Chromium successfully performed staff sign-in, chooser, dashboard, receipt, private verification data and photo, prepare, exact-token approval, publication request, publish, safe public catalog projection, gallery and cross-organization denial. Two runs each covered 35 requested viewport checks (320, 375, 390, 768, 1024, 1440 and 1920px across five states), for 70 checks with zero horizontal overflow and 20 axe-core scans with no violations. These targeted checks do not establish full accessibility compliance.
- Real existing embedding refresh processed one new eligible approved image, zero failures. Owner text search returned the staff-created candidate, and its detail kept private information hidden.
- An additional real browser run verified an ordinary staff member requested sensitive review and could not approve it, the separately assigned organization administrator rejected it, then approved a photo exception and published the fresh sensitive revision before withdrawing it. Staff browser withdrawal and preview revocation returned 204. Old public catalog detail and former preview URL returned 404. A separate real API search using the authenticated disposable owner returned 200 / no_match / 0 while the stale embedding row still existed, demonstrating eligibility filtering independently of refresh.
- Verified the existing demo wallet search read-only using the actual matching service inside a PostgreSQL read-only transaction. HTTP-equivalent result 200, one matched candidate, the synthetic wallet was present; all six demo items and embeddings remain.
- Final test counts: 65 frontend (11 files), 334 Django, 15 dataset, 41 AI integration, 8 pretrained, totaling **463 passed**, zero failed or skipped. Full Django regression took 206.919 seconds, full frontend regression (one worker) took 87.78 seconds. Earlier concurrent run timed out in three old frontend tests; final stable run passed with unchanged assertions. The interrupted preliminary backend run was repeated in the isolated database and completed successfully.
- TypeScript, production build, Django checks, migration consistency, fresh migrations and both Python dependency checks passed. Production npm audit returned zero vulnerabilities. Vite warned that its main JavaScript bundle exceeds 500 kB minified; note future route-based splitting if measured loading cost requires it.

## Remaining limitations

FE-G03 single-item read is resolved for operational scope. Generic receipt editing, custody history/transfer, item title/storage bin and server draft remain deferred. FE-G04 filters and counts remain bounded; no global status aggregation or search endpoint. FE-G08 embedding refresh remains manual, with no readiness API. Review queue is scoped by the existing backend; separation of duty and actual current authorization remain backend authority. Phase 4 evaluation and production gates remain. Claims and handover screens remain placeholders for their approved phases.
