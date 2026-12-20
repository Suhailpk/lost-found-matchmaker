# Current task

**Phase 4.3 — Partially completed with pilot annotation, sanitization, and validation infrastructure ready; owner privacy/rights confirmation pending.**

- [Phase 4.3 annotation guide](ai/PHASE_4_3_ANNOTATION_GUIDE.md)
- [Dataset validation report](ai/DATASET_VALIDATION_REPORT.md)
- [Learning guide](learning/PHASE_4_3_EXPLANATION.md)
- [External dataset sources](ai/EXTERNAL_DATASET_SOURCES.md)

## Status Summary

- Reconciled all `48` collected images (`24` personal + `24` external) and quarantined `7` unsuitable external files (`17` approved external + `6` personal items = `23` active pilot items).
- Generated EXIF-free aspect-preserving RGB derivatives (`dataset/v01/sanitized/`), reusable empty templates (`experiments/templates/`), bilingual NFC annotations (`23` items, `35` evaluation queries), and deterministic pilot splits (`14` calibration / `9` heldout, `seed=20261220`).
- Validation passes with `0` errors (`ready_for_pilot_experimentation = true`, `ready_for_final_evaluation = false`). All `15` unit tests in `experiments/` pass.
- **Pending manual confirmations:** Owner review of the `24` personal photos in `dataset/v01/manifests/owner_review_checklist.csv` (`privacy_reviewed`, `rights_status`, `independent_capture_confirmed`), plus decision on whether to proceed to Phase 4.4 with the validated pilot dataset or capture the remaining `25` primary staged items.
