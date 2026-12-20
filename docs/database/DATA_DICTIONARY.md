# Data dictionary

The tables cover the 19 implemented models including User, plus the four planned matching and reward models. Common fields listed on a model apply as written below. Required means non-null and, where relevant, nonblank. Optional text defaults to an empty string. Optional timestamps and foreign keys use `null=True, blank=True` with an effective empty value of `None`. “None supplied” means the caller supplies a value. The FK shorthand uses `on_delete=PROTECT` unless specified. User references use `settings.AUTH_USER_MODEL`.

## Common fields

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| id | BigAutoField | Yes | Generated | PK | Unique | Internal join key. |
| public_id | UUIDField | Yes | uuid.uuid4 callable | Alternate key | Unique, immutable | External identifier on client-addressed records. |
| created_at | DateTimeField | Yes | auto_now_add | — | Timezone-aware | First persistence time. |
| updated_at | DateTimeField | Yes | auto_now | — | Timezone-aware | Latest write time. Bulk updates set it explicitly. |
| organization | ForeignKey | Yes | None supplied | Organization | Immutable tenant; scoped FKs as listed in the constraints | Tenant responsible for the record. |

Fields named `status`, `role`, `visibility`, `decision` and other closed vocabularies use `CharField` with `TextChoices` and corresponding database checks. The matching and reward sections describe future proposals. Field descriptions define baseline API behavior. Cross-row validation is detailed in the [constraints](DATABASE_CONSTRAINTS.md).

## Accounts

### User (existing, MVP)

The initial migration defines these fields. Existing authentication and identifier conventions apply.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| id | BigAutoField | Yes | Generated | PK | Unique | Internal user identity. |
| username | CharField(150) | Yes | None supplied | Alternate key | Unique, Django username validator | Login name. |
| email | EmailField(254) | Yes | None supplied | Alternate key | Unique as currently stored, Django email validator | Account email. |
| password | CharField(128) | Yes | Set through Django auth | — | Use Django password handling | Encoded password or unusable marker. |
| first_name | CharField(150) | No | Empty string | — | Length | Existing given name. |
| last_name | CharField(150) | No | Empty string | — | Length | Existing family name. |
| last_login | DateTimeField | No | None | — | Timezone-aware | Latest recorded login. |
| date_joined | DateTimeField | Yes | timezone.now | — | Timezone-aware | Account join time. |
| is_active | BooleanField | Yes | True | — | Django auth semantics | Active login identity. |
| is_staff | BooleanField | Yes | False | — | Django admin semantics | Admin site eligibility. |
| is_superuser | BooleanField | Yes | False | — | Django auth semantics | Broad built-in permissions. |
| groups | ManyToManyField | No | Empty relation | auth.Group | Existing Django permission relation | Built-in group grants. |
| user_permissions | ManyToManyField | No | Empty relation | auth.Permission | Existing Django permission relation | Direct Django permissions. |

### Declined accounts candidates

| Proposed model | Field disposition |
| --- | --- |
| UserProfile | No new fields. Use User.first_name and User.last_name where a name is necessary. Public profile identifiers and other profile data are outside this design. |
| UserPreference | No new fields. Read requested locale from request or session. Define persistence once notification controls or cross-device preferences are required. |

## Organizations

### Organization (MVP)

Applies `id`, `public_id`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| name | CharField(160) | Yes | None supplied | — | Trimmed, nonblank | Organization label. |
| slug | SlugField(80) | Yes | None supplied | Alternate key | Unique, canonical lowercase | Stable slug for display URLs if needed. |
| status | CharField(16) | Yes | pending | — | pending, active, suspended, archived | Tenant lifecycle. |
| public_catalog_enabled | BooleanField | Yes | False | — | Only active tenants can publish | Tenant's explicit publication setting. |
| evidence_retention_days | PositiveSmallIntegerField | No | None | — | Platform floor through 30 | Tenant evidence override. |
| found_photo_retention_days | PositiveSmallIntegerField | No | None | — | Platform floor through 90 | Tenant photo override. |

### Location (MVP)

Applies `id`, `public_id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| code | SlugField(48) | Yes | None supplied | — | Lowercase, unique within tenant | Location's stable local code. |
| name | CharField(160) | Yes | None supplied | — | Trimmed, nonblank | Staff-facing label. |
| public_label | CharField(160) | No | Empty string | — | Safe and coarse | Optional area shown in public views. |
| is_active | BooleanField | Yes | True | — | Closure via service | Open for new activity and assignments. |

### OrganizationMembership (MVP)

Applies `id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| user | ForeignKey | Yes | None supplied | User | Unique with organization | Staff account. |
| role | CharField(16) | Yes | None supplied | — | org_admin, staff | Tenant administration or location operations. |
| is_active | BooleanField | Yes | True | — | Authorize grants and deactivation through service | Current membership access. |

### StaffLocationAssignment (MVP)

Applies `id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| membership | ForeignKey | Yes | None supplied | OrganizationMembership | Same tenant and unique with location | Staff membership receiving access. |
| location | ForeignKey | Yes | None supplied | Location | Same tenant, active on grant | Location in scope. |
| is_active | BooleanField | Yes | True | — | Active assignment required for access | Revocation deactivates the row. Regrants reuse it and append audit history. |

## Inventory

### Category (MVP)

Applies `id`, `public_id`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| code | SlugField(48) | Yes | None supplied | Alternate key | Unique, canonical lowercase | Global taxonomy code. |
| name_en | CharField(100) | Yes | None supplied | — | Trimmed, nonblank | English label. |
| name_ml | CharField(100) | No | Empty string | — | Trimmed when supplied | Malayalam label. |
| is_active | BooleanField | Yes | True | — | Required for new selection | Availability of category. |
| publication_admin_required | BooleanField | Yes | True | — | Trusted taxonomy setting | Defaults to sensitive review. |

### FoundReport (MVP)

Applies `id`, `public_id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| reporter | ForeignKey | Yes | None supplied | User | Authenticated submitter, immutable | Credited finder if participation is verified. |
| category | ForeignKey | Yes | None supplied | Category | Active on selection | Submitted category. |
| intake_location | ForeignKey | Yes | None supplied | Location | Active in the same tenant | Drop-off and staff review queue. |
| found_location | ForeignKey | No | None | Location | Same tenant when set | Registered discovery location. |
| found_location_hint | CharField(240) | Conditional | Empty string | — | Required when found_location is absent | Private description of where the item was found. |
| found_on | DateField | No | None | — | Local calendar date, no future date at intake | Approximate day of discovery. |
| description_en | TextField | Conditional | Empty string | — | Nonblank in at least one language, service length limit | Finder's original English text. |
| description_ml | TextField | Conditional | Empty string | — | Nonblank in at least one language, service length limit | Finder's original Malayalam text. |
| status | CharField(16) | Yes | pending | — | pending, accepted, rejected | Submission review outcome. |
| reviewed_by | ForeignKey | Conditional | None | User | Required after decision, authorized intake staff distinct from reporter on acceptance | Reviewer and, on acceptance, person attesting to receipt. |
| reviewed_at | DateTimeField | Conditional | None | — | Required after decision, at or after creation | Review time. |
| received_at | DateTimeField | Conditional | None | — | Accepted only, no later than review time | Physical receipt time. |
| rejection_reason | CharField(32) | Conditional | Empty string | — | Allowed reason code on rejection only | Staff rejection classification. |

### FoundItem (MVP)

Applies `id`, `public_id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| source_report | OneToOneField | No | None | FoundReport | Same tenant and same reviewer/receipt via composite FK, immutable through the service | Public-origin intake link. Empty for direct staff intake. |
| category | ForeignKey | Yes | None supplied | Category | Active on selection | Staff-assigned category. |
| found_location | ForeignKey | No | None | Location | Same tenant when set | Registered discovery location. |
| found_location_hint | CharField(240) | Conditional | Empty string | — | Required if found_location is absent | Private discovery detail, or staff uses a normalized unknown marker when intake has no information. |
| found_on | DateField | No | None | — | Local calendar date, no future date at intake | Day of discovery if known. |
| custody_location | ForeignKey | Yes | None supplied | Location | Active same-tenant site when acquired or moved; equals intake location at conversion | Current custody site, or last site after release. |
| received_by | ForeignKey | Yes | None supplied | User | Authorized staff at time of receipt, immutable | Actor accepting custody. |
| received_at | DateTimeField | Yes | None supplied | — | At or before creation | Time of verified receipt. |
| description_en | TextField | Conditional | Empty string | — | At least one language, private intake text | Staff-supplied English item description. |
| description_ml | TextField | Conditional | Empty string | — | At least one language, private intake text | Staff-supplied Malayalam item description. |
| status | CharField(16) | Yes | held | — | held, listed, reserved, returned, retired | Custody and listing lifecycle. |

### PublicationReview (MVP)

Applies `id` and `updated_at`. This is the current reviewed projection. Audit records lifecycle events. See [publication workflow](../PHASE_3_11_1_PUBLICATION_WORKFLOW.md).

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| item | OneToOneField | Yes | None supplied | FoundItem | Immutable link | Custody record being assessed. |
| revision | UUIDField | Yes | uuid.uuid4 | Alternate key | Unique, fresh on replacement | Guards decisions and public preview URLs. |
| state | CharField(16) | Yes | pending | — | pending, published, rejected, invalidated | Review lifecycle. |
| sensitive | BooleanField | Yes | None supplied | — | Cannot downgrade | Requires independent administrator approval. |
| category | ForeignKey | Yes | None supplied | Category | Matches item at listing | Reviewed taxonomy. |
| custody_location | ForeignKey | Yes | None supplied | Location | Matches item at listing | Site snapshot. |
| location_label | CharField(160) | No | Empty string | — | Matches public site label | Approximate area. |
| description_en | CharField(240) | Conditional | Empty string | — | At least one language | Reviewed public English. |
| description_ml | CharField(240) | Conditional | Empty string | — | At least one language | Reviewed public Malayalam. |
| preview_tokens | ArrayField(UUIDField) | Yes | list callable | Approved image tokens | Exact sorted set at listing | Binds reviewed derivatives. |
| requested_by | ForeignKey | Yes | None supplied | User | Assigned staff | Requester. |
| decided_by | ForeignKey | Conditional | None | User | Required for publication | Decision actor. |
| exception_reason | CharField(24) | Conditional | Empty string | — | privacy or unsafe_photo | No-photo exception. |
| exception_by | ForeignKey | Conditional | None | User | Independent administrator | Exception approval. |
| ever_published | BooleanField | Yes | False | — | True while published | Distinguishes republication. |

### ItemImage (MVP)

Applies `id`, `public_id`, `created_at`, `updated_at`. Found photos follow their item tenant. Lost photos are owner-scoped.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| found_item | ForeignKey | Conditional | None | FoundItem | Exactly one parent, immutable | Found item's photograph. |
| lost_report | ForeignKey | Conditional | None | LostReport | Exactly one parent, immutable | Owner's reference photograph. |
| position | PositiveIntegerField | Yes | None supplied | — | Unique within parent, zero or greater | Display order. |
| original | StoredImageField(max_length=255) | Yes | None supplied | Private storage | Validated JPEG or PNG, immutable opaque key | Retains the original bytes. |
| public_derivative | StoredImageField(max_length=255, blank=True) | Conditional | Empty string | Private derivative storage | Found item only, sanitized JPEG, immutable once set | Private preview until approved. |
| visibility | CharField(12) | Yes | private | — | private, public; public only on approved found images | Media-level approval. Parent, custody site and tenant visibility still apply. |
| preview_token | UUIDField | Conditional | None | — | Required with a derivative; rotated on revocation | Identifies the current preview review. |
| approved_by | ForeignKey | Conditional | None | User | Required with public visibility | Staff member approving the preview. |
| approved_at | DateTimeField | Conditional | None | — | Required with public visibility | Time of the current approval. |
| deletion_requested_at | DateTimeField | No | None | — | Immutable after request and forces private visibility | Queues storage cleanup and immediately denies reads. |
| retention_requested | BooleanField | Yes | False | — | Requires deletion request | Policy cleanup must recheck eligibility. |

### ItemPrivateDetail (MVP)

Applies `id`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| found_item | OneToOneField | Yes | None supplied | FoundItem | Same item authorization, immutable | One optional staff-only record per item. |
| serial_number | CharField(128) | No | Empty string | — | Private, trim | Serial or identifying marking. |
| verification_notes | TextField | No | Empty string | — | Private, bounded length | Ownership clues or restricted storage notes. |

### LostReport (MVP)

Applies `id`, `public_id`, `created_at`, `updated_at`. Scope follows the owner.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| owner | ForeignKey | Yes | None supplied | User | Authenticated owner, immutable | Person reporting a loss. |
| category | ForeignKey | Yes | None supplied | Category | Active on selection | Reported category. |
| description_en | TextField | Conditional | Empty string | — | Nonblank in at least one language, service length limit | Owner's English description. |
| description_ml | TextField | Conditional | Empty string | — | Nonblank in at least one language, service length limit | Owner's Malayalam description. |
| lost_from | DateField | No | None | — | At or before today and lost_until if supplied | Earliest suspected date of loss. |
| lost_until | DateField | No | None | — | At or before today at submission | Latest suspected date of loss. |
| status | CharField(16) | Yes | draft | — | draft, open, resolved, withdrawn, expired | Owner report lifecycle. |
| locations | ManyToManyField | Conditional | Empty relation | Location through LostReportLocation | At least one active location in an active participating organization to open. At least one stored link while open. | Candidate locations, managed through the owner report service. |
| retention_redacted_at | DateTimeField | No | None | — | Protected by dispute guards | Historical stub marker. |

### LostReportLocation (MVP)

Applies `id`, `created_at`, `updated_at`. Location identifies its organization.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| lost_report | ForeignKey | Yes | None supplied | LostReport | Unique with location | Parent report. |
| location | ForeignKey | Yes | None supplied | Location | Active in a participating organization at selection | Potential location. |
| location_hint | CharField(240) | No | Empty string | — | Restricted as report content | Optional clue about where to look at this location. |

## Claims

### Claim (MVP)

Applies `id`, `public_id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| found_item | ForeignKey | Yes | None supplied | FoundItem | Same tenant, immutable | Item being claimed. |
| claimant | ForeignKey | Yes | None supplied | User | Immutable; one active claim per claimant/item | Person asserting ownership. |
| lost_report | ForeignKey | No | None | LostReport | Same owner through composite FK, private link | Optional association visible in the claimant scope. The staff projection excludes the whole link. |
| status | CharField(16) | Yes | submitted | — | submitted, under_review, approved, rejected, withdrawn, expired, cancelled, fulfilled | Claim status. |
| primary_reviewer | ForeignKey | Conditional | None | User | Set when assigned staff start review; differs from claimant | Staff member responsible for the review. |
| verification_risk | CharField(16) | Yes | ordinary | — | ordinary, elevated; review command can escalate | Current classification used for approval. |
| approved_by | ForeignKey | Conditional | None | User | Required for approved/fulfilled, preserved on cancellation, differs from claimant and matches the recorded primary reviewer when present | Approving staff identity. |
| approved_at | DateTimeField | Conditional | None | — | Set with approved_by; at or after creation | Time of approval. |

### ClaimEvidence (MVP)

Applies `id`, `public_id`, `created_at`. Tenant scope follows Claim.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| claim | ForeignKey | Yes | None supplied | Claim | Submitter owns parent claim, immutable | Application supported by the evidence. |
| statement | TextField | Conditional | Empty string | — | Nonblank statement or attachment required | Private evidence supplied by claimant. |
| attachment | StoredEvidenceField(max_length=255, blank=True) | Conditional | Empty string | Private storage | Bounded, decoded single-frame JPEG/PNG. Nonblank statement or attachment required. | Immutable proof object key, excluded from read projections. |
| deletion_requested_at | DateTimeField | No | None | — | Retention command | Hides staged statements and attachments pending purge. |

### VerificationLog (MVP)

Applies `id`, `created_at`. Tenant scope follows Claim. Each decision is a new row.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| claim | ForeignKey | Yes | None supplied | Claim | Tenant and item staff scope | Claim being reviewed. |
| actor | ForeignKey | Yes | None supplied | User | Assigned staff, differs from claimant | Staff reviewer. |
| decision | CharField(24) | Yes | None supplied | — | evidence_requested, independent_verified, verified, failed, revoked | Recorded verification decision. |
| risk_level | CharField(16) | Yes | ordinary | — | ordinary, elevated; elevated covers high-value, suspicious or disputed cases | Risk classification recorded with the decision. |
| notes | TextField(max_length=4000) | No | Empty string | — | Bounded and staff-only. Use minimum necessary detail. | Staff rationale or explanation. |

### Handover (MVP)

Applies `id`, `public_id`, `organization`, `created_at`, `updated_at`.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| claim | ForeignKey | Yes | None supplied | Claim | Must match tenant and item, immutable | Claim authorized to receive the item. |
| found_item | ForeignKey | Yes | None supplied | FoundItem | Same item as claim, conditional uniqueness for scheduled and completed | Item being handed over. |
| location | ForeignKey | Yes | None supplied | Location | Same tenant, current custody site on scheduling and completion | Attempt location. |
| scheduled_for | DateTimeField | Yes | None supplied | — | Timezone-aware, future or same-time at scheduling | Planned appointment. |
| status | CharField(16) | Yes | scheduled | — | scheduled, cancelled, completed | Attempt state. |
| completed_by | ForeignKey | Conditional | None | User | Required if completed, authorized staff distinct from claimant | Staff attesting to release. |
| completed_at | DateTimeField | Conditional | None | — | Required if completed, at or after creation | Actual release time. |
| confirmation_reference | CharField(128) | Conditional | Empty string | — | Required if completed; unique, UUID hex, excluded from scoped projections | Server-generated reference to the staff-attested acknowledgement. |

## Audit

### AuditLog (MVP)

Applies `id`, `organization`, `created_at`. Each event is a new row. See the [approved event registry](AUDIT_LOGGING.md#event-registry).

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| actor | ForeignKey | Conditional | None | User | Required for human actions; null only for the registered automated suspension path | Historical actor, protected from hard deletion while referenced. |
| action | CharField(48) | Yes | None supplied | — | Registered code checked with its subject type and metadata | Covers organization, location, membership, assignment, found report, found item, ownership verification and handover events. |
| subject_type | CharField(32) | Yes | None supplied | — | Allowlisted entity type | Historical reference type. |
| subject_id | PositiveBigIntegerField | Yes | None supplied | Logical internal key | Validated at write time, greater than zero | Historical subject ID survives subject retention purge. |
| metadata | JSONField | Yes | dict callable | — | Exact approved fields and typed values, enforced by the registry and a database check | Status and role codes, catalog and location change flags, a suspension source, and limited inventory codes and positive internal IDs. |

## Operations

### DisputeHold (MVP)

Applies `id`, `public_id` and `created_at`. Multiple holds may protect the same subject. [Operational controls](../PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md)

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| found_item | ForeignKey | Conditional | None | FoundItem | Exactly one target | Tenant-admin item hold. |
| lost_report | ForeignKey | Conditional | None | LostReport | Exactly one target | Platform-authorized owner hold. |
| created_by | ForeignKey | Yes | None supplied | User | Authorized actor | Places the hold. |
| released_by | ForeignKey | Conditional | None | User | Paired with released_at | Releases this hold once. |
| released_at | DateTimeField | Conditional | None | — | At or after creation | Null while active. |

## Matching (V1 implemented in Phase 4.10; MatchResult V2 planned)

`EmbeddingModelVersion` and `ItemEmbedding` are implemented in `backend/matching/models.py` (`matching/0001`–`0003`, approved `TD-033`) following the [Phase 4 logical design](../ai/EMBEDDING_DESIGN.md). `MatchResult` remains a V2 proposal.

### EmbeddingModelVersion (MVP, implemented)

Applies `id`, `created_at`. Version records are immutable in Django `save()` and PostgreSQL trigger (`42501`).

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| code | SlugField(100) | Yes | None supplied | Alternate key | Unique, nonblank, immutable | Recipe identifier (`clip-vit-b32-laion2b-fp32`). |
| model_name | CharField(100) | Yes | None supplied | — | Nonblank | Model checkpoint identifier. |
| model_revision | CharField(128) | Yes | None supplied | — | Nonblank | Pinned upstream commit hash. |
| artifact_digest | CharField(64) | Yes | None supplied | — | Lowercase 64-hex SHA-256 | Digest of canonical `artifact_manifest` (distinct from weight SHA-256). |
| artifact_manifest | JSONField | Yes | dict | — | Sanitized dict (no credentials/local paths) | Model IDs, revisions, weight/config digests, formats, versions. |
| preprocessing_version | CharField(64) | Yes | None supplied | — | Nonblank | Versioned image/encoder/text/recipe pipeline identifier. |
| dimensions | PositiveIntegerField | Yes | None supplied | — | `1..4096` | Output embedding length (`512`). |
| numeric_dtype | CharField(16) | Yes | `float32` | — | `float32` | Inference numerical precision. |
| normalization | CharField(16) | Yes | `l2` | — | `l2` | Unit-vector normalization strategy. |

### ItemEmbedding (MVP, implemented)

Applies `id`, `created_at`, `updated_at`. V1 embeds only approved `public_images()` found-item `preview` derivatives (`on_delete=PROTECT` coordinated with `purge_requested_image()`).

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| image | ForeignKey | Yes | None supplied | ItemImage (`PROTECT`) | Unique with `model_version` | Source photograph. |
| model_version | ForeignKey | Yes | None supplied | EmbeddingModelVersion (`PROTECT`) | Immutable recipe selection | Model and preprocessing recipe used. |
| input_digest | CharField(64) | Yes | None supplied | — | Lowercase 64-hex SHA-256 | Digest of approved derivative bytes consumed. |
| publication_revision | UUIDField | Yes | None supplied | — | Non-null UUID | Reviewed `PublicationReview.revision` snapshot. |
| preview_token | UUIDField | Yes | None supplied | — | Non-null UUID | Approved `ItemImage.preview_token` snapshot. |
| vector | ArrayField(FloatField, null=True) | Conditional | None | — | Non-null iff `status=ready`; 1-D, finite, non-zero, `len == dimensions` (PostgreSQL CHECK + trigger) | PostgreSQL `float8[]` storage (`4,116 B` mean dense column size); cast to `float32` on read. |
| status | CharField(16) | Yes | `pending` | — | `pending`, `ready`, `failed`, `stale` | Generation and freshness state. |
| generated_at | DateTimeField(null=True) | Conditional | None | — | Non-null iff `status=ready` | Successful generation timestamp. |
| attempts | PositiveIntegerField | Yes | `0` | — | `>= 0` | Bounded retry counter (max `5`). |
| retry_after | DateTimeField(null=True) | No | None | — | Set with `status=failed` | Next earliest retry timestamp. |
| failure_code | CharField(64) | Conditional | `""` | — | Allowlisted codes only (no raw exception/paths) | Typed failure indicator. |

### MatchResult (V2)

Applies `id`, `organization`, `created_at`, `updated_at`. The organization identifies the candidate's tenant. Visibility follows the query report owner.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| lost_report | ForeignKey | Yes | None supplied | LostReport | Open when scoring | Owner-scoped query report. |
| found_item | ForeignKey | Yes | None supplied | FoundItem | Same tenant as the stored organization; eligible public listing in selected location | Candidate item. |
| model_version | ForeignKey | Yes | None supplied | EmbeddingModelVersion | Version used for image inputs | Embedding recipe for the result. |
| ranker_version | CharField(64) | Yes | None supplied | — | Part of result uniqueness | Text/image scoring pipeline version. |
| input_fingerprint | CharField(64) | Yes | None supplied | — | SHA-256 hex of canonical approved inputs and revisions | Detects stale rankings after edits. |
| score | FloatField | Yes | None supplied | — | Finite, normalized to [0, 1] | Ranking signal with version-dependent meaning. |

## Future reward eligibility

### FinderRewardEligibility (V3)

Applies `id`, `public_id`, `created_at`, `updated_at`. Tenant and credited finder follow the report.

| Field | Django type | Required | Default | Relationship | Validation | Description |
| --- | --- | --- | --- | --- | --- | --- |
| found_report | OneToOneField | Yes | None supplied | FoundReport | Accepted credited report, one record per report | Contribution under review. |
| custody_event | ForeignKey | Yes | None supplied | AuditLog | Valid event for same report and tenant | Evidence for custody points. |
| recovery_event | ForeignKey | No | None | AuditLog | Valid completion for the derived item and tenant | Evidence for additional points and potential monetary eligibility. |
| status | CharField(16) | Yes | pending | — | pending, eligible, ineligible, revoked | Program eligibility outcome. |
| reviewed_by | ForeignKey | Conditional | None | User | Required on decision; independent of credited finder | Reward reviewer. |
| reviewed_at | DateTimeField | Conditional | None | — | Set with reviewed_by | Eligibility review time. |
