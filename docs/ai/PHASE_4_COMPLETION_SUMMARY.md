# Phase 4 completion handoff

Phase 4.18 closes the technical prototype review. The [detailed readiness review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) is the authoritative source of test, benchmark, licensing, traceability and quality evidence. Phase 4 software is integrated in the AI feature branch. Full independent evaluation remains blocked, and no production deployment is authorized.

## What is available

- Core Django Phase 3 domain services, PostgreSQL and scoped session APIs.
- NFC and local multilingual preprocessing, TF-IDF word/character retrieval, paired CLIP image/text encoders, independent text/image and combined matching, weighted and RRF strategies, per-mode rejection.
- Two implemented matching models and three matching migrations, eligible sanitized-image embeddings, immutable version metadata, hold-aware purge and read-time invalidation.
- Authenticated `POST /api/v1/matching/search/` with explicit filters, bounded uploads, response allowlist and local one-inference admission. Matching stays separate from ownership approval and handover.
- Existing `.venv` and separate `.venv-ai`, pinned local artifacts, 13 notebooks and Phase 4 technical/learning reports.

## Readiness and gates

| Scope | Verdict |
| --- | --- |
| AI implementation | READY WITH LIMITATIONS |
| Controlled local API MVP | READY WITH LIMITATIONS |
| Full independent evaluation | BLOCKED |
| Production | BLOCKED |

TD-038 and TD-039 local approvals remain valid. The dataset contains 23 active items (5 primary staged, 1 extension, 17 licensed external) and 24 approved personal derivatives. Seven external images remain quarantined. The original 30-primary-object goal still needs 25 distinct primary objects. v4.14 remains the runtime default, v4.16 the deliberately selected pilot evaluation policy; both are provisional. The v4.16 frozen hash is unchanged. The corrected authored diagnostic Top-1 and Top-3 are 9/10 each, FPR 2/4 (target <=10%, failed). Real held-out image queries reached 4/4 across two objects, no independent negatives. Privacy and scope tests and the fresh performance/regression results are in the detailed review.

## Next work (separate owner authorization)

1. Review the existing branch for integration into develop with a merge commit after checks. Do not merge into main or delete the feature branch.
2. Plan the next frontend phase: authentication, staff intake/publication, owner report/search/claim, human verification and handover UI using existing APIs. The React application currently only checks the connection.
3. Separately collect approximately 25 further primary objects, new independent query photos/descriptions and hard negatives; calibrate on a new calibration split and evaluate on untouched held-out groups. Decide final model/threshold and default policy only after evidence.
4. Before any deployment resolve retention KI-013, secure transport, role separation, shared admission/rate limits, operational monitoring, resource cleanup scheduling, licensing/attribution and privacy controls.

Use the [approved requirements](AI_REQUIREMENTS.md), [API contract](MATCHING_API_CONTRACT.md), [initial roadmap](IMPLEMENTATION_PLAN.md), [finalization report](PHASE_4_FINALIZATION_AND_INTEGRATION.md), [Phase 5 handoff](../frontend/PHASE_5_HANDOFF.md) and [final learning guide](../learning/PHASE_4_FINAL_LEARNING_GUIDE.md). Preserve historical artifacts and existing approved permissions.
