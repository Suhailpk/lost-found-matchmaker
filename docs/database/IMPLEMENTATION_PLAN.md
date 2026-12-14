# Implementation plan

Phase 3.1 ends with these reviewed design documents. The numbered implementation sequence covers the MVP foundation and its release checks. V2 and V3 follow as separately scoped work. Start with PostgreSQL 16 and the existing custom User and auth migration chain.

## MVP sequence

The MVP has 17 models including User. Each phase uses the previous phase's outputs where indicated. Generate and review migrations only in the appropriate implementation phase.

| Phase | Depends on | Work and exit check |
| --- | --- | --- |
| 3.2 — Tenant foundation | 3.1 | Add Organization, Location, OrganizationMembership and StaffLocationAssignment. Use existing User. Prove a reversible composite FK in a PostgreSQL test database and inspect actual constraints. Establish tenant/assignment query patterns and authorization tests for two organizations. |
| 3.3 — Audit foundation | 3.2 | Add AuditLog and action schemas. Wire the organization and membership commands to write audit atomically. Test actor attribution, append-only runtime behavior and restricted payloads. |
| 3.4 — Found intake and custody | 3.2, 3.3 | Add Category, FoundReport, FoundItem and ItemPrivateDetail. Support assigned staff direct intake and atomic public-report acceptance. Exercise wrong-tenant FKs, review and custody races, and audited transfers. |
| 3.5 — Lost reports and locations | 3.2–3.4 | Add LostReport and LostReportLocation. Implement private owner workflows, bilingual fields and scope requirements for active locations. Test concurrent attempts to remove all locations. |
| 3.6 — Private images | 3.4, 3.5 | Add ItemImage once both parent types exist. Validate photos and implement restricted storage, derivative processing, per-image moderation and safe deletion retries. Test direct URL access and parent/tenant visibility. |
| 3.7 — Claims and evidence | 3.4–3.6 | Add Claim and ClaimEvidence. Test duplicate submissions, concurrent different claimants, private evidence isolation and claim linkage to an owner's report. |
| 3.8 — Ownership verification | 3.7 | Add VerificationLog and staff approve, reject and cancel services. Test atomic item reservation, one approved claim, self-approval backstops and current-location scope. |
| 3.9 — Handover and finder event trail | 3.8 | Add Handover. Complete all related transitions and the recovery audit event atomically. Confirm repeat release prevention under concurrency, stale scope, cancellation, and derived finder eligibility evidence. |
| 3.10 — APIs and Django admin | 3.3–3.9 | Expose approved service commands using existing auth and CSRF. Scope staff access and owner access. Build the public projection with UUID endpoints. Verify serializers, admin, jobs and cache keys cannot cross tenant boundaries. |
| 3.11 — Operational data controls | 3.10 | Confirm retention and recovery policy, add authorized cleanup/hold procedures, verify media revocation and restricted exports, and measure queue indexes and bilingual search on representative data. |
| 3.12 — MVP release review | 3.11 | Verify fresh installs and upgrade from Phase 2 on disposable PostgreSQL databases. Where migrations are reversible, test reversal in a disposable environment. Run workflow/concurrency tests and confirm a full handover with no cross-tenant leaks or live-data changes during validation. Document release findings and carry forward agreed V2 gates. |

## V2 models and feature gate

`EmbeddingModelVersion` → `ItemEmbedding` → `MatchResult`. Requires working authorized photos and reports, representative English and Malayalam inputs, and an agreed relevance benchmark. Compare runtime, storage and search quality before adopting a vector extension. Notifications and a durable outbox depend on selected delivery channels and reliability requirements. Their model designs are outside this count.

## V3 models and feature gate

`FinderRewardEligibility` depends on retained, typed acceptance and recovery events and an agreed eligibility, appeals and anti-abuse policy. A payout ledger or courier shipment model requires a separate design once the financial rules and delivery responsibilities are known. Neither is included in the model count.

See the [model decisions](DATABASE_DESIGN.md#model-decisions), [data dictionary](DATA_DICTIONARY.md) and [status workflows](STATUS_WORKFLOWS.md).
