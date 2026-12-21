# Implementation plan

The numbered sequence covers the organization foundation, MVP domain models and backend readiness. A dedicated AI phase follows the foundation and is required for V1 release. V2 and V3 are separately scoped. Start with PostgreSQL 16 and the existing custom User and auth migration chain.

## MVP sequence

V1 plans 21 models including User. Phase 3 implemented 19 including PublicationReview and DisputeHold, and Phase 4.10 implemented the remaining 2 (`EmbeddingModelVersion` and `ItemEmbedding`), reaching 21 implemented V1 models. Each phase uses the previous phase's outputs where indicated. Generate and review migrations only in the appropriate implementation phase.

| Phase | Depends on | Work and exit check |
| --- | --- | --- |
| 3.2 — Tenant foundation | 3.1 | Add Organization, Location, OrganizationMembership and StaffLocationAssignment. Use existing User. Prove a reversible composite FK in a PostgreSQL test database and inspect actual constraints. Establish tenant/assignment query patterns and authorization tests for two organizations. |
| 3.3 — Audit foundation | 3.2 | Add AuditLog and action schemas. Wire the organization and membership commands to write audit atomically. Test actor attribution, append-only runtime behavior and restricted payloads. [Implemented audit foundation](AUDIT_LOGGING.md) |
| 3.4 — Found intake and custody | 3.2, 3.3 | Add Category, FoundReport, FoundItem and ItemPrivateDetail. Support assigned staff direct intake and atomic public-report acceptance. Exercise wrong-tenant FKs, review and custody races, and audited transfers. [Phase 3.4 learning notes](../learning/PHASE_3_4_EXPLANATION.md) |
| 3.5 — Lost reports and locations | 3.2–3.4 | Add LostReport and LostReportLocation. Implement private owner workflows, bilingual fields and an explicit through model for participating locations across organizations. Test concurrent attempts to remove all locations through the service and direct database writes. [Phase 3.5 learning notes](../learning/PHASE_3_5_EXPLANATION.md) |
| 3.6 — Private images | 3.4, 3.5 | Add ItemImage once both parent types exist. Validate photos and implement restricted storage, derivative processing, per-image moderation and safe deletion retries. Test direct URL access and parent/tenant visibility. [Phase 3.6 operation and deployment](../learning/PHASE_3_6_EXPLANATION.md) |
| 3.7 — Claims and evidence | 3.4–3.6 | Add Claim and ClaimEvidence. Test duplicate submissions, concurrent different claimants, private evidence isolation and claim linkage to an owner's report. [Phase 3.7 learning notes](../learning/PHASE_3_7_EXPLANATION.md) |
| 3.8 — Ownership verification | 3.7 | Add VerificationLog and staff approve, reject and cancel services. Test atomic item reservation, one approved claim, self-approval backstops, current-location scope and independent verification for elevated risk. [Phase 3.8 learning notes](../learning/PHASE_3_8_EXPLANATION.md) |
| 3.9 — Handover and finder event trail | 3.8 | Implemented. Atomic pickup lifecycle, exactly-once release under concurrency, current-scope checks, cancellation, and separate verified custody and recovery events. |
| 3.10 — APIs and Django admin | 3.3–3.9 | Implemented. Added session and CSRF-protected owner, staff and management commands, scoped Django admin, and an allowlisted public UUID catalog. No shared cache or job was introduced. |
| 3.11 — Operational data controls | 3.10 | Completed. Added guarded retention, dispute holds and restricted exports. Measured queues and bilingual search and kept immutable history protected. [Phase 3.11 operational controls](../PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md) |
| 3.11.1 — Found item publication | 3.11 | Completed. Added scoped staff publication, independent sensitive approval, reasoned photo exceptions and revocable previews. The receipt-to-handover integration now uses real publication. [Workflow](../PHASE_3_11_1_PUBLICATION_WORKFLOW.md) |
| 3.12 — Core backend readiness review | 3.11.1 | Completed with limitations. Verified fresh installation, Phase 2 upgrade, reversal, recovery workflows and concurrency on disposable PostgreSQL. [Review](../PHASE_3_12_BACKEND_READINESS_REPORT.md) · [AI assessment](../AI_MATCHING_READINESS.md) |

## V1 dedicated AI phase

See the [Phase 4 implementation roadmap](../ai/IMPLEMENTATION_PLAN.md) and [logical embedding design](../ai/EMBEDDING_DESIGN.md). Implement `EmbeddingModelVersion` before `ItemEmbedding`. Evaluate TF-IDF, pretrained text-to-image and image-to-image search, and hybrid retrieval across approved inventory and selected locations. Compare local Malayalam-to-English translation, multilingual embeddings and Manglish handling. Apply a calibrated threshold and return up to three candidates or a no-close-match result. Evaluate all four approved language styles before V1 release. Compare runtime, storage and relevance before adopting a vector extension.

## V2 models and feature gate

Add persistent `MatchResult` history once there is a use case for retaining ranked outcomes. Notifications and a durable outbox depend on selected delivery channels and reliability requirements. Their model designs are outside this count.

## V3 models and feature gate

`FinderRewardEligibility` depends on retained, typed acceptance and recovery events and the approved custody/recovery award stages, organization monetary policy, independent staff approval and per-stage duplicate prevention. A payout ledger or courier shipment model requires a separate design once the financial rules and delivery responsibilities are known. Neither is included in the model count.

See the [model decisions](DATABASE_DESIGN.md#model-decisions), [data dictionary](DATA_DICTIONARY.md) and [status workflows](STATUS_WORKFLOWS.md).
