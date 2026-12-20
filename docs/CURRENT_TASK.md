# Current task

**Phase 4.12 — Image-to-image matching implemented on `feature/ai-matching-engine` (real multi-view personal-photo calibration pending owner confirmation).**

- [Phase 4.12 technical report](ai/PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md)
- [Phase 4.12 learning guide](learning/PHASE_4_12_EXPLANATION.md)
- [Matching & ranking strategy](ai/MATCHING_AND_RANKING.md)
- [Privacy & security](ai/PRIVACY_AND_SECURITY.md)
- [Notebook](../experiments/notebooks/09_image_to_image_matching.ipynb)

Implemented [backend/matching/image_image.py](../backend/matching/image_image.py) (`v4.12.0`, `search_image_to_image()`), hardened `ephemeral_query_image_file()` isolation when `temp_root=None` in [image_preprocessing.py](../backend/matching/image_preprocessing.py), added resolved `artifact_dir` into `_SHARED_ENCODERS` cache keying in [encoders.py](../backend/matching/encoders.py), and enforced mandatory live derivative SHA-256 verification (`verify_checksums=True`) plus per-contributing-photo revalidation and `try/finally` `0o700`/`0o600` cleanup across all success and error paths.

Verified PostgreSQL 16 integration, duplicate-source exclusion guards (`check_evaluation_pair_independence()`), hard-negative cosines (`powerbanks` `0.7404` vs synthetic transforms `0.6740–0.9912`), `0.0` preview round-trip parity, `288.80 ms` warm mean CPU latency (`12` PG queries/search, `859.51 MB` peak RSS), `642.89 ms` 300-vector PG16 scaling, executed [09_image_to_image_matching.ipynb](../experiments/notebooks/09_image_to_image_matching.ipynb) (`31.21s`, outputs cleared in Git), and passed **`334/334` tests** (`284` Django PG16 backend + `35` AI/ML + `15` dataset).

**Dataset status:** `24` personally photographed images across `6` object groups remain `pending` owner permissions (`owner_review_checklist.csv`); real multi-view image-to-image accuracy evaluation remains pending those approvals (`ready_for_final_evaluation = false`).

Next milestone is **4.13 — Hybrid and combined matching**, awaiting start (and optional owner confirmation of personal photos).
