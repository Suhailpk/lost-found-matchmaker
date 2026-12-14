# Database design

Phase 3.1 specifies a PostgreSQL 16 schema for the existing Django 5.2 modular monolith. Each organization manages its own inventory and claims in the same database. Accounts are shared across organizations. A single account can report a loss, submit a find, and claim an item. Staff authority comes from an active organization membership and, for location operations, an active assignment at the relevant location.

## Baseline

`accounts.User` extends `AbstractUser` with a unique email. It uses an existing BigAutoField key, username authentication, standard Django permissions and the existing initial migration. Django REST Framework uses session authentication, with the health endpoint explicitly open to guests. The inventory, matching and claims apps are scaffolds. PostgreSQL settings and the health check are already present. `config` owns settings and routing. Django's `is_staff` controls admin access. Organization roles govern custody, review and handover.

## Model decisions

The proposal contains **21 models including the existing User**. MVP contains **17 models (16 new)**. V2 contains **3** and V3 contains **1**. The total excludes declined candidates, Django framework models, and any later notification, payment or delivery designs.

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
| inventory | ItemImage | MVP | One table for multiple found-item or lost-report photos. Two typed foreign keys with an exactly-one check keep referential integrity. |
| inventory | ItemPrivateDetail | MVP | Optional one-to-one row for staff-only ownership clues, separated from listing fields. |
| inventory | LostReport | MVP | Private owner report with candidate locations inside one organization. |
| inventory | LostReportLocation | MVP | Added explicit through model to support multiple loss locations and a possible location-specific hint without changing report scope. |
| claims | Claim | MVP | Holds a claimant's application, lifecycle and approving actor. Parallel claimants are allowed. |
| claims | ClaimEvidence | MVP | Supports multiple confidential submissions with independent attachment retention. |
| claims | VerificationLog | MVP | Immutable decisions about ownership and evidence, including requests and revocation, with a real FK to Claim. |
| claims | Handover | MVP | Separate attempt records preserve cancelled attempts and evidence of physical transfer. |
| audit | AuditLog | MVP | Tenant-scoped operational events for attribution, custody, permissions and lifecycle history. |
| matching | EmbeddingModelVersion | V2 | Added immutable recipe registry. Many image embeddings share a model artifact, preprocessing configuration and output dimension. |
| matching | ItemEmbedding | V2 | One vector per image and version. Both lost and found photos can be embedded through ItemImage. |
| matching | MatchResult | V2 | Versioned candidate ranking per lost report and found item. Scores inform review and carry no ownership authority. |
| inventory | FinderRewardEligibility | V3 | Optional one-to-one reward eligibility record for a credited report. Add with the reward program when eligibility needs processing or disputes. |

Keep `organizations` separate because tenant identity and staff assignments are shared by several domains. Add `audit` for common event storage with no dependencies back into inventory or claims models. Inventory owns item facts and intake. Claims owns evidence, decisions and release. The matching app consumes approved inputs and can be deployed later within the same backend.

## How records fit together

- A finder submits a FoundReport to one organization and intake location. Acceptance records approval by an assigned staff member distinct from the finder and physical receipt together, then creates a FoundItem. The item can point to its source report through an optional one-to-one FK. Direct staff intake records the receiving staff member and location without a source report.
- A found location describes where someone discovered the item. It can be a registered Location with an optional private hint or an off-site description. Custody location records where the organization currently keeps it. A custody transfer changes only the latter and creates an audit event with origin and destination.
- Each lost report is scoped to one organization. A user who lost something across organizations can file separately with each. Keep the submitted English or Malayalam text as entered in explicit language fields. Require at least one description and support both when supplied. The MVP can filter by category and location and search both text fields. Malayalam tokenization, transliteration and semantic ranking can evolve from measured search quality.
- Found item listings can be published only after staff review of a safe description and any public photo derivatives. FoundReport, LostReport, private detail, evidence and verification data have restricted views. A found-item listing can show a coarse location and an approved derivative while omitting the original report, precise discovery hint and claimant data.
- A claimant can optionally link their own lost report in the same organization. Staff evaluate evidence under the current custodian's scope, record verification, and may approve one claim at a time. A successful handover fulfils that claim and closes competition for the item.

## Identifiers and conventions

Use BigAutoField for internal keys and joins. It matches the existing User schema and keeps FK indexes compact. Add unique UUIDv4 values on client-addressed resources so URLs can use stable, hard-to-guess identifiers. A UUID still requires an authorization check. Use ordinary FK fields for Django ORM joins, explicit through models when an association has rules or fields, and optional OneToOneField for private detail and intake conversion. Repeated tenant or item keys appear only where they make critical scope checks enforceable.

Use timezone-aware timestamps and stable TextChoices codes. Created and updated timestamps apply to mutable records. Append-only events need a creation timestamp. Use explicit status transitions and record domain times such as receipt and completion. Database checks protect stored codes and row consistency. Django services protect transitions, permissions and cross-row invariants. [Database constraints](DATABASE_CONSTRAINTS.md)

## Future integration

- **Matching and notifications.** V2 can schedule per-organization jobs after commits. Use immutable model and preprocessing versions, strip metadata, and authorize the input image set before embedding it. Compute candidates using current listing eligibility and input fingerprints. Invalidate results when source data or access changes, and recheck scope at read time. Keep the initial storage proposal portable. Consider pgvector only after measuring size, speed and retrieval quality. If notification delivery needs retries, add durable delivery or outbox records with idempotency when the channel is selected.
- **Finder rewards.** MVP records verified public intake and completed recovery as durable evidence. Under the proposed policy, a credited finder qualifies when their report is accepted with custody, even before recovery. A successful recovery is a second eligible event for a credited finder without an existing award. Eligibility is derived from retained intake or completion audit events in MVP. V3 may persist one eligibility record per report and approve it under program rules. Payouts, reversals and accounting require a separate design.
- **Courier delivery.** Handover represents proven release to the owner in MVP. V3 delivery can add shipment attempts and delivery proof as a separate workflow linked to a handover once responsibilities, retention and disputes are defined. Scheduling a courier or issuing a label cannot complete the handover.

## Open product decisions

| Decision | Working assumption |
| --- | --- |
| Tenant onboarding and permissions | A platform operator activates organizations. Membership can exist in more than one tenant, with explicit location assignments in each. Organization admins manage membership but still need a location assignment for custody and claim work. |
| Public catalog and discovery | Staff enable safe listings on a per-organization basis. Exact discovery details and original images stay internal. Lost reports are private. |
| Claim handling and appeals | One assigned staff member can review and record handover, with self-approval and self-handover prohibited. Claims rejected on their merits are terminal. A new claim can be submitted with new evidence and remains subject to abuse controls. |
| Finder eligibility | Confirm whether verified intake alone qualifies, whether staff can receive rewards for public submissions, and how duplicate contributions and reversals are handled. |
| Retention | Confirm time limits for rejected evidence, closed cases, audit and media with operators before production. Preserve holds and minimize personal data during routine cleanup. |

See the [entity diagrams](ER_DIAGRAM.md), [data dictionary](DATA_DICTIONARY.md), [status workflows](STATUS_WORKFLOWS.md) and [implementation plan](IMPLEMENTATION_PLAN.md).
