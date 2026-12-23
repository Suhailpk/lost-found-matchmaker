# Frontend API integration matrix

Verified against the integrated develop baseline `b08997d`, including the Django resolver (59 versioned URL patterns, health and three guarded media paths outside the versioned API; 63 non-admin patterns total). Sources: [config routes](../../backend/config/api_urls.py), [root routes](../../backend/config/urls.py), [shared endpoint/pagination/payload code](../../backend/config/api.py), [inventory](../../backend/inventory/api.py), [publication](../../backend/inventory/publication_api.py), [claims](../../backend/claims/api.py), [organizations](../../backend/organizations/api.py), [operations](../../backend/operations/api.py), [matching](../ai/MATCHING_API_CONTRACT.md). The [Phase 3 API reference](../PHASE_3_10_API_ADMIN.md), [publication workflow](../PHASE_3_11_1_PUBLICATION_WORKFLOW.md) and [status workflows](../database/STATUS_WORKFLOWS.md) give domain semantics. There is no generated OpenAPI client in the current project.

## Shared contract

Except the health and media paths explicitly shown, prepend `/api/v1/` to every path. `{org}`, `{item}`, `{report}`, `{claim}`, `{pickup}`, `{location}`, `{image}`, `{evidence}`, `{revision}`, `{hold}` are public UUIDs. Keep trailing slash. Methods are explicit; GET list/detail routes decorated with the common endpoint also support HEAD/OPTIONS. Ordinary writes take JSON; multipart is expressly allowed for upload endpoints. An empty write sends `{}`. Unknown keys are 400. Boolean commands require actual JSON booleans. Lists marked **L** use `?limit=25&offset=0`, max 100, response `{count,next,previous,results:[...]}`; no pagination for **D** detail/command or **F** file. Links can be absolute; accept only same-origin known endpoint/pagination paths, or reconstruct limit/offset. No general server filter, search, sort, cursor, summary-count or batch endpoints are exposed by the list helper. Client filters applied to a page must be labeled as page-local.

**Error conventions for each row:** authentication/session or CSRF denial 403, missing/out-of-scope/unknown operation 404 (same response), invalid inputs and stale business state 400 field errors/detail, unsupported method 405 and unsupported content type 415. Media views can return a plain 404; do not assume JSON. Matching has separate explicit typed codes (below). Successful creations normally 201, mutations/read 200, deletion/revoke commands identified as 204. Read current state after a mutation and after a network uncertainty before retrying. Avoid showing server traceback or raw response bodies.

Roles: **P** anonymous or authenticated public read, **U** active authenticated account with owner scope where relevant, **S** active organization membership plus current required location assignment (admin needs assignment for operational work), **A** tenant admin (publication uses scope and specific independent admin checks), **X** explicit directly granted platform permission. Django session cookies and CSRF required for all authenticated writes. Route guards improve navigation; authorization always happens on the server. `organizations/` reveals only active member organizations, with no membership role field. Account role/capabilities are provided by auth/me/. Existing membership codes are `org_admin` and `staff`; do not invent client roles.

## A — Session and organization context

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `/api/health/` | GET P | — | D `database,signed_in` | Diagnostics, initial availability only |
| `csrf/` | GET U | — | D `csrf_token`, cookie | Shared authenticated API client |
| `organizations/` | GET U | — | L `public_id,name,slug,status,public_catalog_enabled` | Organization chooser |
| auth/csrf/, auth/register/, auth/login/, auth/logout/, auth/me/, auth/profile/, auth/password/change/, auth/password/reset/, auth/password/reset/confirm/ | GET/POST/PATCH; guest or active session as specified | Explicit fields | D; see [authentication contract](AUTHENTICATION_API_CONTRACT.md) | AuthProvider, sign-in, register, account, recovery, staff chooser |

The original authenticated csrf/ route remains. The guest-compatible auth/csrf/ and authentication operations now enforce unsafe CSRF, rotate credentials on login and return server-generated scope. Production email and identity verification remain gated. [Full authentication contract](AUTHENTICATION_API_CONTRACT.md).

## C — Catalog, taxonomy, permitted locations

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `categories/` | GET P | — | L `public_id,name_en,name_ml` active | CategorySelect |
| `catalog/` | GET P | — | L public projection B | Public cards where needed |
| `catalog/{item}/` | GET P | — | D B | [MatchDetailPage](../../frontend/src/pages/MatchDetailPage.tsx) (`catalogApi.ts`, live `no-store` recheck) |
| `locations/intake/` | GET U | — | L `public_id,label,organization,organization_public_id` | Found-report intake selector |
| `locations/lost/` | GET U | — | L `public_id,label,organization` | Lost report and matching filters |

B = `public_id,description_en,description_ml,category:{public_id,name_en,name_ml},location:{label},previews:URL[]`. Only listed and currently eligible items; reviewed description and approximate label, no exact date/location, raw intake or evidence, no item title field. The matching projection uses `item_id` instead of `public_id`.

## R — Owner reports

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `owner/organizations/{org}/found-reports/` | GET/POST U (own) | POST `intake_location,category,description_en?,description_ml?,found_location?,found_location_hint?,found_on?`; discovery required | L or 201 D Fd | Owner found report (no exported screen) |
| `owner/lost-reports/` | GET/POST U (own) | POST `category,description_en?,description_ml?,lost_from?,lost_until?` | L or 201 D Lr | ReportList/Form, Dashboard |
| `owner/lost-reports/{report}/` | GET/PUT U | PUT same text and dates, category optional; omitted date clears, category preserved | D Lr | ReportDetail/Edit |
| `owner/lost-reports/{report}/state/` | POST U | `action:open|withdraw|resolve` | D Lr | ReportStatusActions |
| `owner/lost-reports/{report}/locations/{location}/` | PUT/DELETE U | PUT optional `location_hint`; DELETE empty | 204 D | LocationSelect |
| `owner/lost-reports/{report}/images/` | GET/POST U | multipart `source,position?` | L Image+original URL; 201 D Image | Private photo panel |
| `owner/lost-reports/{report}/images/{image}/` | DELETE U | empty | 204 D | Delete confirmation |

Base report projection `public_id,status,description_en,description_ml,created_at,category` (category UUID). Fd adds `found_on,found_location_hint,rejection_reason,intake_location,found_location`; Lr adds `lost_from,lost_until,locations:[{public_id,location_hint}]`. Report statuses draft/open/resolved/withdrawn/expired per models; actual open requires eligible location, proper dates, and description; desc max 4000 chars each, hint 240. No generic staff access to lost reports, no separate title or staff-only note. Image = `public_id,position,visibility` (private/public). Item, lost-report and claim evidence attachments use backend single-frame JPEG/PNG validation, max 8 MiB, 12M pixels and 6000px edge; invalid content/size returns domain validation 400 (matching-specific 413 differs). Staff preview resized to max 1600px and sanitized. [Upload validation](../../backend/inventory/image_content.py). Handle multi-command creation (draft → selected locations → optional image → open) with partial failure state and resume using own persisted report UUID, never fake atomic success.

## I — Staff intake, inventory, custody

All paths here use prefix `staff/{org}/`.

| Path after prefix | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `assigned-locations/` | GET S member | — | L `public_id,name,code,public_label`, current assigned sites | Staff scope selector |
| `found-reports/` | GET S | — | L Fd | Intake queue |
| `found-reports/{report}/decision/` | POST S | accept `action,received_at,category?,description_en?,description_ml?`; reject `action,reason` | D StaffItem or Fd | Receipt/reject |
| `items/` | GET/POST S | POST `custody_location,category,received_at,description_en?,description_ml?,found_location?,found_location_hint?,found_on?` | L or 201 D StaffItem | Inventory table/gallery, intake |
| `items/{item}/` | GET S (current custody assignment) | — | D StaffItem, exact list projection, 404 outside scope | Item detail |
| `items/{item}/transfer/` | POST S assigned both sites | `destination` | D StaffItem | CustodyTransfer |
| `items/{item}/private-details/` | GET/PUT S | PUT `serial_number,verification_notes` (both strings, blank allowed) | D same fields | Restricted private detail editor |
| `items/{item}/images/` | GET/POST S | multipart `source,position?` | L Image+original and optional preview URLs; 201 D Image | PhotoGrid, Upload |
| `images/{image}/{operation}/` | POST S | prepare/revoke/delete empty; approve `preview_token` from guarded preview response | 204 D | Moderation |

StaffItem = base report plus `found_on,found_location_hint,received_at,custody_location,found_location` (site UUIDs). Item status held/listed/reserved/returned; retired is planned only. Phase 5.8 adds owner-approved read-only GET one item with the same assigned queryset and projection; generic update, server draft item, title, bin, custody history/retirement and global filter/sort remain absent. Staff-only data should be erased from browser memory on org/session change. No full item projection in owner UI. Use actual addressable resource UUID; archive code mockups are representative typography, no invented archive ID scheme. Phase 5.8 gallery loads the first photograph for visible cards only, via bounded requests. Table uses 25-row pages and page-local filtering.

## P — Publication

Prefix `staff/{org}/`. Assigned staff can request ordinary review/publish; sensitive approval and exceptions need authorized independent same-organization admin. Query scope includes assigned staff or authorized admin; every command checks current actor, review revision and prereqs.

| Path after prefix | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `publication-reviews/` | GET S/A | — | L Pub (held pending subset) | Review queue |
| `items/{item}/publication/` | GET S/A | — | D Pub | ReviewPanel, state |
| `items/{item}/publication/previews/{image}/` | GET/HEAD S/A | — | F approved review derivative, pending/published only | ReviewPreview |
| `items/{item}/publication/request/` | POST S/A per service | `description_en?,description_ml?,sensitive:boolean,reviewed:boolean` | D Pub | Review form |
| `items/{item}/publication/publish/` | POST assigned S | `revision,reviewed:boolean` | D Pub | Ordinary publish |
| `items/{item}/publication/approve/` | POST A (sensitive) | `revision,reviewed:boolean` | D Pub | Sensitive approve |
| `items/{item}/publication/reject/` | POST authorized A | `revision,reason` approved enum | D Pub | Reject |
| `items/{item}/publication/photo-exception/` | POST A | `revision,reason` approved photo enum | D Pub | Exception |
| `items/{item}/publication/unpublish/` | POST S/A | `revision,reason` approved enum | 204 | Withdraw publication |

Pub = `revision,state,sensitive,description_en,description_ml,location_label,exception_reason,item,approved_preview_count,previews`. Publication descriptions max 240 chars. Manual reasons are `privacy`, `incorrect_details`, `custody_review`; photo exception reasons `privacy`, `unsafe_photo`. Enum values and authority from [publication service](../../backend/inventory/publication.py) and [workflow](../PHASE_3_11_1_PUBLICATION_WORKFLOW.md). Re-fetch revision when server rejects stale command. Publishing must pass current custody, opt-in, approved-photo or recorded exception and conflict checks; embedding refresh is backend operation, no UI endpoint or ready flag.

## X — AI matching

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `matching/search/` | POST U | JSON text or saved report; multipart for ad hoc image/combined. Exact fields below | D matched/no_match, max 3; no pagination | [SearchWorkspacePage](../../frontend/src/pages/SearchWorkspacePage.tsx) (`matchingApi.ts`), tabs/results, errors |

Mode explicitly `text`, `image`, `combined`. Ad hoc text `query_text` ≤512 characters, image `query_image` one multipart JPEG/PNG, combined both. Saved open report `lost_report_id` with explicit mode, no ad hoc inputs. Nonempty `location_ids` for ad hoc or report's still-eligible locations by default; repeated multipart keys supported. Optional `category_id,found_from,found_until,include_unknown_dates,expanded`; explicit expansion only, dates inclusive, unknown dates default true when no bounds else false. Never send thresholds/model/weights/organization or user ID. See [exact schema](../ai/MATCHING_API_CONTRACT.md).

Response `status,mode,message,result_count,results:[B with item_id],effective_filters,notices,requires_staff_verification,threshold_calibrated,policy_version`. `200 no_match` exact message **No close match.**; do not display invented match probability. Distinguish 400 invalid mode/input/scope/image, 403 auth/CSRF, 404 foreign/missing report, 405, 413 size, 415 media, 429 rate/admission with Retry-After, 503 unavailable/deadline and generic 500. No raw scores, model diagnostics, history or embeddings. Use no-store client requests, no ad hoc upload persistence. Query image limit 8 MiB, total multipart 8.25 MiB, decoded ≤12M px, edge ≤6000 px, one frame. TD-038 5/min/account, 20/min/IP, 1 inference slot, no waiting queue, 30s cooperative deadline, 1800s orphan expiry. Canceling the client does not guarantee native computation has stopped; avoid automatic retry.

## Q — Claimant

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `owner/claims/` | GET/POST U own | POST `found_item,lost_report?` own optional | L or 201 D OwnerClaim | Claim list/new |
| `owner/claims/{claim}/` | GET U own | — | D OwnerClaim | Tracking |
| `owner/claims/{claim}/withdraw/` | POST U own | empty | D OwnerClaim | Withdraw |
| `owner/claims/{claim}/evidence/` | GET/POST U own | JSON statement or multipart `statement?,source?`; evidence required by service | L or 201 D Evid | Evidence entry |
| `owner/claims/{claim}/evidence/{evidence}/attachment/` | GET U own | — | F octet-stream download | Private attachment |
| `owner/claims/{claim}/requests/` | GET U own | — | L `created_at` only | Evidence request markers |

Claim status values are `submitted,under_review,approved,rejected,withdrawn,expired,cancelled,fulfilled`. Claim = `public_id,status,created_at,updated_at,found_item`; OwnerClaim adds `lost_report` UUID or null. Evid = `public_id,statement,has_attachment,created_at`. No owner verification notes, competitor identities, private internal claimant data or ownership probability. Submission and evidence attachment are separate transactions; handle retry by GET claim and evidence, avoid repeating create. Duplicate same claimant active claim fails; different claimants supported. Staff verify evidence and approval rechecks eligibility.

## V — Staff verification

Prefix `staff/{org}/`; active assignment at current custody required.

| Path after prefix | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `claims/` | GET S | — | L Claim | Pending/competing queue |
| `claims/{claim}/` | GET S | — | D Claim | Review detail |
| `claims/{claim}/evidence/` | GET S | — | L Evid | Evidence panel |
| `claims/{claim}/evidence/{evidence}/attachment/` | GET S | — | F private download | Evidence file |
| `claims/{claim}/verification/` | GET S | — | L `decision,risk_level,notes,created_at` | Restricted log |
| `claims/{claim}/verification/{operation}/` | POST S | start `risk_level:ordinary|elevated`; escalate empty; request-evidence, verify-independently, approve, reject, revoke optional `notes` | D Claim or `decision,risk_level,created_at` | Human decision |

Only actual status/risk rules, independent elevated verifier and service conditions. Staff claim projection deliberately excludes lost-report link and claimant name; no claimant identity list or dedicated competing-claims API. Any future detail projection must be approved and staff-scoped. No approval based on AI, no client mutation of reservation state.

## H — Pickup and recovery

| Actual path | Method/role | Request | Response / pagination | UI |
| --- | --- | --- | --- | --- |
| `owner/pickups/` | GET U own | — | L Pickup | Owner appointment/history |
| `staff/{org}/claims/{claim}/schedule-pickup/` | POST S | optional `scheduled_for` ISO datetime or null | 201 D Pickup | Schedule |
| `staff/{org}/pickups/` | GET S | — | L Pickup | Queue |
| `staff/{org}/pickups/{pickup}/cancel/` | POST S | `clear_approval?`, `notes?` | D Pickup | Cancel/reschedule |
| `staff/{org}/pickups/{pickup}/complete/` | POST S | `recipient_confirmed:true,acknowledged:true,observed_risk,resolve_linked_report?` | D Pickup | Release verification |

Pickup = `public_id,status,scheduled_for,completed_at,claim,location` with `scheduled,cancelled,completed` states. No detail/read by ID, owner reschedule, external delivery, signature or OTP upload. Resolve detail from scoped list only if found; plan targeted read contract if deep-link UX demands it. Completion atomically marks item returned, claim fulfilled and competing live claims expired; server identifies approved claimant internally, emits audit. Retry completion idempotently handled by domain service. Do not synthesize pickup code or store identity document.

## M — Guarded media (root paths)

| Actual URL | Method/role | Request | Response | UI |
| --- | --- | --- | --- | --- |
| `/item-images/lost/{image}/original/` | GET/HEAD U own | — | F attachment JPEG/PNG, no-store | Owner photo (authorized fetch/blob if needed) |
| `/item-images/found/{org}/{image}/original/` | GET/HEAD S | — | F guarded attachment | Staff-only original |
| `/item-images/found/{org}/{image}/preview/` | GET/HEAD S | — | F preview + `X-Image-Preview-Token` | Staff approval dialog |
| `/item-images/public/{revision}/{image}/` | GET/HEAD P | — | F revision-bound sanitized preview | Public item card |

Use same-origin Vite proxy for `/item-images/` in 5.3 (currently missing). Preserve response no-store and revocation: stale 404 remove visual, no private cache, revoke any local object URL. Token retained only in authorized staff action memory. Never guess storage paths or use raw Stitch photo as returned evidence.

## D — Existing tenant and platform administration (no distinct Stitch screen)

Tenant prefix `organizations/{org}/manage/`, active admin A. These APIs may support later expressly approved administration work; retain Django admin otherwise.

| Path after tenant prefix | Method/role | Request | Response / pagination | UI if approved |
| --- | --- | --- | --- | --- |
| `catalog/` | PUT A | `enabled:boolean` | D Organization A projection | Catalog opt-in |
| `locations/` | GET/POST A | `code,name,public_label?` | L or 201 D `public_id,name,code,public_label,is_active` | Locations |
| `locations/{location}/details/`, `locations/{location}/active/` | PUT A | `name,public_label` or `is_active` | D location | Location controls |
| `memberships/` | GET/POST A | `username,role` | L or 201 D `username,role,is_active` | Memberships |
| `memberships/role/`, `memberships/active/` | POST A | `username,role` or `username,is_active` | D membership | Role/revoke |
| `assignments/` | GET/POST/PUT A | `username,location`; PUT adds `is_active` | L or D `username,location,is_active` | Assignments |
| `audit/` | GET A | — | L `action,subject_type,created_at` | Audit summaries (no item history IDs) |
| `retention/` | GET/PUT A | `evidence_retention_days,found_photo_retention_days` nullable within bounds | D configured/effective/bounds | Retention |
| `items/{item}/dispute-holds/`, `items/{item}/dispute-holds/{hold}/release/` | POST A | empty | 201/200 D `public_id,created_at,released_at` | Hold/release |
| `inventory-export/` | POST A plus assignments | empty | F CSV, up to 1000 rows UUID/status/received_at, audited | Export |

| Platform actual versioned path | Method/role | Request | Response / pagination | UI if approved |
| --- | --- | --- | --- | --- |
| `platform/organizations/` | POST X explicit provision permission | `name,slug,initial_admin` | 201 D organization | Provision |
| `platform/organizations/{org}/status/`, `platform/organizations/{org}/bootstrap-admin/` | POST X same permission | `status` or `username` | D org or membership | Lifecycle |
| `platform/organizations/{org}/audit/` | GET X explicit audit permission | — | L audit summary | Audit |
| `platform/lost-reports/{report}/dispute-holds/`, `platform/lost-reports/{report}/dispute-holds/{hold}/release/` | POST X explicit report-hold permission | empty | 201/200 D hold | Dispute protection |

Role codes from models and command enums; no username search, no role assignment via client. Tenant audit summaries lack subject identifiers, so cannot fabricate per-item event history. Production retention/purge policy KI-013 remains unresolved.

## Integration gaps

| ID | Evidence and impact | Scheduled decision/work |
| --- | --- | --- |
| FE-G01 | No login/register/logout/current-user/role/profile/password recovery API; authenticated CSRF endpoint alone cannot pre-authenticate. Sign-in input allows email/username in design; backend identity contract undefined. | 5.4 scoped session endpoints, pre-auth CSRF, role/capability API and UX; owner approval of account recovery/registration policy and missing designs. |
| FE-G02 | Vite proxy omits /item-images; private media is guarded by Django, not static. | 5.3 add same-origin route, test revoked/no-store reads. |
| FE-G03 | Scoped single-item read resolved by owner-approved Phase 5.8 endpoint. Generic edit, server draft, title, storage bin, reorder remain absent. | Detail and private controls use scoped APIs; no generic edits. |
| FE-G04 | General list search/filter/sort, global KPI/summary counts, per-item custody/audit history and dedicated competitors absent. | Phase 5.8 inventory and dashboard label bounded page-local filters and counts. |
| FE-G05 | Owner lost-report design uses title/staff-only note; public matching result has only reviewed description and coarse location. | 5.5/5.7 use supported descriptions; owner report stays private, distinguishing evidence only claim flow. |
| FE-G06 | Claim submission + evidence separate, staff claim lacks names/owner report links; owner evidence requests only time; no notification/timeline API. | Implemented in Phase 5.9 (`claimsApi.ts`, `OwnerClaimNewPage`, `OwnerClaimDetailPage`, `StaffClaimsPage`, `StaffClaimDetailPage`): map all 8 claim statuses + `requests/` timestamps truthfully without fabricating notes or identities, preserve partial-success `createdClaimId` for evidence retry, decode `octet-stream` attachments via magic-byte `Blob`, and enforce dual-reviewer verification cleanly. |
| FE-G07 | No single-pickup detail endpoint (`GET .../pickups/{id}/`), no owner-requested reschedule, no reservation expiry timer, no retirement command, and no OTP/QR/courier delivery. | Implemented in Phase 5.10 ([pickupsApi.ts](../../frontend/src/api/pickupsApi.ts), [OwnerHandoverDetailPage.tsx](../../frontend/src/pages/OwnerHandoverDetailPage.tsx), [OwnerRecoveryHistoryPage.tsx](../../frontend/src/pages/OwnerRecoveryHistoryPage.tsx), [StaffHandoversPage.tsx](../../frontend/src/features/staff/StaffHandoversPage.tsx), [StaffHandoverReleasePage.tsx](../../frontend/src/features/staff/StaffHandoverReleasePage.tsx)): resolves individual handover routes cleanly via bounded (`limit=100`, up to `5` pages / `500` records) `owner/pickups/` and `staff/{org}/pickups/` list reads, supports staff cancel (`clear_approval` toggle), partial-failure-safe reschedule (`cancel` + `schedule-pickup`), and atomic completion without fabricating OTPs/QR codes/couriers/custody logs. |
| FE-G08 | No embedding status endpoint or automatic refresh; provisional evaluation. | Phase 5.8 documents explicit refresh_embeddings and verifies eligibility after withdrawal. |
| FE-G09 | Registration/recovery and admin/owner found-report pairs not exported. Admin APIs and Django admin exist. | Registration/recovery handled in 5.4 (`TD-047`); in 5.11 ([PHASE_5_11_ADMINISTRATION_REPORT.md](PHASE_5_11_ADMINISTRATION_REPORT.md)), full tenant/platform administration and public found-report intake remain retained in Django Admin and existing REST APIs without unapproved React admin screens, while route-guard recovery links, unassigned-admin disclosures, `StaffShell` role badges, and landmark accessibility fixes are integrated cleanly. |

| FE-D01 | Component & route localization + EN/ML Playwright `axe-core` verification. | Resolved across Phases 5.2–5.14, including `common.ts` Malayalam pagination WCAG 2.5.3 `label-content-name-mismatch` fix and `[t]` form-preservation fixes verified by `14` live `axe-core` scans (`0` violations) and `9/9` Playwright E2E tests. Manual Orca/NVDA desktop walkthrough and native Malayalam copy review remain documented open checks. |

These gaps constrain individual later phases and Phase 5.15 readiness review. Core endpoints remain unchanged without owner approval.
