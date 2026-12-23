# Technical Decisions

## TD-001: Local Port Allocation
- **Decision:** Use `8002` for Django, `5174` for Vite/React, `55432` for PostgreSQL, and `6381` (recommended) for future Redis.
- **Reason:** Ports `8000`, `5173`, and `6380` are currently occupied by existing local containers (`jobagent_backend`, `fumus_frontend`, `fumus_redis`), which must remain untouched.

## TD-002: Modular Monolithic Architecture
- **Decision:** Keep `accounts`, `inventory`, `matching`, and `claims` as modular Django apps inside a single backend service.
- **Reason:** Simplifies local development on 8 GB RAM hardware while maintaining clean domain boundaries.

## TD-003: Deferred ML Dependencies
- **Decision:** Do not install PyTorch, CLIP, or Scikit-learn during Phase 2.1/2.2.
- **Reason:** Keeps initial setup fast and lightweight on 12 GB available disk space and 8 GB RAM; ML will be added in its dedicated phase.

## TD-004: GitHub No-Reply Commit Email
- **Decision:** Configure local `user.email` to `85439501+Suhailpk@users.noreply.github.com`.
- **Reason:** Protects personal email privacy in public commit history.

## TD-005: Environment-Variable-Driven DB & Port Defaults
- **Decision:** Use `os.getenv` / shell parameter defaults in `backend/config/settings.py`, `compose.yaml`, `start.sh`, and `frontend/vite.config.ts` while preserving default ports (`8002`, `5174`, `55432`).
- **Reason:** Keeps configuration consistent with `.env.example` without exposing backend secrets to Vite client bundles.

## TD-006: Phase 4.2 Local Import Remapping & External Supplementary Separation
- **Decision:** Remapped `watch` from `import-map.csv`'s suggested `itm-0023` to `itm-0024` (matching `watches` in `capture_plan.csv`), kept `sandals` (`footwear`) in `originals/reserve/sandals/`, and stored all `24` single-view external licensed images in `originals/external/` + `originals/supplementary/` as `text_to_image_and_distractor_only`.
- **Reason:** Preserves the 30-item staged `capture_plan.csv` schema integrity and keeps single-view external images separate from verified multi-view image-to-image evaluation cohorts.

## TD-006: Tenant membership and location scope

Use a shared PostgreSQL database and shared User identity. The organizations app owns tenant membership and explicit staff-to-location assignments. A user may have independent memberships in multiple organizations. Require an explicitly selected organization for staff operations and resolve each privilege within it. Use scoped queries and authorization services, with PostgreSQL multi-column foreign keys for critical tenant and item agreement. Organization roles are independent of Django admin access. [Design and trade-offs](database/DATABASE_DESIGN.md), [Constraints](database/DATABASE_CONSTRAINTS.md)

## TD-007: Separate submission, custody, ownership and handover

Accept a public submission and confirm receipt when creating the physical inventory record. Keep discovery location distinct from custody location. Use transactional claim approval, an append-only verification log, conditional uniqueness, and a separate handover record for the final transfer. [Status workflows](database/STATUS_WORKFLOWS.md)

## TD-008: Restricted storage and historical events

Serve listings through a public field allowlist and approved image derivatives. Keep originals, evidence and identifying details access-controlled. Use tenant-scoped audit events for operational history and finder attribution. V1 stores image embeddings and model versions. V2 can persist match history. V3 can persist the finder eligibility case. [Design and trade-offs](database/DATABASE_DESIGN.md)

## TD-009: Public catalog opt-in and private cross-organization loss reports

Organizations opt in with `public_catalog_enabled` initially false. Staff also approve each found item for publication. Keep original photos, private details and exact discovery locations confidential. An owner can submit one private LostReport with a LostReportLocation per selected location across participating organizations. Matching reads approved public inventory. Staff authority remains bounded by the selected organization for claims, found inventory and custody.

## TD-010: Risk-based verification and staged finder rewards

Ordinary claims may have the same authorized approver and handover actor. Require an independent additional verification for high-value, suspicious or disputed cases. Staff cannot approve their own claim or finder contribution.

Verified custody can earn partial digital points. Recovery can earn additional points and optional money. Staff may receive digital recognition. Staff monetary rewards require organization policy and independent approval. Deduplicate by award stage and prohibit self-approval.

## TD-011: Retention defaults and dispute holds

Apply platform defaults with bounded tenant configuration. Active disputes block premature deletion. The documented prototype schedule requires review before real-world use. [Retention schedule](database/DATABASE_CONSTRAINTS.md#prototype-retention-defaults)

## TD-012: AI matching required in V1

V1 includes TF-IDF, Malayalam-to-English translation, CLIP text-to-image matching, image embeddings, model versions, a similarity threshold, up to three suggested results, no-close-match handling and evaluation. The embedding tables belong to the dedicated AI phase before the V1 release. Persistent MatchResult history moves to V2. [Implementation plan](database/IMPLEMENTATION_PLAN.md)

## TD-013: Enforce tenant agreement in location assignments

StaffLocationAssignment uses an active flag and one reusable row per membership and location. Keep ordinary Django foreign keys and add immediate PostgreSQL composite foreign keys in a reversible SQL migration. Each pair uses the assignment's organization ID with the related membership or location ID. Scope role and location access in the authorization helpers using an explicit organization ID. [Phase 3.2 explanation](learning/PHASE_3_2_EXPLANATION.md)

## TD-014: Transactional audit events and explicit platform grants

Organization commands persist mandatory audit events in the same transaction. The registry permits only finite typed metadata schemas and originally covered four organization subject types. It now covers eight subject types including inventory, claims and handovers. PostgreSQL validates event shapes and subject scope on insert and rejects updates and deletes through triggers. Retention needs separate controlled authority and review. Tenant admins read their scoped events. Platform lifecycle and exceptional tenant audit review require distinct permissions granted directly to an active account. [Audit architecture](database/AUDIT_LOGGING.md)

## TD-015: Found report conversion and custody history

A report is private at submission. Staff attest to physical receipt, supply a separate item description, and convert the report into a held item at its intake location. PostgreSQL links the item to the accepted report's organization, reviewer and receipt timestamp. Transfers in this phase act on held items, require both assigned locations, preserve discovery details, and record only the origin and destination identifiers in audit metadata. [Phase 3.4 learning notes](learning/PHASE_3_4_EXPLANATION.md)

## TD-016: Preserve at least one location on open lost reports

Owner commands lock the report before changing selected locations or status. PostgreSQL also checks the location count at transaction completion on opening, unlinking or reparenting. A draft may have zero links. Eligibility uses the selected location's active status and its active organization's catalog opt-in. Later opt-out or deactivation leaves the owner's stored links intact for correction and makes those locations ineligible for future matching. [Phase 3.5 learning notes](learning/PHASE_3_5_EXPLANATION.md)

## TD-017: Private originals and gated, separately moderated derivatives

Keep both image variants in private storage and serve only through narrow Django reads. An original requires an active owner or staff assignment at the current custody site. Approve a metadata-free preview explicitly, using a review token that rotates on revocation. Public reads also require current parent and tenant visibility. A deletion request hides the image and retains the keys until an idempotent storage purge succeeds. [Phase 3.6 operation and deployment](learning/PHASE_3_6_EXPLANATION.md)

## TD-018: Tenant-safe claims and private evidence

The listed item determines the claim's organization. Composite foreign keys bind the item and tenant, and bind any optional linked lost report to the claimant's owner ID. A partial unique index limits one active claim per claimant/item pair. Staff projections leave out the owner's private report and raw file keys. Evidence uses the existing bounded JPEG/PNG validator and private-file transaction pattern. [Phase 3.7 learning notes](learning/PHASE_3_7_EXPLANATION.md)

## TD-019: Record reviewer assignment, risk and atomic reservation

Keep the primary reviewer and current risk on Claim so an elevated case cannot lose its classification between commands. Record each verification decision as an immutable row. Elevated approval requires current, independent verification of the evidence. Approval appends verified history, approves one claim and reserves its listed item in one transaction. Revocation appends history, cancels the approved claim and returns the item to held. Tenant audit entries carry the action and risk level, with detailed notes restricted to scoped verification history. [Phase 3.8 learning notes](learning/PHASE_3_8_EXPLANATION.md)


## TD-020: Record staff-attested pickup and separate recovery attribution

Assigned staff confirm the recipient matches the approved claimant, attest to acknowledgement and record observed risk. The service generates an opaque confirmation reference, excluded from claimant and assigned-staff query projections and from audit metadata. Staff record a new escalation and obtain authorized independent verification before elevated-risk release. Verified receipt and recovery are separate audit events for a future finder reward program. [Handover workflow](database/STATUS_WORKFLOWS.md#handovers)

## TD-021: Scope API adapters and Django admin to existing domain services

Use UUID paths, explicit request and response fields, current owner or tenant query scopes, and server-side session authentication with CSRF. Admin uses one active organization selected in the session. Operational models show read-only summaries. The organization catalog action calls the existing audited service. [Phase 3.10 API and admin](PHASE_3_10_API_ADMIN.md)

## TD-022: Gate retention execution and preserve disputed data

Default to a dry run and require an explicit platform setting plus the execution flag for cleanup. Tenant-owned evidence and found photos have bounded policies. The platform defaults also act as minimums until shorter periods are approved. Owner reports use platform policy. Holds use protected rows, and cleanup serializes with hold writes on the relevant business records. Preserve immutable verification and audit history until a controlled purge policy is approved. [Operational controls](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)

## TD-023: Require a review revision before listing found inventory

Assigned custodians publish ordinary items with approved previews. A different authorized tenant administrator approves sensitive publication or a reasoned photo exception. Unknown categories start as sensitive. Keep public text, approximate location label and preview tokens on the reviewed revision. Manual and image-driven withdrawals preserve claims and custody. [Publication workflow](PHASE_3_11_1_PUBLICATION_WORKFLOW.md)

## TD-024: Enforce operational closure and current read authority

Archive only after tenant intake, custody, claims and pickups are closed. Deactivate a site only after pending intake and live custody have been handled. Check while holding the same tenant or location lock as competing operations. Owner-private report selections do not belong to the tenant and remain intact. Include admin membership or current assignment in the SQL that reads publication scope. Keep the exact reviewed token check when batching preview queries. [Readiness evidence](PHASE_3_12_BACKEND_READINESS_REPORT.md)


## TD-025: Phase 4 multilingual and multimodal retrieval requirements

The approved 1D–8D decisions are maintained in [AI requirements](ai/AI_REQUIREMENTS.md). Independently evaluate lexical, text-image, image-image and hybrid methods across permitted inventory. Support four language styles and explicit filters/expansion. Prioritize personally staged photographs, local CPU, evidence-based calibration and learning notebooks. The [AI roadmap](ai/IMPLEMENTATION_PLAN.md) controls milestone order. This extends TD-012 with additional languages and modalities.

## TD-026: Phase 4 candidate and embedding boundary (proposed)

The [AI architecture](ai/AI_ARCHITECTURE.md) reuses current publication and owner scopes. The [embedding design](ai/EMBEDDING_DESIGN.md) preserves model-version-first implementation and recommends PostgreSQL arrays plus exact scoring for the small gallery. Ad hoc query images and vectors remain ephemeral. Checkpoint, thresholds, fusion, language route and operational limits require experiments and review before implementation. Model weight terms and current resource estimates are recorded in [model research](ai/MODEL_RESEARCH.md). Phase 4.1 introduces no implementation or schema changes.

## TD-027: Pilot Footwear Extension, External Quarantine & Unfrozen Split (Phase 4.3)

- **Decision:** Keep the primary 30-item 9-category staged capture plan (`prepare_dataset.py`) unchanged while admitting the 4 brown wedge sandals photos as `pilot_extension` (`footwear`, `pilot-sandals-0001`), quarantining `7` unsuitable external files to `originals/quarantine/`, and maintaining an unfrozen pilot split (`seed=20261220`, `14` calibration / `9` heldout).
- **Reason:** Enables safe pilot experimentation and testing of all validation/leakage rules without silently altering the 30-item staged acceptance gate or committing unconfirmed personal approvals.


## TD-027: Separate CPU experiment workspace

Keep Django in .venv and install numerical and notebook packages in ignored .venv-ai, with a Python 3.12 Linux x86-64 wheel hash lock. Register a kernel inside that environment, serve JupyterLab on authenticated localhost port 8888 (explicit alternative port if occupied), and constrain notebook browsing to the experiment folder. See [Phase 4.4 setup and measurements](ai/PHASE_4_4_ENVIRONMENT.md). Neural dependencies remain deferred to their approved milestone.

## TD-028: Pure-Stdlib Versioned Multilingual Preprocessing Contract (Phase 4.5)

- **Decision:** Implement Unicode normalization, mark-aware tokenization, curated vocabulary (`v2026.12.4.5`), clause-scoped negation extraction, and bounded (`<= 3`) query alternatives using Python standard library modules inside `backend/matching/text_preprocessing.py` (`v4.5.0`) and `vocabulary.py`.
- **Reason:** Keeps Django startup free of ML dependencies, guarantees zero network/DB/logging side effects, and lets both Django services and `.venv-ai` notebooks import one shared contract without duplicate code. Neural translation/transliteration remains deferred to Phase 4.8 benchmarking.

## TD-029: Candidate Filtering Custody-Location & Unknown-Date Policy (Phase 4.6)

- **Decision:** Filter public inventory strictly on `FoundItem.custody_location` via `public_found_items()` and `FoundItem.found_on` (inclusive, never substituting `created_at`/`received_at`). Default `include_unknown_dates` to `True` when no date bounds are given and `False` when any date bound is given, with explicit boolean override in both cases; reject restricted/inactive/nonexistent UUIDs with one generic `InvalidCandidateScopeError`; and exclude changed candidates during `revalidate_candidates()`.
- **Reason:** Aligns matching scope with Phase 3 catalog/custody visibility, prevents SQL `NULL` confusion and existence leaks, and guarantees zero implicit search widening.

## TD-030: Lazy-Loaded Sparse TF-IDF Retrieval & Fingerprint Contract (Phase 4.7)

- **Decision:** Implement `backend/matching/keywords.py` (`v4.7.0`, alongside `text_preprocessing.py` `v4.5.1`) using pure Python stdlib for literal comparison, corpus assembly, SHA-256 snapshotting (`corpus_fingerprint`), freshness verification, and deterministic `(-score, UUID)` ranking, while lazy-importing `numpy`, `scipy.sparse`, and `scikit-learn` (`TfidfVectorizer` word `1–2`, char `3–5`, `smooth_idf=True`, `norm="l2"`, `strip_accents=None`, `lowercase=False`) inside `fit_keywords()` and `score_keywords()`. Aggregate bounded Phase 4.5 query variants (`<= 3`) via `np.max`, treat zero-signal queries cleanly, require `expanded=True` to widen saved-report dates, and extend `revalidate_candidates()` to invalidate snapshots when any scoring-relevant field (descriptions, category vocabulary, discovery date, revision, or previews) changes.
- **Reason:** Preserves Django's lightweight `.venv` without forcing ML dependencies onto `requirements.txt` or startup, prevents score inflation across bilingual variants, eliminates stale-index reuse after catalog edits, and provides a reproducible lexical baseline ahead of Phase 4.8 pretrained model selection.

## TD-031: Selected Pretrained Dual-Encoder Recipe & License Gate (Phase 4.8)

- **Decision:** Select `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` (pinned commit `1a25a446712ba5ee05982a381eed697ef9b435cf`, `MIT` license, `model.safetensors = 605.16 MB`, `512`-D FP32 L2-normalized vectors at `224x224`) recorded in `experiments/selected_model_recipe.json` (`recipe_version = "4.8.0"`), running CPU-only in `.venv-ai` (`torch==2.9.1+cpu`, `transformers==4.57.3`, `safetensors==0.8.0`, `OMP_NUM_THREADS=2`) with SHA-256 verification and `local_files_only=True` offline loading. Reject `apple/MobileCLIP-S0` (research-only `apple-amlr`), `openai/clip-vit-base-patch32` (lacks safetensors / research-scoped), `wkcn/TinyCLIP-8M` (`15/28` Top-1), `google/siglip-base-patch16-224` (`2.76x` slower CPU image inference and higher RAM), `google/siglip2-base-patch32-256` (`1.51 GB`), and `sentence-transformers` multilingual pair (no Malayalam alignment, heavy 2-model RAM).
- **Reason:** Achieves the strongest zero-shot calibration retrieval (`24/28 = 0.857` Top-1, `27/28 = 0.964` Top-3, `0.9048` MRR@3 with Phase 4.5 bilingual alternatives) within local laptop RAM (`936.16 MB` peak RSS, `3,313 MiB` free RAM) and SSD (`7.5 GiB` free), under a permissive MIT license and safe `safetensors` serialization without touching Django `.venv`.

## TD-032: Reusable Image Preprocessing, Lazy DualEncoder & White Alpha Policy (Phase 4.9)

- **Decision:** Implement pure-Pillow image validation/sanitization + lazy-NumPy `(3, 224, 224)` float32 preprocessing in `backend/matching/image_preprocessing.py` (`v4.9.0`, matching Phase 3's `8 MiB`, JPEG/PNG, single-frame, `<= 12M` px, `<= 6000 px`, `ImageOps.exif_transpose()`, and white `(255, 255, 255)` alpha compositing), and lazy-loaded CPU `DualEncoder` (`get_shared_encoder`, `num_threads <= 2`, SHA-256 verification of all 8 pinned files, `local_files_only=True`, `trust_remote_code=False`, projected `512`-D FP32 L2 unit vectors) in `backend/matching/encoders.py` (`v4.9.0`), paired with atomic `allow_pickle=False` `.npz` gallery generation (`experiments/generate_gallery_embeddings.py`).
- **Reason:** Guarantees bit/epsilon tensor parity (`max_abs_diff = 4.768e-07` vs `AutoProcessor`) and embedding parity (`4.508e-07` vs Phase 4.8), eliminates private EXIF/symlink/temp-file leakage, keeps Django `.venv` free of ML packages at startup, and lowers single-encoder peak RSS (`911.47 MB`) before Phase 4.10 PostgreSQL persistence.

## TD-033: PostgreSQL Embedding Storage, Immutable Recipes & Hold-Aware Purge (Phase 4.10, Owner Approved)

- **Decision:** With explicit owner approval on 2026-12-20, implement `EmbeddingModelVersion` and `ItemEmbedding` in `backend/matching/models.py` (`matching/0001`–`0003`) using PostgreSQL `ArrayField(FloatField)` for 512-D normalized vectors (`float32` on read via `vectors_as_float32()`), ORM + PL/pgSQL immutability (`42501`), non-zero finite dimension-checked vector constraints/triggers (`IS NOT DISTINCT FROM 1`, `array_length(vector, 1) IS NOT NULL`), `on_delete=PROTECT` foreign keys, lock-free two-phase persistence (`prepare_pending_embedding` -> inference -> `commit_ready_embedding`/`record_embedding_failure`), `DisputeHold` `BEFORE DELETE` trigger parity with `operations_lock_item_reports()`, and coordinated embedding deletion inside `inventory.image_services.purge_requested_image()`. Pin matching Django/DRF/`psycopg` versions into `.venv-ai` (`requirements-ai.in`/`.lock`) for direct `manage.py refresh_embeddings` CLI runs without adding ML dependencies to `.venv`.
- **Reason:** Matches the approved `21`-model V1 database plan (`ArrayField` uses `4,116 B` mean dense column storage and reads `300` rows in `115.65 ms`, avoiding premature `pgvector` complexity at pilot scale), prevents stale/unnormalized/zero vectors or concurrent race corruption, preserves audit/retention safety under active dispute holds, and keeps core Django `.venv` lightweight (`105M`).

## TD-034: Phase 4.10 Freshness/Retry Fixes & Cosine Text-to-Image Retrieval (Phase 4.11)

- **Decision:** Enforce bounded live `public_derivative` SHA-256 verification (`get_fresh_ready_embeddings()`), enforce inflight/backoff/`MAX_RETRY_ATTEMPTS=5` limits on missing-file failures (`MISSING_INPUT_DIGEST` distinct from real source replacement), and reject mixed `EmbeddingModelVersion` rows via `validate_embeddings_compatible()`. Implement lazy-NumPy `similarity.py` (`v4.11.0`, `float64` dot-product accumulation, `assert_recipes_compatible()`, negative preservation, no softmax/min-max scaling) and `text_image.py` (`v4.11.0`, `select_candidates()` -> Phase 4.5 `<= 3` variants -> PG16 checksum-fresh `ItemEmbedding` -> variant max-pool -> item `max` aggregation -> `revalidate_candidates()` + winning-source SHA-256 recheck -> deterministic `(-score, item_uuid, img_uuid)` tie-breaking).
- **Reason:** Prevents silent file tampering or runaway missing-file attempt counts, eliminates cross-recipe vector comparisons at equal dimensionality (`512`), guarantees revoked/unpublished items are dropped after inference, improves multilingual retrieval on PG16 (`25/28` Top-1, `27/28` Top-3, `0.9286` MRR@3), and preserves zero ML dependency overhead in core `.venv` (`105M`).

## TD-035: Secure Ephemeral Image-to-Image Retrieval & Duplicate-Source Guard (Phase 4.12)

- **Decision:** Implement `backend/matching/image_image.py` (`v4.12.0`) accepting only bounded `bytes | bytearray | BinaryIO` uploads (never file paths), enforcing mandatory `verify_checksums=True` in `get_fresh_ready_embeddings()` and per-contributing-photo SHA-256 revalidation (`recomputing` item aggregate over surviving valid photos), isolating `temp_root=None` inside `0o700`/`0o600` directories removed in `try/finally`, keying `_SHARED_ENCODERS` by resolved `artifact_dir`, and separating independent-capture evaluation checks (`check_evaluation_pair_independence()` blocking identical IDs/hashes/captures/derived transforms without arbitrary pHash rejections) from internal `exact_copy_detected` diagnostics.
- **Reason:** Blocks arbitrary file reads, stale/tampered gallery embeddings, temp-file leaks on errors, and cache aliasing while keeping multi-photo items searchable if 1 photo is revoked and preventing duplicate-image leakage from inflating image-to-image benchmarks (`0.7404` same-category hard-negative overlap vs `0.6740` synthetic minimum confirms visual similarity != ownership).

## TD-036: Hybrid Multimodal Fusion, Score Normalization & Phase 4.12 Hardening (Phase 4.13)

- **Decision:** Implement `backend/matching/hybrid.py` (`HYBRID_VERSION = "4.13.0"`, `NORMALIZATION_VERSION = "4.13.0"`) combining TF-IDF (`keywords.py`), CLIP text-to-image (`similarity.py` / `DualEncoder`), and CLIP image-to-image (`ephemeral_query_image_file`) inside a single bounded `select_candidates()` -> PG16 `get_fresh_ready_embeddings(verify_checksums=True)` -> `revalidate_candidates()` pass (`12` DB queries/search). Normalize incompatible modality scales via pre-registered `calibrated_piecewise` bounds (`tfidf: [0.00, 0.70]`, `clip_text_image: [0.15, 0.40]`, `clip_image_image: [0.35, 0.90]`), prevent unfair partial-candidate boosting with `missing_signal_policy="fixed_mode_denominator"`, keep `rrf` (`k=60`) as the provisional Mode A text rank-fusion leader (`27/28` Top-1, `0.9821` MRR@3) and `weighted` (`0.25/0.30/0.45`, `max` photo aggregation) for Mode C combined (`requires_staff_verification=True`, `threshold_calibrated=False`). Complete Phase 4.12 security/audit fixes (`validate_temp_root`, per-query `0700`/`0600` dirs, `reconcile_stale_query_temp_dirs`, strengthened `check_evaluation_pair_independence`, `audit_personal_dataset_permissions`, and `experiments/db_safety.py`).
- **Reason:** Resolves raw cosine scale disparity without unstable per-query min-max stretching, keeps photo-exception candidates searchable without inflating weak evidence, achieves stronger multilingual consensus under RRF (`27/28` Top-1 vs `25/28` CLIP TI / `26/28` TF-IDF), and prevents orphaned/symlinked temp dirs, weak provenance, permissive count subtraction, or accidental non-disposable DB writes while keeping all `24` personal photos `pending`.

## TD-037: Per-Mode Ranking Thresholds, Continuous Text Rejection & RRF Relevance Gate (Phase 4.14)

- **Decision:** Implement [backend/matching/ranking.py](../backend/matching/ranking.py) (`RANKING_VERSION = "4.14.0"`) backed by versioned provisional artifact [thresholds_v4_14.json](../backend/matching/config/thresholds_v4_14.json) (`schema_version = "4.14.0"`, `is_provisional = true`, `NO_CLOSE_MATCH_MESSAGE = "No close match."`, `max_results = 3`, `threshold_comparison = "gte"`, `allow_degraded_acceptance = false`). Replace Mode A pure `rrf_k=60` with calibrated `weighted` (`0.50 TF-IDF / 0.50 CLIP TI`) at `acceptance_threshold = 0.20`, enforce an independent `RelevanceGatePolicy` (`min_underlying_weighted_score`, `min_raw_scores`, `require_any_nonzero_evidence=True`) whenever RRF is active, set synthetic-backed Mode B (`clip_image_image = 1.00`) to `0.55` (`min_raw = 0.6525`) and Mode C (`0.25/0.30/0.45`) to `0.30`, fix `hybrid.py` `compute_weighted_fusion()` / `search_hybrid()` subset-weight denominators under `fixed_mode_denominator` / `require_all_active`, keep `requires_staff_verification = True` / `threshold_calibrated = False`, and reject `require_final_frozen=True` while `24` personal photos remain `pending`.
- **Reason:** Pure `rrf_k=60` compresses positives (`[0.03252, 0.03279]`) and negatives (`[0.01639, 0.03279]`) together (`19/20 = 95%` FPR at `t=0.030` vs `0/28` recall at `t=0.0328`), whereas Mode A weighted `50/50` at `t=0.20` recovers **`26/28` (`92.86%`) Top-1, `28/28` (`100%`) Top-3, `0.9643` MRR@3, `0.9825` F1, `0/4` (`0%`) orig FPR, and `1/20` (`5%`) expanded FPR**. Separating the JSON policy artifact avoids unnecessary Django DB migrations ahead of Phase 4.15 while preventing corrupt/stale thresholds or degraded lexical fallbacks from returning false matches.


## TD-038: Phase 4.15 Authenticated Matching Search API & Fail-Closed Admission Controls

- **Context:** Phase 4.15 exposes the multimodal matching engine at `POST /api/v1/matching/search/` while preserving Phase 3 session/CSRF authentication, `.venv` ML-free Django startup, zero query persistence, strict output allowlisting, and fail-closed production safety while Phase 4.14 thresholds remain provisional (`thresholds_v4_14.json`, `is_provisional=true`) and personal photo permissions remain `pending`.
- **Decisions:**
  1. **Session + CSRF + Fail-Closed Middleware Spooling:** Reuse existing DRF `SessionAuthentication` + `IsAuthenticated` + active-user check on `POST /api/v1/matching/search/` (requiring `GET /api/v1/csrf/` + `X-CSRFToken`; anonymous search prohibited). Insert `matching.upload_security.MatchingUploadSecurityMiddleware` immediately before `django.middleware.csrf.CsrfViewMiddleware` so multipart query uploads stream solely into `0o700` per-request directories / `0o600` files under `MATCHING_QUERY_TEMP_ROOT` (`backend/private/matching-tmp/`) with `try/finally` deletion instead of leaking into `/tmp` during CSRF form inspection.
  2. **Source Disjointness & Strict Allowlists:** Enforce explicit `mode` (`text`, `image`, `combined`) and reject client-supplied thresholds, weights, model IDs, unexpected fields, or mixing ad hoc `query_text`/`query_image` with `lost_report_id` (`400`). Project matched candidates (`<= 3` items) strictly through live `inv_scope.public_found_items()` + `inv_scope.public_images()` to return only `public_item_data`-aligned fields (`item_id`, `description_en`, `description_ml`, `category`, `location.label`, `previews`), `effective_filters`, `notices`, `requires_staff_verification: true`, `threshold_calibrated: false`, `policy_version`, or `"No close match."` (`200`). Never expose internal scores, `preview_token`s, raw storage paths, or `AuditLog` entries for search queries.
  3. **Owner-Approved Local MVP & Pilot Operational Limits + Fail-Closed Production Guards:** Implement configurable dev/pilot operational settings (`MATCHING_MAX_QUERY_TEXT_CHARS=512`, `MATCHING_MAX_UPLOAD_BYTES=8 MiB`, `MATCHING_MAX_MULTIPART_BYTES=8.25 MiB`, `MATCHING_RATE_LIMIT_PER_ACCOUNT=5/60s`, `MATCHING_RATE_LIMIT_PER_IP=20/60s` on `REMOTE_ADDR` with `MATCHING_TRUSTED_PROXY_COUNT=0`, `MATCHING_MAX_CONCURRENT_INFERENCE=1` with `0.0s` immediate `429` overflow rejection, `MATCHING_REQUEST_DEADLINE_SECONDS=30.0s`, `MATCHING_TEMP_TTL_SECONDS=1800s`) paired with `cleanup_matching_temp_files`. Both `MATCHING_ALLOW_PROVISIONAL_POLICY` and `MATCHING_ALLOW_SINGLE_PROCESS_LIMITS` default to `True` only when `DEBUG=True` and remain fail-closed (`503 matching_unavailable`) when `DEBUG=False`, requiring explicit multi-worker shared rate-limit/concurrency stores and Phase 4.16 owner-confirmed frozen thresholds before production deployment.
- **Status:** Operational policy settings **approved (`2026-12-21`)** by project owner for local MVP and controlled pilot testing; `DEBUG=0` production fail-closed guards and Phase 4.16 final frozen thresholds remain enforced.


## TD-039: Owner Approval of Local Evaluation Use for 24 Personal Photograph Derivatives

- **Context:** The project owner confirmed rights and authorized local evaluation use of privacy-safe sanitized derivatives from all 6 personally photographed item groups (`24` photos total) in `dataset/v01/`:
  - Calibration (`15` photos): Water bottle (`itm-0007`, `4`), Wallet (`itm-0015`, `3`), OnePlus earbuds (`itm-0018`, `4`), Sandals (`pilot-sandals-0001`, `4`).
  - Held-out (`9` photos): Umbrella (`itm-0011`, `5`), Wristwatch (`itm-0024`, `4`).
- **Decision:**
  - Updated `dataset/v01/manifests/owner_review_checklist.csv` and `dataset/v01/manifests/images.csv` (`rights_status=approved`, `privacy_reviewed=yes`, `ownership_confirmed=yes`, `no_pii_or_banking_confirmed=yes`, `independent_capture_confirmed=yes` for `independent_query`).
  - Preserved strict `calibration` vs `heldout` partition isolation (`heldout` items `itm-0011` and `itm-0024` remain strictly isolated from calibration).
  - Kept all `7` quarantined external images (`ext-0003`, `ext-0004`, `ext-0005`, `ext-0006`, `ext-0015`, `ext-0018`, `ext-0022`) excluded (`quarantined`, `rejected`, `no`).
  - Personal photographs and `dataset/` remain strictly gitignored (`0` personal images committed or uploaded).
- **Status:** Approved (`2026-12-21`) for local evaluation only; `ready_for_final_evaluation` remains `false` until the primary staged item target (`>= 30`) is met or revised.


## TD-040: Phase 4.16 Pilot-Frozen Evaluation Policy (`thresholds_v4_16.json`) & Harness Integrity

- **Context:** Following owner approval of all `24` personal photographs (`TD-039`), independent calibration was executed on the `4` personal calibration objects (`8` independent query photos, `15` authored calibration queries) plus `10` external distractors (`28` bilingual text queries, `20` absent/lookalike negatives) and `8` absent synthetic images, without inspecting held-out partitions.
- **Decisions:**
  1. **Calibrated Image Mode Operating Point (`0.50` norm / `0.6250` raw):** Real multi-view personal calibration (`8` photos across bottle/wallet/earbuds/sandals) showed `0.55` (`min_raw=0.6525` from Phase 4.14 synthetic transforms) rejected a genuine earbuds viewpoint (`6/8` Top-3), whereas `0.50` (`min_raw=0.6250`) achieved `7/8` (`87.5%`) Top-3, `0.8125` MRR@3, and `0/8` (`0%`) absent FPR. Mode A (`weighted 0.50/0.50 @ 0.20`) and Mode C (`weighted 0.25/0.30/0.45 @ 0.30`) were retained, and degraded lexical acceptance stayed `False`.
  2. **Pilot Freeze Artifact (`thresholds_v4_16.json`, `schema_version="4.16.0"`):** Preserved [thresholds_v4_14.json](../backend/matching/config/thresholds_v4_14.json) unchanged as historical Phase 4.14 baseline and created [thresholds_v4_16.json](../backend/matching/config/thresholds_v4_16.json) with `calibration_readiness_status = "pilot_frozen_evaluation"`, `is_provisional = true`, and `freeze_status = "frozen_for_limited_pilot_evaluation"`. Kept `require_final_frozen=True` and `DEBUG=0` production guards strictly fail-closed; added optional `MATCHING_THRESHOLD_CONFIG_PATH` support in `settings.py` / `search_service.py` and allowed `"4.16.0"` schema validation in `ranking.py`.
  3. **Held-Out Harness Incident Recorded Honestly:** The initial held-out run (`task-2676`) reported `3/4` (`75%`) FPR because `evaluate_matching.py` omitted `selected_date_from`/`selected_date_until` on held-out queries (`q-0026` `incorrect_date`). Preserved both initial (`3/4`) and harness-corrected diagnostic (`2/4`) outcomes without ever modifying frozen `thresholds_v4_16.json`.
- **Status:** Frozen strictly for limited pilot evaluation (`ready_for_final_evaluation = false`); not cleared for production deployment.


## TD-041: Phase 4.17 CPU Optimization Strategy, Bounded Caches & FP32 Retention

- **Context:** Phase 4.16 established warm API p95 latencies (`<= 521.71 ms` on 23 pilot items) and cold startup (`~7.13 s`, `1,036.88 MiB` RSS). Before introducing heavyweight infrastructure (`pgvector`, Redis, GPU, quantized models), Phase 4.17 profiled end-to-end PostgreSQL 16 + CPU bottlenecks on `Intel Core i5-7200U` (2 physical cores / 4 logical threads, 8 GB RAM) and measured before-and-after impact under identical `thresholds_v4_16.json` (`v4.16.0`) and live authorization boundaries.
- **Decisions:**
  1. **Retain `DEFAULT_MAX_THREADS = 2` (Physical Core Match):** Subprocess thread benchmarking confirmed `2` threads (`89.41 ms` text p50, `155.04 ms` image p50 / `182.10 ms` p95) outperformed both `1` thread (`144.53 ms` / `238.60 ms`) and `4` hyper-threaded workers (`114.46 ms` / `229.97 ms`, p95 `264.67 ms` under cache contention).
  2. **Implement Five Quality-Identical Request Optimizations:**
     - Bounded thread-safe `KeywordIndex` LRU (`MAX_KEYWORD_INDEX_CACHE = 8`, keyed by live `corpus_fingerprint(snapshot)`) in [keywords.py](../backend/matching/keywords.py) + `hybrid.py`.
     - Lightweight `values_list` SQL projections in [candidates.py](../backend/matching/candidates.py) and `ReadyEmbeddingRecord` (`slots=True`) projections + consolidated `ItemEmbedding` lookups in [embeddings.py](../backend/matching/embeddings.py) & [hybrid.py](../backend/matching/hybrid.py).
     - Vectorized `(N, 512)` FP32 unit-norm validation (`_validate_vectors_numpy_batch` + `already_validated=True`) and zero-copy C-level live derivative `hashlib.file_digest` verification (retaining mandatory live SHA-256 verification at both Step 6 and Step 8).
     - Single-pass query image decode passing the EXIF-stripped RGB `Image` from [search_service.py](../backend/matching/search_service.py) through [ranking.py](../backend/matching/ranking.py) to [hybrid.py](../backend/matching/hybrid.py) without weakening pre-admission checks or `0o700`/`0o600` spool lifecycle.
     - Thread-safe SHA-256-keyed metadata caches (`MAX_POLICY_CACHE = 8`, `MAX_RECIPE_CACHE = 8`) plus opt-in `prewarm_shared_encoder_if_enabled()` (`MATCHING_PREWARM_ON_STARTUP=0` default, preserving ML-free `.venv` Django startup).
  3. **Retain Pinned FP32 Over Dynamic INT8 Quantization & Defer Infrastructure:** Benchmarking `torch.ao.quantization.quantize_dynamic` showed cosine similarity drift (`0.8503` min text / `0.8340` min image agreement against pinned `FP32` gallery vectors) and surged peak RSS from `929.14 MiB` to `1,671.49 MiB` (`+80%`). Retaining FP32 preserved **`0.000000`** max score delta across all parity probes, reduced 23-item pilot API p50 by **`28.7%–40.0%`** (p95 by **`23.3%–50.4%`**), reduced 300-image combined API p50 by **`30.79%`** (`1,812.40 ms -> 1,254.32 ms`, `p95 = 1,502.32 ms` well under `3,000 ms`), and kept peak RSS at `1,002.72 MiB`.
- **Status:** Accepted (`2026-12-21`); `pgvector`, Redis, and model re-export remain unnecessary at pilot scale (`<= 300` gallery items).

## TD-042: Phase 4 final review, frozen pilot and local operational safeguards

- Preserve TD-038/039 approved local pilot limits and personal-photo permissions. Final evaluation is false: 5/30 primary physical objects and 2/4 authored diagnostic no-match false positives. Neither threshold policy is final frozen. The runtime default remains v4.14, with v4.16 explicitly selected for frozen pilot measurement. Model, threshold, split and historical evaluation artifacts remain unchanged.
- Local private multipart and inference directories acquire process-safe POSIX leases. Cleanup skips active directories even after age expiry. Late inference results are discarded after the cooperative deadline; native computation is allowed to finish while occupying its inference slot. The local launcher refuses DEBUG=0.
- Adopt separate implementation and controlled local API MVP verdicts READY WITH LIMITATIONS; full independent evaluation and production BLOCKED. The frontend remains a connection-check scaffold. See [final review](ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md). Develop integration, next frontend work, full dataset changes, model/threshold selection and deployment require their respective owner approval.

## TD-043: Phase 4 Branch Integration into `develop` & Phase 5 Frontend Handoff

- **Decision:** Integrate `feature/ai-matching-engine` into `develop` via normal merge commit PR (preserving all 21+ individual Phase 4 milestone commits without squash, rebase, history rewrite, `feature/ai-matching-engine` deletion, or merge into `main`), preserve historical `thresholds_v4_14.json` and frozen `thresholds_v4_16.json` (`is_provisional=true`, `ready_for_final_evaluation=false`) along with documented data/FPR/licensing blockers, and stage [Phase 5 frontend handoff](frontend/PHASE_5_HANDOFF.md) targeting future branch `feature/frontend-development`.
- **Status:** Authorized by project owner (`2026-12-21`) conditional on pre-merge and post-merge regression verification; full evaluation and production deployment remain explicitly **BLOCKED**.

## TD-044: Phase 5.1 Stitch identity and frontend architecture

- Integrated Phase 4 develop baseline b08997d; frontend implementation proceeds on feature/frontend-development. Preserve existing React/TypeScript/Vite and npm lock, no new packages in 5.1.
- Adopt owner-approved matchmaker. Rediscover × The Archive design from local Stitch export. Forest Ink #1D4035, Warm Canvas #F5F2E9, Burnt Terracotta #BA6747; Fraunces, Manrope, IBM Plex Mono, Noto Sans Malayalam. 40 paired workflows/states consolidate into 22 responsive route templates, explicit org context and feature modules, shared UI and typed actual API contracts. Use contrast-tested semantic variants while preserving brand.
- Secure reference directory and original ZIP ignored; no executable export code reused, no raw assets committed. Later individually review asset rights and add dependencies only when needed. Route guards usability only; Django authorization, session/CSRF and private media boundaries authoritative. Never persist temporary AI query data or expose similarity as ownership probability.
- Phase 5 roadmap is 5.1–5.15 with dependency and verification gates. Account/role and other missing API contracts tracked separately by later authorized phase. Local AI thresholds and model unchanged; final evaluation/production remain blocked. See [frontend architecture](frontend/FRONTEND_ARCHITECTURE.md), [audit](frontend/STITCH_DESIGN_AUDIT.md) and [implementation plan](frontend/FRONTEND_IMPLEMENTATION_PLAN.md).

## TD-045: Phase 5.2 CSS Modules, Self-Hosted OFL Fonts, Inline Icons & Dev Gallery Gating

- **Context:** Implement Phase 5.2 design tokens, typography (including Malayalam), and reusable UI primitives while keeping strict WCAG 2.2 AA contrast, zero external font/CDN dependencies, minimal disk footprint (`~5.1 GiB` free), Node `v20.20.2` compatibility, and clean production build separation.
- **Decisions:**
  1. **CSS Custom Properties + CSS Modules Over Utility/Component Frameworks:** Implemented centralized CSS variables (`frontend/src/styles/tokens.css`, `typography.css`, `base.css`) paired with native HTML controls and CSS Modules instead of installing Tailwind CSS, shadcn/ui, or a third-party icon font/37 MB icon library (`lucide-react`). Custom inline 1.8px stroke SVGs (`Icon.tsx`) and `BrandMark.tsx` keep bundle footprint small and ensure crisp icon/wordmark alignment without network calls.
  2. **Self-Hosted SIL OFL 1.1 `@fontsource/*` Subsets:** Added `@fontsource/fraunces@5.3.2`, `@fontsource/manrope@5.3.2`, `@fontsource/ibm-plex-mono@5.3.2`, and `@fontsource/noto-sans-malayalam@5.3.1` (`SIL OFL 1.1`), importing only required Latin, Latin-Ext, and Malayalam weight subsets with tall `[lang="ml"]` line-heights (`1.65` reading, `1.35` headings).
  3. **Contrast-Safe Token Separation & Node 20 Testing Stack:** Preserved `#BA6747` Burnt Terracotta strictly for display marks/diamonds while routing small text labels to `#94492C` (`--color-tertiary`, `5.77:1` on canvas), form/control borders to `#737873` (`--color-outline`, `>= 4.02:1`), and placeholders to `#666B66` (`>= 4.5:1`). Pinned Node 20-compatible test/a11y devDependencies (`vitest@4.1.12`, `jsdom@27.4.0`, `@testing-library/react@16.3.3`, `@testing-library/user-event@14.6.15`, `@testing-library/jest-dom@6.9.1`, `axe-core@4.14.1`).
  4. **Isolated Dev-Only Gallery & Setup Style Containment:** Gated `DesignSystemGallery` dynamically behind `import.meta.env.DEV && window.location.search.includes("gallery=1")` in `main.tsx` (excluded from production `dist/`) and deferred `style.css` import cleanly inside `Setup` so legacy rules cannot bleed into the design system.
- **Status:** Accepted (`2026-12-21`); `vitest` (`22/22`), `axe-core` (`0` violations), responsive browser checks (`320`–`1600px`), and Vite production build exclusion verified.

## TD-046: Phase 5.3 React Router v7, Fail-Closed Shell Guards, Vite Media Proxy & Landing Asset Provenance

- **Context:** Implement responsive navigation shells (`PublicShell`, `OwnerShell`, `StaffShell`), all `22` canonical route templates, the complete public landing page, Vite `/item-images` proxy, and strict auth/asset safeguards without implementing Phase 5.4 authentication ahead of schedule.
- **Decisions:**
  1. **React Router (`react-router-dom@7.18.8`) Unified SPA Tree:** Selected MIT-licensed `react-router-dom@7.18.8` (`engines.node >= 20.0.0`) with nested layout `<Outlet />` routes and a single route table shared across desktop and mobile (`320px–1600px+`), keeping dev tools (`__dev/diagnostics`, `__dev/preview/owner`, `__dev/preview/staff`, `?gallery=1`) gated behind `import.meta.env.DEV` ternaries so production `vite build` excludes them completely. Removed legacy `frontend/src/style.css`.
  2. **Fail-Closed Auth & Capability Contract (`sessionContract.ts`):** Protected `/owner/*`, `/search/*`, `/account`, and `/staff/:orgId/*` routes fail closed (`403` / sign-in gate) whenever capabilities are unresolved (`/api/health/` `signed_in: true` alone proves DB/cookie presence, never role or organization assignment) or `:orgId` fails canonical UUID / membership checks.
  3. **Vite `/item-images` Same-Origin Proxy & Landing Hero Vector Visual:** Added `"/item-images": djangoOrigin` alongside `/api`, `/admin`, `/static` in `vite.config.ts` and verified cookie forwarding, private denial (`404`), and revocation (`404`) live against Django. Because the Stitch still-life stock image (`public_landing_desktop/images/image_1.png`, SHA-256 `c1332973b5ca`) lacks license/attribution metadata and carries visible `"KEEGO"` third-party branding, it was not copied into Git; `PublicLandingPage` uses an original bespoke archival vector still life (`ArchiveStillLifeFigure.tsx`) preserving the composition cleanly until owner rights review.
- **Status:** Accepted (`2026-12-21`); `30/30` frontend tests (`0` `axe-core` violations), `320–1600px` zero-overflow checks, live `/item-images` proxy verification, and `374/374` backend/dataset/AI checks passed.

## TD-047: Phase 5.4 local session and account policy

Owner-approved: use existing Django User, session authentication and Django password/token validators. Public self-registration grants active ordinary owner access only, returns to sign-in and does not verify email. Staff and org_admin are provisioned through existing authorized management; operational access requires current location assignment. Case-insensitive username-or-email resolution fails closed for ambiguous cross-column matches; registration serializes its check and insert, without altering legacy users or schema. Profile edits names only until verified email change exists. All unsafe auth calls require guest/session CSRF; Django rotates session and CSRF on login. React validates server capability payloads and keeps session information in memory. Password recovery is local-only with a one-hour Django token and trusted localhost fragment link. Bounded network/identity rate limits are local process controls. Real delivery, verified account activation, shared throttling and production transport remain deployment gates. [Auth architecture](frontend/AUTHENTICATION_ARCHITECTURE.md) is authoritative for limits, setup and security.

## TD-048: Phase 5.5 Owner Reporting Fidelity, Draft Recovery & Ordered Location Sync

- **Context:** Implement `/owner`, `/owner/reports/new`, `/owner/reports`, and `/owner/reports/:reportId` against the actual Django inventory and claims APIs while preserving the approved *Rediscover × The Archive* Stitch aesthetic.
- **Decisions:**
  1. **Strict Backend Contract Alignment Over Mock Placeholders:** Omitted Stitch mock fields not backed by `LostReport` (separate report `title` and `private verification note` on lost reports) and avoided fabricating dashboard counts or sample claims; surfaced `/owner/claims/` and `/owner/pickups/` data strictly when returned by authorized server endpoints, otherwise rendering honest empty states.
  2. **Duplicate-Safe Multi-Step Creation & Ordered Location Sync:** `saveOrSubmitLostReport` persists the draft once (`POST /api/v1/owner/lost-reports/`), retains the server UUID in memory on any subsequent failure so retries run `PUT` / remaining uploads without duplicate creation, and orders location updates (`PUT` new/modified locations before `DELETE` removed locations) so `open` reports never drop below one active location mid-sync.
  3. **In-Memory Privacy & Authenticated Media Proxy:** Reference photographs and report drafts are never stored in `localStorage`/`sessionStorage`; previews use `URL.createObjectURL` with automatic revocation and authenticated `/item-images/lost/<uuid>/original/` endpoints; `OwnerShell` keys its tree by verified username so identity or session changes drop mounted private state cleanly.
- **Status:** Accepted (`2026-12-22`); verified via `49/49` Vitest + `axe-core` tests, `393/393` Django/dataset/AI checks, and live Chromium E2E across `320`–`1920px`.

## TD-049: Phase 5.6 AI Multimodal Search Workspace & Idempotent Demo Catalog Seeding

- **Context:** Implement authenticated `/search` (`text`, `image`, `combined`, and saved open `LostReport` anchor flows) against `POST /api/v1/matching/search/` and resolve empty local catalog categories/locations/items safely without reusing personal evaluation photos or modifying Phase 4 models/thresholds.
- **Decisions:**
  1. **Idempotent Local Demo Seeding Command (`seed_local_demo_data`):** Added an explicit `DEBUG=1` + `--confirm-local-demo` CLI command seeding 8 active EN/ML categories, fictional `"Demo Campus Archive"` (`slug="demo-campus-archive"`), 3 active locations, non-password-usable staff/admin/operator accounts, 6 synthetic Pillow-drawn PNG catalog items published via separation-of-duty (`publication.request_publication` + `publication.publish`), and real OpenCLIP embeddings (`register_model_version` + `refresh_embeddings_for_model`). Does not run against persistent port `55432` automatically and excludes all personal/evaluation dataset photographs.
  2. **Strict Same-Origin API Contract & Non-Mixed Saved-Report Mode ([matchingApi.ts](../frontend/src/api/matchingApi.ts), [SearchWorkspacePage.tsx](../frontend/src/pages/SearchWorkspacePage.tsx)):** Sends allowlisted JSON (`text` and `lost_report_id` modes) or `FormData` (`image` and `combined` modes) with fresh CSRF tokens, `same-origin`, and `no-store`. Never mixes `lost_report_id` with ad hoc query text/images, restricts selectable saved-report options to `status === "open"` while showing explicit warnings on direct non-open report links, validates strict max-3 public projections and `/item-images/public/` previews at runtime, preserves explicit `"No close match."` and `400/403/404/413/415/429/503` guidance, cancels/ignores stale in-flight fetches via `AbortController` + generation counters, and avoids Web Storage or URL query persistence.
  3. **Shared `ImageUpload` Accessibility & Narrow-Container Reflow ([ImageUpload.tsx](../frontend/src/components/images/ImageUpload.tsx), [Images.module.css](../frontend/src/components/images/Images.module.css)):** Replaced clickable `<span role="button">` around the visually hidden `<input type="file">` with semantic `<label htmlFor={inputId}>` (eliminating `axe-core` interactive-control nesting warnings) and added flex wrapping + bounded sizing on `.previewCard` so `"Replace photo"` remains cleanly contained in narrower Combined-mode panels (`1015px`).
- **Status:** Accepted (`2026-12-22`); verified via Vitest + `axe-core` (`53/53`), live Chromium OpenCLIP E2E across all search modes/filters/errors, and disposable PG16 full backend/AI verification.

## TD-050: Phase 5.7 Live Catalog Revalidation, Session Memory & Item Comparison

- **Context:** Implement `/search/match/:itemId`, enhanced ranked results, multi-photo gallery, and query/candidate comparison while ensuring catalog changes (`404`/revoked previews) are never masked by search snapshots and search inputs never leak to Web Storage or URLs.
- **Decisions:**
  1. **Live Catalog Authority & Shared Preview Validation ([catalogApi.ts](../frontend/src/api/catalogApi.ts), [MatchDetailPage.tsx](../frontend/src/pages/MatchDetailPage.tsx)):** Every `/search/match/:itemId` mount validates UUID format first, fetches `GET /api/v1/catalog/{item}/` (`cache: "no-store"`, `same-origin`, `AbortController` + generation guard), rejects non-`/item-images/public/<uuid>/<uuid>/` URLs, updates live overrides cleanly on `200`, and on `404` purges cached preview/text, disables claim CTAs, and renders neutral `"This item is no longer available in the public archive."` while marking the candidate unavailable in session memory.
  2. **Username-Keyed In-Memory Session Across `AuthContext` Transitions ([SearchSessionContext.tsx](../frontend/src/features/search/SearchSessionContext.tsx), [AppRoutes.tsx](../frontend/src/routing/AppRoutes.tsx)):** Lifted `SearchSessionProvider` above `<Routes>` keyed by verified username (preserving identity across transient `"unknown"` route re-checks in `AuthContext` while resetting immediately to `"__guest__"` on `"guest"`, `"expired"`, `"unavailable"`, `"authenticated_unresolved"`, or user switch). Preserves ranked results across `/search` <-> `/search/match/:itemId` back navigation without re-submitting `POST /api/v1/matching/search/`, while hard reloads/direct links drop memory and render honest `"Comparison context unavailable"`.
  3. **Accessible Multi-Photo Gallery, Comparison Bounds & Explicit Claim Routing ([PublicImageGallery.tsx](../frontend/src/features/search/PublicImageGallery.tsx), [CandidateComparisonPanel.tsx](../frontend/src/features/search/CandidateComparisonPanel.tsx), and former `WorkspacePlaceholderPage.tsx`):** Provides keyboard-accessible (`ArrowLeft`/`ArrowRight`/`Home`/`End`) thumbnails, `onError` revocation clearing, and modal `Dialog` zoom; restricts comparison strictly to factual attributes across up to `3` backend-ranked candidates without client-side scores; and routes `"Start ownership claim"` cleanly to `/owner/claims/new?item=<uuid>` (updated to Phase `5.9` placeholder) with zero automatic claim mutations.
- **Status:** Accepted (`2026-12-22`); verified via Vitest + `axe-core` (`56/56`), `395/395` backend/dataset/AI checks on disposable PG16, and full OpenCLIP Chromium E2E (`320`–`1920px`, `0px` overflow).

## TD-051: Phase 5.8 assigned inventory reads, receipt recovery and publication review

The owner explicitly approved a read-only single-item staff GET using the full existing list row projection and current assigned custody queryset, plus a minimal submitted found-report queue within the staff dashboard. No generic receipt edit, custody history, permissions or schema expansion. Receipt, private details and individual photo uploads are distinct transactions; uncertain creation requires checking inventory rather than replaying POST. Staff pages remount on account or organization change and use bounded queries, lazy gallery images, exact preview tokens and revision-bound publication commands. Independent administrator decisions remain server-enforced. Use the existing explicit CPU refresh_embeddings command; publication alone does not certify embedding readiness. Persistent demo credentials and memberships must remain untouched unless owner separately authorizes preparation. [Phase 5.8 report](frontend/PHASE_5_8_STAFF_DASHBOARD_AND_INVENTORY_REPORT.md).

## TD-052: Phase 5.9 Claims, Ownership Verification, and Protected Evidence Architecture

- **Context:** Implement `/owner/claims/new`, `/owner/claims`, `/owner/claims/:claimId`, `/staff/:orgId/claims`, and `/staff/:orgId/claims/:claimId` cleanly against existing `backend/claims/` APIs without introducing backend permission changes, claimant identity exposure, or Phase 5.10 handover UI.
- **Decisions:**
  1. **Magic-Byte `octet-stream` Attachment Decoding ([claimsApi.ts](../frontend/src/api/claimsApi.ts), [EvidenceAttachmentViewer.tsx](../frontend/src/features/claims/EvidenceAttachmentViewer.tsx)):** Because `owner_attachment` and `staff_attachment` serve `application/octet-stream` with `X-Content-Type-Options: nosniff`, React never binds attachment URLs directly to `<img src>`. It fetches bytes with `same-origin` and `no-store`, checks JPEG (`FF D8 FF`) or PNG (`89 50 4E 47`) magic bytes, constructs bounded `Blob` object URLs for inline/enlarged preview and optional download copy, and revokes object URLs on unmount or context change.
  2. **Two-Step Duplicate-Safe Claim Creation ([OwnerClaimNewPage.tsx](../frontend/src/pages/OwnerClaimNewPage.tsx)):** Preserves `createdClaim` after `POST /api/v1/owner/claims/` succeeds and reconciles active claims on network-uncertain responses so initial evidence upload retries submit only `POST .../evidence/` without triggering duplicate active claim creation.
  3. **Privacy-Preserving Verification & Authority Mapping ([StaffClaimsPage.tsx](../frontend/src/features/staff/StaffClaimsPage.tsx), [StaffClaimDetailPage.tsx](../frontend/src/features/staff/StaffClaimDetailPage.tsx)):** Computes competing-claim indicators across loaded `found_item` references and links sibling claims without fabricating claimant identities, report IDs, or primary-reviewer state (`FE-G06`); flags potentially stale independent proofs whenever `evidence_requested` or new claimant evidence occurs after the latest `independent_verified` log entry; and translates server `403` denials clearly for primary-reviewer vs distinct-reviewer constraints.
- **Status:** Accepted (`2026-12-23`); verified via `470 / 470` automated tests (`69` frontend, `337` Django including `test_phase59_api.py`, `15` dataset, `8` pretrained, `41` AI ML) and live Chromium E2E across `320`–`1440px`.

## TD-053: Phase 5.10 Custody Transfer, Bounded Pickup Resolution & Atomic Release Architecture

- **Context:** Implement held-item custody transfers (`StaffItemDetailPage`), staff handover scheduling & release verification (`/staff/:orgId/handovers`, `/staff/:orgId/handovers/:handoverId/release`), and owner handover details & recovery completion history (`/owner/handover/:handoverId`, `/owner/recovery`) cleanly without adding unapproved backend endpoints, relaxing atomic `Handover` database locks, or inventing OTPs/QR codes/courier/bin fields.
- **Decisions:**
  1. **Bounded Scoped List Resolution Without New Detail Endpoints ([pickupsApi.ts](../frontend/src/api/pickupsApi.ts)):** Resolve single `/owner/handover/:handoverId` and `/staff/:orgId/handovers/:handoverId/release` views via existing paginated `GET /api/v1/owner/pickups/` and `GET /api/v1/staff/{org}/pickups/` endpoints (`PICKUPS_PAGE_SIZE = 100`, max `5` pages / `500` records), explicitly disclosing scope bounds rather than adding backend routes outside Phase 5.10 scope.
  2. **Two-Step Partial-Failure-Safe Rescheduling & Release Pre-Checks ([StaffHandoversPage.tsx](../frontend/src/features/staff/StaffHandoversPage.tsx), [StaffHandoverReleasePage.tsx](../frontend/src/features/staff/StaffHandoverReleasePage.tsx)):** Staff reschedule performs `cancel(clear_approval=false)` followed by `schedule-pickup/`, tracking `rescheduleCancelledOk` so a transient step-2 failure skips duplicate cancellation on retry. Release verification blocks completion client-side cleanly whenever `pickup.location !== item.custody_location` (stale location), claim/item status is no longer `approved`/`reserved`, or observed risk escalates to `elevated` without independent verification, while sending strict booleans (`recipient_confirmed`, `acknowledged`, optional `resolve_linked_report`) to the transactional atomic completion endpoint.
  3. **Honest Absence of Custody History, Bins, OTP/QR & Owner Reschedule ([StaffItemDetailPage.tsx](../frontend/src/features/staff/StaffItemDetailPage.tsx), [OwnerHandoverDetailPage.tsx](../frontend/src/pages/OwnerHandoverDetailPage.tsx), [OwnerRecoveryHistoryPage.tsx](../frontend/src/pages/OwnerRecoveryHistoryPage.tsx)):** Internal transfers restrict cleanly to `held` items across active assigned locations; per-item custody movement logs, physical bin IDs, pickup PINs/QRs, and courier workflows remain omitted with clear user notices rather than mock UI.
- **Status:** Accepted (`2026-12-23`); verified via `479 / 479` automated tests (`74` frontend with `0` `axe-core` WCAG violations, `341` Django including [test_phase510_api.py](../backend/claims/test_phase510_api.py) concurrency tests, `15` dataset, `8` pretrained, `41` AI ML) and full Chromium lifecycle E2E on disposable PG16 `55444`.

## TD-054: Phase 5.11 Administration Governance, Django Admin Retention & Route Guard Clarity

- **Context:** Review all tenant/platform administration endpoints, Django Admin classes, and remaining/unrepresented screens (`SCREEN_INVENTORY.md`, `FE-G09`) without adding an unapproved React admin portal, schema changes, or new backend contracts.
- **Decisions:**
  1. **Retain Django Admin & Existing REST Management APIs Without Unapproved UI ([PHASE_5_11_ADMINISTRATION_REPORT.md](frontend/PHASE_5_11_ADMINISTRATION_REPORT.md)):** Keep tenant configuration (`catalog/`, `locations/`, `memberships/`, `assignments/`, `audit/`, `retention/`, `dispute-holds/`, `inventory-export/`), platform operations (`platform/organizations/`, `audit/`, `lost-reports/.../dispute-holds/`), and public found-item submission (`owner_found_reports`) on existing Django Admin / REST surfaces until custom designs receive owner approval.
  2. **Capability-Aware Guard Recovery & Unassigned Admin Disclosure ([ProtectedRoute.tsx](../frontend/src/routing/ProtectedRoute.tsx), [AuthPages.tsx](../frontend/src/pages/AuthPages.tsx), [StaffShell.tsx](../frontend/src/layouts/StaffShell.tsx), [NotFoundPage.tsx](../frontend/src/pages/NotFoundPage.tsx)):** Keep fail-closed route gating (`evaluateRouteAccess`), surface verified workspace recovery links (`Open owner workspace`, `Choose archive desk`, `Account & memberships`, `Return to public home`), disclose clearly when an `org_admin` membership lacks an active location assignment, pass verified role labels into `StaffShell`, remove unused `WorkspacePlaceholderPage.tsx`, and keep `/register` and `/forgot-password` strictly aligned with `TD-047`.
  3. **Overlay & Pagination Landmark Accessibility Fixes ([Drawer.tsx](../frontend/src/components/overlays/Drawer.tsx), [Dialog.tsx](../frontend/src/components/overlays/Dialog.tsx), [Pagination.tsx](../frontend/src/components/content/Pagination.tsx), [StaffDashboardPage.tsx](../frontend/src/features/staff/StaffDashboardPage.tsx)):** Replace `<header>`/`<footer>` tags inside modal wrappers with semantic `<div>` chrome so open overlays do not emit duplicate page `banner`/`contentinfo` landmarks, and support unique per-section `Pagination` `ariaLabel` attributes.
- **Status:** Accepted (`2026-12-23`); verified via `491 / 491` automated tests (`79` frontend with `0` `axe-core` WCAG violations, `348` Django including [test_phase511_admin_api.py](../backend/organizations/test_phase511_admin_api.py), `15` dataset, `8` pretrained, `41` AI ML) and live Chromium multi-role + Django Admin verification on disposable PG16 `55444`.

## TD-055: Phase 5.12 Bilingual Localization (EN/ML) & Accessibility Architecture

- **Context:** Support full English (`en`) and Malayalam (`ml`) UI translation, locale-aware date/number formatting, Malayalam typography hygiene, `320px` responsive reflow, and WCAG 2.2 AA accessibility across all `26` routes without modifying Phase 4 matching pipelines or persisting private user content in Web Storage.
- **Decisions:**
  1. **Compile-Time Type-Safe Dictionary Architecture Without Heavy Runtime Dependencies ([frontend/src/i18n/](../frontend/src/i18n/)):** Organize `1,685` EN/ML keys across `45` namespaces in `5` feature modules (`common.ts`, `shellsAndAuth.ts`, `ownerAndSearch.ts`, `claimsAndHandovers.ts`, `staff.ts`) checked by TypeScript `LocalePair` types, automated placeholder parity tests, predictable English fallback (`missingTranslationKeys`), and explicit `ml-IN-u-nu-latn` `Intl` formatting (Malayalam words with scannable Latin digits).
  2. **Explicit Switch-Only Locale Storage & Strict Search Separation ([I18nContext.tsx](../frontend/src/i18n/I18nContext.tsx), [SearchWorkspacePage.tsx](../frontend/src/pages/SearchWorkspacePage.tsx)):** Keep `localStorage` completely untouched until the user activates [LanguageSwitcher.tsx](../frontend/src/components/actions/LanguageSwitcher.tsx) (writing only `"en"` or `"ml"` under `matchmaker.locale`), keep clean non-localized URL paths, keep `descriptionEn`/`descriptionMl` selection via `localizedBiText`, and send user query strings untouched to `/api/v1/matching/search/` regardless of active UI locale.
  3. **Focus-Clearance & Compact Narrow-Viewport Reflow ([base.css](../frontend/src/styles/base.css), [typography.css](../frontend/src/styles/typography.css), [PublicShell.module.css](../frontend/src/layouts/PublicShell.module.css), [OwnerShell.module.css](../frontend/src/layouts/OwnerShell.module.css), [StaffShell.module.css](../frontend/src/layouts/StaffShell.module.css)):** Add `84px` `scroll-padding`/`scroll-margin` around sticky navigation and `:focus-visible` targets, enforce `:lang(ml)` zero letter-spacing and non-uppercase typography, compact desktop/narrow shell bars cleanly (`<400px` and `1024px–1359px`), and render an accessible `44x44` `+` intake link (`aria-label="കണ്ടെത്തിയ വസ്തു ചേർക്കുക"`) below `400px` in `StaffShell` so all Malayalam screens hold `0px` horizontal overflow down to `320px`.
- **Status:** Accepted (`2026-12-23`); verified post-final-edit via `504 / 504` automated checks (`92` frontend with `0` `axe-core` WCAG violations, `173`-module `vite build`, `0` prod `npm audit` vulnerabilities, `348` Django, `15` dataset, `8` pretrained, `41` AI ML), computed WCAG contrast ratios, and live bilingual Chromium E2E (`320x720` & `1280x800`); manual Orca/NVDA and native Malayalam copy review recorded in [Phase 5.12 report](frontend/PHASE_5_12_LOCALIZATION_ACCESSIBILITY_REPORT.md).
