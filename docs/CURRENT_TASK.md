# Current task

**Phase 4.6 — Authorized location and date candidate filtering completed on `feature/ai-matching-engine`.**

- [Candidate filtering technical report](ai/PHASE_4_6_CANDIDATE_FILTERING.md)
- [Phase 4.6 learning guide](learning/PHASE_4_6_EXPLANATION.md)
- [AI architecture](ai/AI_ARCHITECTURE.md)
- [Experiment notebook](../experiments/notebooks/03_location_date_filtering.ipynb)

Implemented `backend/matching/candidates.py` (`select_candidates`, `revalidate_candidates`) reusing Phase 3 authorization (`public_found_items`, `public_images`, `own_lost_reports`, `eligible_lost_report_locations`) with zero schema changes or DB writes. Executed all 3 code cells of `03_location_date_filtering.ipynb` on `Lost & Found Matchmaker AI` (`0.96s`). Passed `15` dataset tests and `257` backend tests (`249` previous + `8` new `CandidateFilteringTests`) on disposable PostgreSQL 16, passed Django system/migration checks, and verified constant `4`-query execution across `30` (`21.86 ms`), `100` (`29.09 ms`), and `300` (`65.12 ms`) candidates.

**Dataset & pre-4.7 notes:** Phase 4.3 remains pilot-ready (`48` source photos, `23` active items, `35` queries) with `ready_for_final_evaluation = false` pending owner confirmations. Two Phase 4.5 preprocessing review items (word boundaries in phrase mapping and accented Latin tokenization) are tracked for targeted regression checks before Phase 4.7 scoring.

Next milestone is **4.7 — TF-IDF keyword baseline**, pending authorization.
