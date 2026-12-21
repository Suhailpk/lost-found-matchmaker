# Database design

Phase 3.1 specifies a PostgreSQL 16 schema for the existing Django 5.2 modular monolith. Each organization manages its own inventory and claims in the same database. Accounts are shared across organizations. A single account can report a loss, submit a find, and claim an item. Staff authority comes from an active organization membership and, for location operations, an active assignment at the relevant location.

## Baseline

`accounts.User` extends `AbstractUser` with a unique email. It uses an existing BigAutoField key, username authentication, standard Django permissions and the existing initial migration. Django REST Framework uses session authentication, with the health endpoint explicitly open to guests. Inventory implements found intake, held-item custody, and private lost reports and item images. Found-item derivatives require individual moderation. Claims supports owner submissions, private evidence, scoped verification and atomic reservations. Matching remains scaffolded. PostgreSQL settings and the health check are already present. `config` owns settings and routing. Django's `is_staff` controls admin access. Organization roles govern custody, review and handover.

## Model decisions

Phase 3 implements **19 models including User**. Phase 4.10 implemented the **2 V1 matching models** (`EmbeddingModelVersion` and `ItemEmbedding`), bringing implemented MVP models to **21**. V2 (`MatchResult`) and V3 (`FinderRewardEligibility`) each propose one additional model, bringing the overall design to **23**. The total excludes declined candidates, Django framework models, and any later notification, payment or delivery designs.

| App | Candidate | Release | Decision |
| --- | --- | --- | --- |
| accounts | User | MVP, existing | Use the auth identity for owners, finders and staff. |
| accounts | UserProfile | Declined | Existing name fields cover current identity display. Revisit when an actual profile requirement emerges. |
| accounts | UserPreference | Declined | Use request or session locale for MVP. Introduce persistent preferences when users need cross-device settings or notification controls. |
| organizations | Organization | MVP | Owns the tenant lifecycle and operational records. |
| organizations | Location | MVP | Distinguishes where an item was found, where it is held, and where staff can act. |
| organizations | OrganizationMembership | MVP | Explicit user–organization through model holds tenant role and access status. |
| organizations | StaffLocationAssignment | MVP | Explicit membership–location through model permits multiple assignments and revocation. |
| inventory | Category | MVP | Small global taxonomy shared across organizations for consistent filtering and matching. Deactivate obsolete categories. |
| inventory | FoundReport | MVP | Keeps a citizen's unverified submission, reporter attribution and review trail. |
| inventory | FoundItem | MVP | Represents a physical item received into custody. Staff may create one directly or accept a report into exactly one item. |
| inventory | PublicationReview | MVP | One current reviewed revision per item, with a protected approval and preview snapshot. |
| operations | DisputeHold | MVP | Protected placement and release on an item or an owner report. Multiple holds can overlap. |
| inventory | ItemImage | MVP | One table for multiple found-item or lost-report photos. Two typed foreign keys with an exactly-one check keep referential integrity. |
| inventory | ItemPrivateDetail | MVP | Optional one-to-one row for staff-only ownership clues, separated from listing fields. |
| inventory | LostReport | MVP | Private, owner-scoped report covering locations across participating organizations. |
| inventory | LostReportLocation | MVP | An explicit through model records one link per location, supports a private location hint, and derives organization from the Location. |
| claims | Claim | MVP | Holds a claimant's application, lifecycle and approving actor. Parallel claimants are allowed. |
| claims | ClaimEvidence | MVP | Supports multiple confidential submissions with independent attachment retention. |
| claims | VerificationLog | MVP | Immutable decisions about ownership and evidence, including requests and revocation, with a real FK to Claim. |
| claims | Handover | MVP | Separate attempt records preserve cancelled attempts and evidence of physical transfer. |
| audit | AuditLog | MVP | Tenant-scoped operational events for attribution, custody, permissions and lifecycle history. |
| matching | EmbeddingModelVersion | MVP (Phase 4.10, implemented) | Immutable recipe registry (`matching_embeddingmodelversion`, ORM + PL/pgSQL `42501` guard). Many image embeddings share a model artifact, preprocessing configuration and output dimension. |
| matching | ItemEmbedding | MVP (Phase 4.10, implemented) | One vector per `(image, model_version)` via `ArrayField(FloatField)` with PostgreSQL finite/shape/non-zero guards, `PROTECT` FKs, hold-aware purge coordination and V1 found-preview scope. |
| matching | MatchResult | V2 | Versioned candidate ranking per lost report and found item. Scores inform review and carry no ownership authority. |
| inventory | FinderRewardEligibility | V3 | Optional one-to-one reward eligibility record for a credited report. Add with the reward program when eligibility needs processing or disputes. |

Keep `organizations` separate because tenant identity and staff assignments are shared by several domains. The `audit` app stores typed, append-only tenant events. Organization, intake and claim review commands record mandatory events in the same transaction. The audit registry validates four organization subject types plus found reports, found items, claims and handovers. The history retains a logical subject ID without a permanent subject FK. [Audit architecture](AUDIT_LOGGING.md) Inventory owns item facts and intake. Claims owns evidence, decisions and release. The matching app consumes approved inputs in the same backend. Phase 4.10 implemented the two matching models, bringing the project model count to 21.

## How records fit together

- A finder submits a FoundReport to one organization and intake location. Acceptance records approval by an assigned staff member distinct from the finder and physical receipt together, then creates a FoundItem. The item can point to its source report through an optional one-to-one FK. A composite FK also requires the same organization, receiving staff member and receipt time as that report. Staff supply a separate intake description at conversion. Public text comes exclusively from the current PublicationReview. Direct staff intake records the receiving staff member and location without a source report.
- A found location describes where someone discovered the item. It can be a registered Location with an optional private hint or an off-site description. Custody location records where the organization currently keeps it. A custody transfer changes only the latter and creates an audit event with origin and destination.
- One owner-scoped lost report can select multiple locations across participating organizations through LostReportLocation. The report follows its owner. Location selection grants staff no access to the report or to another tenant. PostgreSQL requires an open report to retain at least one stored location link. The service separately checks catalog eligibility. Preserve the English or Malayalam text as entered and require at least one description. Match over approved public candidates at the selected locations in active participating organizations. Use the candidate's custody location as the location filter, exclude exact discovery details from ranking inputs and output, and recheck publication before returning results.
- Organizational catalog participation is opt-in and defaults to disabled. An individual found item needs staff approval of its safe description and any public photo derivatives before it becomes searchable. FoundReport, LostReport, private detail, evidence and verification data have restricted views. A found-item listing can show a coarse location and an approved derivative while omitting the original report, precise discovery hint and claimant data.
- A claimant can optionally link their own lost report. A PostgreSQL foreign key enforces the owner pair, and the staff claim projection excludes that link. The claimant can submit relevant facts separately as claim evidence. Staff evaluate evidence under the current custodian's scope, record verification, and may approve one claim at a time. A successful handover fulfils that claim and closes competition for the item.

## Identifiers and conventions

Use BigAutoField for internal keys and joins. It matches the existing User schema and keeps FK indexes compact. Add unique UUIDv4 values on client-addressed resources so URLs can use stable, hard-to-guess identifiers. A UUID still requires an authorization check. Use ordinary FK fields for Django ORM joins, explicit through models when an association has rules or fields, and optional OneToOneField for private detail and intake conversion. Repeated tenant or item keys appear only where they make critical scope checks enforceable.

Use timezone-aware timestamps and stable TextChoices codes. Created and updated timestamps apply to mutable records. Append-only events need a creation timestamp. Use explicit status transitions and record domain times such as receipt and completion. Database checks protect stored codes and row consistency. Django services protect transitions, permissions and cross-row invariants. [Database constraints](DATABASE_CONSTRAINTS.md)

## Matching and future integration

- **V1 matching.** The implemented V1 retrieval uses NFC, local bilingual/Manglish alternatives, TF-IDF and paired CLIP text/image and hybrid retrieval against approved candidate photos. Unrestricted translation and full language generalization remain evaluation-dependent. Store image embeddings and immutable model/preprocessing versions. Evaluate ranking quality and thresholds on representative English and Malayalam examples. Return up to three public candidates above the threshold and a clear no-close-match result when none qualify. Authorize private owner inputs and strip image metadata before processing. Keep the initial storage portable and consider pgvector after measurement. V2 can persist MatchResult history and invalidate stale entries using input fingerprints and publication checks. If notification delivery needs retries, design an idempotent outbox when the channel is selected.
- **Finder rewards.** Verified custody qualifies a credited registered finder for partial digital points. Confirmed recovery qualifies for additional points and an optional monetary reward. Staff can qualify for digital recognition. Staff monetary rewards require organization policy and independent approval. Nobody may approve their own contribution or reward. Keep the intake and recovery events as separate evidence and enforce idempotency per credited report and reward stage. V3 can persist the eligibility case, with per-stage award accounting, payout and reversal designs scoped separately.
- **Courier delivery.** Handover represents proven release to the owner in MVP. V3 delivery can add shipment attempts and delivery proof as a separate workflow linked to a handover once responsibilities, retention and disputes are defined. Scheduling a courier or issuing a label cannot complete the handover.

## Confirmed operating decisions

| Decision | Approved policy |
| --- | --- |
| Tenant onboarding and permissions | Each organization independently grants or revokes membership. Staff select one organization context, and roles never carry across organizations. Admins still need an assignment for custody and claims. |
| Public catalog and discovery | Staff enable safe listings on a per-organization basis. Exact discovery details and original images stay internal. Lost reports are private. |
| Claim handling and appeals | An assigned reviewer may also hand over an ordinary item. High-value, suspicious or disputed cases require independent additional verification before approval or release. Staff cannot approve their own claim or finder contribution. |
| Finder eligibility | Separate custody points, recovery points and optional monetary rewards. Require independent approval for staff monetary awards and prevent duplicate grants and self-approval. |
| Retention | Use platform defaults with bounded organization overrides and block deletion during active disputes. The prototype schedule requires real-world deployment review. See the retention table in the constraints document. |

## Privacy boundary for shared searches

The matching service searches the public projection across selected locations on behalf of the report owner. Tenant staff cannot read the private report, its selected locations at other tenants, its private photographs or matching history. Claim review continues to operate in the candidate item's tenant.

See the [entity diagrams](ER_DIAGRAM.md), [data dictionary](DATA_DICTIONARY.md), [status workflows](STATUS_WORKFLOWS.md) and [implementation plan](IMPLEMENTATION_PLAN.md).

Phase 4.18 verified the matching schema and clean migration rollback/reapplication on an empty disposable PostgreSQL database. See the [final AI readiness review](../ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
