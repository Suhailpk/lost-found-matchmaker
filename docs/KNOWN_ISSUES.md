# Known Issues & Constraints

## KI-001: Port 6380 Occupied on Development Host
- **Status:** Open (informational)
- **Details:** Port `6380` is currently bound by an existing `fumus_redis` container.
- **Workaround:** Use port `6381` (verified available) when Redis is introduced in a later phase.

## KI-002: Tight Root Disk Space (~11 GB Free)
- **Status:** Monitoring
- **Details:** Root partition (`/`) has ~11 GB free after `postgres:16` image pull and `.venv`/`node_modules` installation. Installing heavy ML packages (PyTorch/CLIP) later will require careful disk management or clearing additional caches.

## KI-003: Starter Dependencies Not Yet Installed
- **Status:** Resolved in Phase 2.4–2.6
- **Details:** `setup.sh` has been executed; `.venv/` and `node_modules/` are installed and verified locally (and excluded from Git).

## KI-004: Primary Staged Dataset Incomplete & Pending Review (Phase 4.2 / 4.3)
- **Status:** Open (Pilot-ready, Final Evaluation Blocked)
- **Details:** Only `5` of `30` primary staged item IDs (`14` photos) plus `1` pilot_extension `footwear` item (`4` photos) are populated from `Matchmaker-photos-01.zip`, and all `24` personal photos remain `pending` owner confirmation in `owner_review_checklist.csv` (`capture_plan.csv`). After quarantining `7` unsuitable external files, `17` approved single-view external images remain (`text_to_image_and_distractor_only`), and `notebooks` (`0` items), `water_bottles` (`1` personal), `mobile_chargers` (`1` external), and `keys` (`1` external) have sparse coverage.

## KI-004: Tenant composite foreign key verification

- **Status:** Resolved in Phase 3.2.
- **Details:** Verified the two assignment foreign keys on disposable PostgreSQL 16.16, including bulk and direct-SQL mismatch rejection and migration reversal and reapplication.
- **Tracking:** [Implementation plan](database/IMPLEMENTATION_PLAN.md)

## KI-005: Prototype policies require production review

- **Status:** Open for production readiness.
- **Details:** The approved prototype policies cover tenant access, catalog visibility, verification, rewards, retention, V1 matching and cross-organization lost reports. Review retention limits and dispute holds before real-world deployment. Confirm risk thresholds and financial controls before enabling the relevant workflows.
- **Tracking:** [Approved decisions](database/DATABASE_DESIGN.md#confirmed-operating-decisions)

## KI-006: Audit deployment roles and authorized retention

- **Status:** Open for deployment and retention work.
- **Details:** Provision separate non-owner runtime and migration roles before deployment. Grant the runtime audit table read and insert privileges only, with sequence usage. The append-only trigger blocks UPDATE and DELETE, while TRUNCATE and trigger/schema changes require separate privilege controls. An authorized retention process must apply the approved schedule and honor dispute holds.
- **Tracking:** [Audit database controls and retention](database/AUDIT_LOGGING.md#database-controls-and-retention)

## KI-007: Downgrading after inventory audit events exist

- **Status:** Open for deployment planning.
- **Details:** Reversing the audit registry migration reinstates the Phase 3.3 allowlist. PostgreSQL rejects that downgrade when inventory audit rows exist. The migration preserves that history. Plan a compatible schema rollback or use a forward fix once inventory has generated audit events.
- **Tracking:** [Phase 3.4 learning notes](learning/PHASE_3_4_EXPLANATION.md)

## KI-008: Location eligibility can change after a lost report opens

- **Status:** Expected lifecycle behavior.
- **Details:** Organization opt-out, suspension or location deactivation can leave an open report with no currently eligible candidates, while its owner-private links remain intact. The owner can add an eligible location or close the report. The eventual matcher must recheck eligibility at read time.
- **Tracking:** [Lost report workflow](database/STATUS_WORKFLOWS.md#lost-reports)

## KI-009: Production image storage and cleanup operations

- **Status:** Open for deployment planning.
- **Details:** Give the app a private durable volume outside web-server and static-file roots. Schedule the authorized image purge command after verifying retention and dispute-hold policy. Operators need storage reconciliation for process crashes or failures during upload compensation. Revocation controls subsequent reads. Bytes already downloaded or part of an in-progress response cannot be recalled.
- **Tracking:** [Phase 3.6 operation and deployment](learning/PHASE_3_6_EXPLANATION.md)

## KI-010: Claim evidence retention and attachment scope

- **Status:** Follow-up for release and retention planning.
- **Details:** Phase 3.7 accepts statements and bounded JPEG or PNG attachments. Additional document formats require format-specific validation. Private evidence uses a dedicated root inside the same private storage pattern as inventory images. Phase 3.11 implements dispute-aware attachment cleanup. Production scheduling and maintenance authority remain open.
- **Tracking:** [Phase 3.7 learning notes](learning/PHASE_3_7_EXPLANATION.md)

## KI-011: Verification operations and rollback boundaries

- **Status:** Follow-up for later workflows.
- **Details:** Staff classify risk using approved high-value, suspicious and disputed categories. Numerical thresholds and reviewer reassignment after loss of access require policy decisions. Release rechecks observed risk and current independence. Deployment procedure for retained handover history and dispute handling remains open. Audit migrations block downgrade when a recorded verification or handover event would become invalid.
- **Tracking:** [Phase 3.8 learning notes](learning/PHASE_3_8_EXPLANATION.md)

## KI-012: Held items have no publication command

- **Status:** Resolved in Phase 3.11.1.
- **Details:** The API and domain services now perform reviewed publication. The integration test uses actual intake, upload, moderation and publication before competing claims and physical handover.
- **Tracking:** [Publication workflow](PHASE_3_11_1_PUBLICATION_WORKFLOW.md)

## KI-013: Prototype retention deployment decisions

- **Status:** Open for production readiness.
- **Details:** Confirm whether any tenant-owned retention may be shorter than the platform default. Approve separate verification and audit purge authority, operating roles, backups and hold reconciliation before enabling destructive retention. Existing evidence and photo deletion requests are separately retryable. Temporary search uploads, chat and AI-derived records will need lifecycle integration when implemented.
- **Tracking:** [Phase 3.11 operational controls](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)

## KI-014: Production transport and cookie settings

- **Status:** Open for deployment. Local development uses HTTP.
- **Details:** The Phase 3.12 deployment check reported W004, W008, W012 and W016. Validate TLS termination, redirect behavior, secure cookies and HSTS rollout before handling real traffic.

## Phase 3.12 triage

No unresolved critical or high prototype blocker was found. Severity here concerns progression of the local prototype. Deployment gates still require resolution before real use. The [review](PHASE_3_12_BACKEND_READINESS_REPORT.md) records the high, medium and low-impact findings fixed during validation.

| Issue | Classification | Component and evidence | Business impact and action | Status |
| --- | --- | --- | --- | --- |
| KI-001 | Low | Host listener confirmed on 6380 | Avoid a collision. Recheck 6381 if Redis is ever needed. | Informational |
| KI-002 | Medium | Root filesystem had about 11 GB free during review | Model downloads could fill disk. Budget RAM and disk before selecting artifacts. | Monitoring |
| KI-003 | Low | Virtual environment, pip check and Vite build work | Original setup obstacle cleared. Keep generated dependencies ignored. | Resolved |
| KI-004 | High | Assignment SQL and bulk-write tests reject tenant mismatches | Prevents foreign-site authority. Retain both composite keys. | Resolved |
| KI-005 | Deferred production concern | Prototype risk and financial rules lack deployment sign-off | Confirm thresholds, dispute handling and financial controls with owner before rollout. | Open |
| KI-006 | Deferred production concern | Audit DML tests pass. Owner privileges remain powerful. | Separate runtime, migration and maintenance roles to prevent history loss. | Open |
| KI-007 | Medium | Populated audit 0007 → 0006 refusal reproduced | An ordinary downgrade can fail. Prefer compatible forward fixes and tested backups. | Open |
| KI-008 | Future enhancement | Stored owner selections survive opt-out | Recheck eligible locations before matching and support an empty result. | Expected |
| KI-009 | Deferred production concern | Storage tests cover retries, not process crashes | Provision private durable storage, upload limits, reconciliation and restore procedures. | Open |
| KI-010 | Future enhancement | Only bounded JPEG/PNG plus statements are supported | Other evidence formats need validation and policy before acceptance. | Deferred |
| KI-011 | Medium | Decisions require the recorded primary reviewer | Loss of assignment can stall review. Owner must specify reassignment and risk policy. | Open |
| KI-012 | High | Session tests publish a real moderated backpack before handover | Genuine listings can enter recovery. Retain both competing-claim tests. | Resolved |
| KI-013 | Deferred production concern | Guarded execution off, audit and verification counts only | Owner must approve bounds and controlled purge authority. Preserve history meanwhile. | Open |
| KI-014 | Deferred production concern | Four transport and cookie warnings | Real sessions require secure deployment settings and proxy verification. | Open |


## Phase 4 planning follow-ups

- **AI-001 — Model selection and license (Phase 4.8 resolved; Phase 4.11–4.14 PG16 calibration measured).** Screened out research-only `apple/MobileCLIP-S0` (`apple-amlr`) and `openai/clip-vit-base-patch32`, selected MIT-licensed `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (`1a25a446712b`, `512`-D FP32 `model.safetensors`, `996.29 MB` calibration peak RSS), and in Phase 4.14 calibrated provisional Mode A `weighted 50/50` (`t=0.20`, `26/28` Top-1 / `28/28` Top-3 / `1/20 = 5%` expanded FPR, `"No close match."` rejection) plus synthetic Mode B (`t=0.55`) and Mode C (`t=0.30`), noting that same-category lookalike external `power_banks` (`0.7404` cosine) still exceed `t=0.55` under image-only matching and always require staff verification. [Phase 4.11 report](ai/PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md) · [Phase 4.12 report](ai/PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md) · [Phase 4.13 report](ai/PHASE_4_13_HYBRID_COMBINED_MATCHING.md) · [Phase 4.14 report](ai/PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md)
- **AI-002 — Language quality and lexical matching limitations (open, pre-4.7 items resolved).** Phase 4.7 resolved the two pre-4.7 preprocessing review items (`v4.5.1` word-boundary phrase matching and accented Latin token preservation via `LATIN_LETTER_CLASS`) and strengthened Phase 4.6 saved-report date guarding plus `revalidate_candidates()` coverage for scoring-relevant descriptions, category names, and discovery dates. Remaining lexical limitations documented in [Phase 4.7 report](ai/PHASE_4_7_TFIDF_REPORT.md): unseen Manglish spellings, semantic synonyms (`rucksack` vs `backpack`), background character n-gram overlap (mitigated by Phase 4.14 `t=0.20` continuous threshold, `allow_degraded_acceptance=false`), and syntactic negation scope (`red zip, not a red bag`). [Requirements](ai/AI_REQUIREMENTS.md) · [Phase 4.5 report](ai/PHASE_4_5_PREPROCESSING_REPORT.md) · [Phase 4.6 report](ai/PHASE_4_6_CANDIDATE_FILTERING.md) · [Phase 4.7 report](ai/PHASE_4_7_TFIDF_REPORT.md)
- **AI-003 — Dataset and evaluation (owner-approved local evaluation; final evaluation false).** Local dataset has `48` source images, `23` active pilot items, and `35` evaluation queries. Under `TD-039` (`2026-12-21`), all `24` personal photographs (`6` groups: `15` calibration, `9` heldout; `owner_review_checklist.csv`; `24` approved / `0` pending via `audit_personal_dataset_permissions()`) are owner-approved for local evaluation of privacy-safe derivatives with strict held-out isolation preserved and `7` quarantined external images excluded. `ready_for_final_evaluation` remains `false` (`is_provisional = true` in [thresholds_v4_14.json](../backend/matching/config/thresholds_v4_14.json)) until Phase 4.16 calibration/evaluation completes and the primary staged item target (`>= 30`) is addressed. [Dataset](ai/DATASET_DESIGN.md) · [Evaluation](ai/EVALUATION_STRATEGY.md) · [Phase 4.14 report](ai/PHASE_4_14_RANKING_THRESHOLD_CALIBRATION.md)
- **AI-004 — Temporary and derived data lifecycle (Phase 4.10 hold-aware purge implemented; deployment tuning deferred).** Phase 4.10 implemented `ItemEmbedding` `on_delete=PROTECT` coordination inside `purge_requested_image()`, PostgreSQL `DisputeHold` `BEFORE DELETE` guards, `15`-minute interrupted `pending` recovery, and bounded backoff retries (`5` attempts), while leaving `Matching` abuse limits, production upload quotas, and scheduled background cleanup cron configuration deferred to operational sign-off. `KI-013`, `KI-014`, and other Phase 3 deployment concerns remain open. [Privacy](ai/PRIVACY_AND_SECURITY.md) · [Phase 4.10 report](ai/PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md)

- **AI-005 — Phase 4.4 resource monitoring.** AI environment adds 609 MiB installed. Available RAM after setup was 2,227 MiB and free root disk 9.8 GB. Recheck before any model downloads. Phase 4.3 dataset final evaluation remains false until owner rights/privacy and remaining staged capture are addressed.


### OP-001 / AI-006: Single-Process In-Memory Throttles & Production Prerequisites

- **Phase:** 4.15 (`POST /api/v1/matching/search/`)
- **Status:** Operational policy **approved (`TD-038`, `2026-12-21`) for local MVP and controlled pilot testing**; mitigated fail-closed in production (`DEBUG=0`).
- **Details:**
  - Single-process in-memory sliding-window rate limits (`5/min/account`, `20/min/IP` on `REMOTE_ADDR`) and single-slot semaphore (`MATCHING_MAX_CONCURRENT_INFERENCE=1`) only enforce consistency within a single Django process (`gunicorn -w 1` / dev server). Multi-worker deployment in `DEBUG=0` remains blocked (`503 matching_unavailable` via `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=False`) until backed by a shared store (e.g., Redis) and explicit reverse-proxy `client_max_body_size` / trusted-proxy headers.
  - Python `concurrent` request deadline (`MATCHING_REQUEST_DEADLINE_SECONDS=30.0s`) stops waiting after deadline, but cannot preempt an already executing C++ OpenCLIP forward pass mid-call.
  - Operational limits (`512` chars, `8 MiB` file, `8.25 MiB` multipart, `5/min/account`, `20/min/IP`, `1` slot / `0.0s` queue, `30.0s` deadline, `1800s` temp TTL) are approved for local MVP and pilot use (`TD-038`); `24` personal photograph derivatives are approved for local evaluation (`TD-039`, held-out isolated). Provisional `thresholds_v4_14.json` freeze (`is_provisional=false`) and shared multi-worker stores remain required before `DEBUG=0` production enablement.


### AI-007: Held-Out Pilot FPR on Same-Category Lookalikes & Double-Typo Retrieval (Phase 4.16)

- **Phase:** 4.16 (`thresholds_v4_16.json`, limited pilot evaluation)
- **Status:** Open diagnostic limitation (documented honestly; `is_provisional=true`, `ready_for_final_evaluation=false`).
- **Details:**
  - While real independent personal multi-view image retrieval reached `4/4` (`100%`) Top-1/Top-3 on held-out umbrella & wristwatch photos and overall authored Top-1/Top-3 reached `9/10` (`90%`), authored negative text FPR was `2/4` (`50%`; `3/4` before fixing `q-0026` `incorrect_date` harness date-filter omission).
  - Both held-out text false positives stemmed from shared material/category/colour nouns (wrong-colour leather wallet against catalog wallets, and dark protective case against black earbuds cases) clearing `t=0.20`; the sole positive miss resulted from simultaneous misspellings in English colour and object tokens.
  - Primary staged cohort remains `5/30` items (`25`-item shortfall); production deployment requires `DEBUG=0` safeguards, multi-worker admission backing, and expanded independent calibration data before any `final_frozen` threshold promotion.


### OP-002 / AI-008: Worker Cold Initialization & Multi-Worker Cache Independence (Phase 4.17)

- **Phase:** 4.17 (Performance Optimization)
- **Status:** Known operational constraint documented alongside `OP-001`.
- **Details:**
  - Warm per-request API latencies are well below target (`220.77–397.66 ms` median at 23 pilot items, `1,254.32 ms` combined median / `1,502.32 ms` p95 at 300 gallery images), and `.venv` Django startup remains free of ML imports (`0` loaded ML modules).
  - Genuine cold initialization in a fresh AI worker remains `~7.04–7.14 s` (driven by `4.51 s` `torch`/`transformers` import and `1.72 s` mandatory SHA-256 verification of the 581 MB model directory); production workers serving live traffic should run `--preload` or opt-in `MATCHING_PREWARM_ON_STARTUP=1` (`0` default).
  - Process-local bounded caches (`KeywordIndex` max `8`, `ThresholdPolicy` max `8`, `ModelRecipe` max `8`) do not share state across multiple OS worker processes, though `corpus_fingerprint` and file SHA-256 keys guarantee stale/revoked data is never served within any worker.

## Phase 4.18 verification and outstanding gates

- **AI-003 (high, full evaluation):** TD-039 approval confirmed locally, 24 approved personal derivatives, 5 distinct primary items of 30 required. Add 25 primary staged items with independent viewpoints and fresh split; ready_for_final_evaluation remains false. No new permissions assigned.
- **AI-007 (high, full evaluation/production):** 2/4 no-match false positives in the authored harness-corrected diagnostic, one wrong positive retrieval, two contradiction-induced combined calibration false positives. Preserve historical held-out evidence; new hard negatives and calibration plus untouched validation are required.
- **OP-001 / OP-002 (high, production):** process-local rate limit and one inference slot, no shared production limits, ~7s genuine cold, unbounded distinct rate bucket keys over long process lifecycle. 4.18 rejects late successful results and protects active local spool leases. Native computation cannot be forcibly cancelled by the deadline. Arrange shared bounded expiry/admission, proxy/body/timeouts, approved orphan cleanup and monitoring before public deployment.
- **AI-009 (resolved for local prototype in Phase 5.15):** Phase 5 (`5.1`–`5.15`) replaced the temporary development connection screen with the complete 26-route bilingual React SPA (*Rediscover × The Archive*) integrated against Django session auth, owner lost reporting, AI multimodal matching (`/search`, `/search/match/:itemId`), staff intake/publication, ownership claims/verification, and handover recovery. Production blockers below (`AI-003/007/010`, `OP-001/002`, `AUTH-002`, `KI-006/013/014`, `FE-A01`) remain enforced.
- **KI-013/KI-014/KI-006 (production):** retention, HTTPS/cookie and role/purge decisions remain open; preserve audit history and protective defaults. KI-012 remains resolved.
- **Licensing and broader dependency review (production/distribution):** pinned weights declare MIT; Transformers code is Apache-2.0. External approved source attribution and share-alike requirements apply; full transitive notices and vulnerability review before public distribution. Do not redistribute personal dataset.
- **Test harness isolation (resolved):** direct unittest discovery exposed a Phase 4.16 API/offline parity fixture left behind by an ordinary unittest class, which contaminated the subsequent global image-count test. Use Django's TransactionTestCase cleanup after positive disposable DB verification. Historical test counts and evidence unchanged.

The [final review](ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) is the detailed backlog and readiness evidence.

- **AI-010 (high, production):** the exact LAION CLIP revision model card identifies intended use as research, places deployed use outside its scope, and limits intended language use to English. MIT metadata alone does not settle downstream suitability. Retain only a controlled local research demo; before deployment evaluate appropriate model and licensing/usage policy with the owner.
- **AUTH-001 (resolved for local prototype in Phase 5.4):** Browser session API now provides guest CSRF, registration, login/logout and verified account capabilities. See [auth contract](frontend/AUTHENTICATION_API_CONTRACT.md).

## Phase 5.1 frontend design and API gaps

- **AUTH-001 / FE-G01 (resolved for local prototype in Phase 5.4):** Real session, profile, password change and local recovery routes implemented and tested. Registration and recovery are design extensions awaiting visual review.
- **FE-G02 (resolved in Phase 5.3):** Added same-origin `/item-images` Vite proxy in `frontend/vite.config.ts` and verified live against isolated Django (`200` approved public photo with `no-store`, `404` guest/cross-role private denial, `200` scoped cookie forwarding, immediate `404` on revocation).
- **FE-A01 (medium, owner review required):** Upstream photography rights, photographer attribution, and third-party brand clearance (`KEEGO` water bottle) are unconfirmed for Stitch PNG `public_landing_desktop/images/image_1.png` (`c1332973b5ca`, 1200×896) and the other 8 unique Stitch PNG hashes (`frontend/.stitch-reference/`). Landing page currently renders original bespoke archival illustration `ArchiveStillLifeFigure.tsx`; confirm license/replacement before publishing external raster photography.
- **FE-G03–G09 (medium, later features):** staff generic inventory editing, per-item custody history, server filtering/sorting/counts, pickup detail/rescheduling, owner status timeline and embedding readiness remain incomplete or absent. Phase 5.8 resolved the assigned single-item read; page-local filtering and explicit embedding refresh are documented. Some Stitch mock controls/fields do not map to backend. No dedicated admin screen pair; the owner approved the minimal staff found-report queue adaptation in 5.8. See [actual API integration gaps](frontend/API_INTEGRATION_MATRIX.md#integration-gaps); defer unsupported operations or review scoped changes in their milestone.
- **FE-D01 (medium -> resolved across primitives, localized EN/ML routes, visual/motion refinement, and Phase 5.14 E2E WCAG remediation in 5.2–5.14; manual AT follow-up):** Shared component primitives and all `26` route templates enforce semantic labels (`FormLabel`/`FormField` and semantic `<label htmlFor>` in `ImageUpload`), localized informative image/illustration alt attributes (`ArchiveStillLifeFigure`, `BrandMark`, `ImageFallback`), WCAG 2.5.3 `label-content-name-mismatch` compliance in both EN and ML `Pagination` controls (`common.ts` fixed in Phase 5.14), configurable sequential heading levels (`headingAs`), visible `:focus-visible` outlines with `84px` sticky-nav `scroll-padding`/`scroll-margin` clearance (`base.css`), CSS-only calibrated motion (`100ms`–`420ms`) with dual `prefers-reduced-motion: reduce` guards, fixed `13` undefined CSS variables (`motion-and-refinement.test.tsx`), mathematically verified WCAG 2.2 AA contrast tokens, modal/pagination landmark uniqueness, `0px` horizontal overflow across `320px`–`1440px` in EN and ML, self-hosted `Noto Sans Malayalam` rules, and `1,687` EN/ML key + placeholder parity. Host `/usr/bin/orca` `46.1` and `/usr/bin/speech-dispatcher` exist, but live Orca/NVDA desktop walkthrough and native Malayalam copy review remain unexecuted manual steps documented in [Phase 5.14 report](frontend/PHASE_5_14_INTEGRATION_E2E_REPORT.md).
- **FE-T01 (resolved for Phase 5 in Phase 5.15; Phase 5 readiness closed):** Node 20-compatible Vitest + React Testing Library + `user-event` + `axe-core` passes **`96/96` across `16` files**, isolated Playwright Chromium E2E passes **`9/9` across `4` specs** (`1` explicitly labeled mocked fault-injection test, `8` real stack tests), combined with **`353` Django** (`5` PG16 thread-concurrency/security tests), **`15` dataset**, **`8` pretrained**, and **`41` AI/ML** tests (**`522/522` post-final-edit total**, `0` prod `npm audit` vulnerabilities, `vite build` `0` warnings). Phase 5.15 review is complete ([PHASE_5_15_FINAL_FRONTEND_REVIEW.md](frontend/PHASE_5_15_FINAL_FRONTEND_REVIEW.md)); manual Orca desktop walkthrough, native Malayalam linguistic review, `AI-003/007/010`, `OP-001/002`, `AUTH-002`, `KI-006/013/014`, `FE-A01`, and `FE-G08/FE-G09` remain open at their respective gates.

- **AUTH-002 (deferred production concern):** Email verification and activation, verified email change, real delivery, shared rate limits and secure transport are outstanding. Current users are unverified, email read-only and recovery local-only. Externally provisioned case-insensitive identity conflicts fail closed; administrative provisioning must avoid collisions. [Auth architecture](frontend/AUTHENTICATION_ARCHITECTURE.md)
- **Localhost demo catalog & matching runtime mode (operational note):** Persistent local PG16 (`55432`) contains the owner-populated synthetic demo catalog (`Demo Campus Archive`, `count: 6`); empty/unseeded setups can still populate via `.venv-ai/bin/python backend/manage.py seed_local_demo_data --confirm-local-demo`. Running Django via ordinary `.venv` rather than `.venv-ai` (`bash experiments/start_matching_backend.sh`) cleanly leaves AI inference offline (`503 matching_unavailable` surfaced safely on `/search`). In headless Playwright sandbox E2E, direct `localStorage`/`sessionStorage` reads inside `page.evaluate` are restricted by webview policy; zero Web Storage persistence is verified directly via Vitest (`handover-and-recovery.test.tsx`, `claims-verification.test.tsx`, `match-detail-comparison.test.tsx`, `search-workspace.test.tsx`, `owner-reports.test.tsx`, `auth-workflows.test.tsx`) alongside clean reload/logout resets in live Chromium. [Phase 5.10 Report](frontend/PHASE_5_10_CUSTODY_AND_HANDOVER_REPORT.md)

- **FE-G08 (manual prototype operation):** Staff publication and withdrawal use existing eligibility rules; the explicit CPU refresh_embeddings command processes approved eligible images. No embedding-readiness API or automatic worker exists. [Phase 5.8 report](frontend/PHASE_5_8_STAFF_DASHBOARD_AND_INVENTORY_REPORT.md).
- **FE-G06 (resolved in Phase 5.9):** Owner and staff claim routes satisfy `FE-G06` honestly without inventing claimant identities or request notes.
- **FE-G07 (resolved in Phase 5.10 with bounded list lookup & disclosed exclusions):** [OwnerHandoverDetailPage.tsx](../frontend/src/pages/OwnerHandoverDetailPage.tsx), [OwnerRecoveryHistoryPage.tsx](../frontend/src/pages/OwnerRecoveryHistoryPage.tsx), [StaffHandoversPage.tsx](../frontend/src/features/staff/StaffHandoversPage.tsx), and [StaffHandoverReleasePage.tsx](../frontend/src/features/staff/StaffHandoverReleasePage.tsx) resolve pickup targets cleanly via bounded (`limit=100`, up to `5` pages) `owner/pickups/` and `staff/{org}/pickups/` reads and support held custody transfer (`StaffItemDetailPage`), staff schedule/cancel/reschedule, and atomic release completion without fabricating per-item custody logs, bin IDs (`FE-G03`), owner reschedule APIs, OTP/QR codes, or courier options. [Phase 5.10 Report](frontend/PHASE_5_10_CUSTODY_AND_HANDOVER_REPORT.md).
- **FE-G09 (deferred admin UI & public found-report UI resolved for Phase 5.11 scope):** Privileged tenant administration (`catalog/`, `locations/`, `memberships/`, `assignments/`, `audit/`, `retention/`, `dispute-holds/`, `inventory-export/`), platform controls, and public found-item report submission lack approved Stitch screen pairs and remain retained in Django Admin and existing backend REST APIs ([PHASE_5_11_ADMINISTRATION_REPORT.md](frontend/PHASE_5_11_ADMINISTRATION_REPORT.md)). Guard recovery navigation, unassigned-admin clarity, role badges in `StaffShell`, and unused placeholder cleanup are implemented cleanly without unapproved dashboards or permissions.
