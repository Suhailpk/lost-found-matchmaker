# Phase 3 final summary

**READY WITH LIMITATIONS** for prototype development. The backend can take a found item from receipt to an acknowledged return through staff-controlled services. The next matching experiment can use the reviewed public projection. Production use needs additional policy, security and operational work. [Validation evidence](PHASE_3_12_BACKEND_READINESS_REPORT.md) · [Issue register](KNOWN_ISSUES.md) · [AI assessment](AI_MATCHING_READINESS.md)

## What exists

Django's app registry contains **19 project models**, including the existing User. The original 17 foundation models gained PublicationReview and DisputeHold. The two planned V1 matching models bring the projected V1 count to 21. MatchResult and FinderRewardEligibility remain future designs.

| Module | Models | Responsibility |
| --- | ---: | --- |
| accounts | 1 | User, shared identity and session authentication |
| organizations | 4 | Organization → Location, User → OrganizationMembership → StaffLocationAssignment at a location |
| inventory | 8 | Category, FoundReport, FoundItem, ItemPrivateDetail, PublicationReview, LostReport, LostReportLocation, ItemImage |
| claims | 4 | Claim → ClaimEvidence, VerificationLog and Handover |
| audit | 1 | AuditLog with actor, tenant and historical subject |
| operations | 1 | DisputeHold on one found item or one owner report |
| matching | 0 | Scaffold only |
| config | — | Settings, routing, API adapters and admin scope |

A citizen submission may convert to one physical item. Direct intake skips the submission. Each item can have one restricted detail and one current publication review. An image belongs to one item or one private lost report. A lost report can select sites in many organizations. Its owner alone can attach it to their claim. The found item determines the claim's tenant. [ER diagrams](database/ER_DIAGRAM.md) · [Data dictionary](database/DATA_DICTIONARY.md)

## Permissions

| Actor | Effective access |
| --- | --- |
| Anonymous visitor | Health, active categories, eligible listings and revision-bound approved previews |
| Active account | Own reports, original loss photos, claims, evidence, requests and pickups. Can submit against visible items. |
| Unassigned ordinary member | Membership context only, no operational records |
| Assigned staff | Intake and inventory at assigned sites, private originals and clues, publication requests, ordinary listings, scoped claim review and pickup. Cannot review their own claim. |
| Tenant administrator | Selected tenant management, history, holds, independent sensitive decisions, withdrawals and retention settings. Custody work and exported rows still require assignment. |
| Platform operator | Separate direct grants for organization lifecycle, exceptional audit access and owner-report holds |
| Disabled account or revoked membership | No authenticated access for disabled accounts. Revocation removes that tenant's authority. Other memberships and owner rights are independent. |
| Django staff or superuser | Admin entry under Django rules. Domain reads and writes still need current scope. Account administration is privileged and must be restricted. |

The versioned API uses session authentication, CSRF for unsafe methods and explicit request and response fields. Each scope is checked on the server. Admin operational screens are read-only except for specific service-backed catalog and publication decisions. Client-facing UUIDs are identifiers. They grant no access by themselves.

## Endpoint inventory

Django URL traversal found **58 versioned patterns**, plus health and three image patterns. Each multi-method or operation route counts once. Admin pages, HEAD and OPTIONS are excluded. Braces denote UUIDs unless they contain an operation name. All versioned suffixes have a trailing slash. For payloads see [core API](PHASE_3_10_API_ADMIN.md), [publication](PHASE_3_11_1_PUBLICATION_WORKFLOW.md) and [operations](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md).

| Prefix under `/api/v1/` | Count | Methods and suffixes |
| --- | ---: | --- |
| Root | 7 | GET csrf, organizations, categories, catalog, catalog/{item}, locations/intake, locations/lost |
| owner/ | 7 | GET+POST organizations/{org}/found-reports, lost-reports, lost-reports/{report}/images. GET+PUT lost-reports/{report}. POST lost-reports/{report}/state. PUT+DELETE lost-reports/{report}/locations/{location}. DELETE lost-reports/{report}/images/{image}. |
| owner/ | 7 | GET+POST claims, claims/{claim}/evidence. GET claims/{claim}, claims/{claim}/evidence/{evidence}/attachment, claims/{claim}/requests, pickups. POST claims/{claim}/withdraw. |
| staff/{org}/ | 8 | GET assigned-locations, found-reports. POST found-reports/{report}/decision, items/{item}/transfer, images/{image}/{operation}. GET+POST items, items/{item}/images. GET+PUT items/{item}/private-details. |
| staff/{org}/ | 9 | GET claims, claims/{claim}, claims/{claim}/evidence, claims/{claim}/evidence/{evidence}/attachment, claims/{claim}/verification, pickups. POST claims/{claim}/verification/{operation}, claims/{claim}/schedule-pickup, pickups/{pickup}/{operation}. |
| staff/{org}/ | 4 | GET publication-reviews, items/{item}/publication, items/{item}/publication/previews/{image}. POST items/{item}/publication/{operation}. |
| organizations/{org}/manage/ | 11 | PUT catalog, locations/{location}/{operation}. GET+POST locations, memberships. POST memberships/{operation}, items/{item}/dispute-holds, items/{item}/dispute-holds/{hold}/release, inventory-export. GET+POST+PUT assignments. GET audit. GET+PUT retention. |
| platform/ | 5 | POST organizations, organizations/{org}/{operation}, lost-reports/{report}/dispute-holds, lost-reports/{report}/dispute-holds/{hold}/release. GET organizations/{org}/audit. |

Other GET routes are `/api/health/`, `/item-images/lost/{image}/original/`, `/item-images/found/{org}/{image}/{variant}/` and `/item-images/public/{revision}/{image}/`. Found variants are original or preview. There is no public media directory, registration API, AI search or automatic ownership endpoint.

## Recovery and data controls

1. Staff accept a report with receipt or record direct custody. Held inventory stays private. Exact discovery place and current custody are distinct.
2. Staff review safe text and sanitized previews. Ordinary listing needs a photo. Sensitive listing needs independent administrator approval, including a reasoned exception when no photo is safe. Changes to approved photos invalidate review or withdraw publication. Republication uses a new revision.
3. Different owners can submit competing claims. One active claim per owner/item is allowed. Rejection leaves the item visible. Manual withdrawal preserves claims and requires fresh publication before approval.
4. Approval records verification and reserves the item atomically. Elevated risk requires a current independent verifier. Release checks recipient, acknowledgement, evidence, risk and custody. Completion fulfils the winner, expires open competitors, optionally resolves the linked report and records recovery once.
5. Transactional commands lock relevant tenant, membership, item, site, assignment and claim rows in consistent order. Conditional uniqueness limits approvals, scheduled pickups and completed returns. A failed mandatory audit insert aborts its transaction. The 43 typed audit actions keep private statements, proof references and raw snapshots out of the tenant timeline.
6. Originals and evidence are private. Public output contains reviewed bilingual descriptions, category, approximate location and approved preview links. Media requests recheck authorization and use no-store. Earlier downloads cannot be recalled. A capped, audited, formula-safe export contains only UUID, state and receipt time.
7. Guarded retention defaults to dry run. Evidence reaches its cutoff 30 days after closure, photos and closed loss reports after 90 days. Holds protect related data. Retryable cleanup handles file failures. Verification and audit history are counted at one and two years respectively and retained pending approved purge authority.

## Evidence and limits

The unchanged suite passed 228 tests. The final suite passed **239**, including 22 repeated contention tests. Fresh install, Phase 2 preservation, reversible schema testing, expected audit refusal, both health paths, TypeScript and Vite passed. Batching reduced a 25-review page from 31 SQL statements to 6 and a 12-site owner detail from 16 to 4. No index change was justified. See the [readiness report](PHASE_3_12_BACKEND_READINESS_REPORT.md) for timings and scope.

KI-012 remains resolved. KI-013, runtime roles, secure transport, durable file recovery, reviewer reassignment and production policy review remain open. Human review of visible content and ownership is essential. No matching, frontend feature development or deployment was performed.
