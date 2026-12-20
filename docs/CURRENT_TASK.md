# Current task

**Phase 4.2 — Local ZIP imported (`24` photos / `6` items) and external licensed collection complete (`24` items); user privacy/rights review & remaining staged capture pending.**

- [Phase 4.2 capture guide](ai/PHASE_4_2_CAPTURE_GUIDE.md)
- [External dataset sources](ai/EXTERNAL_DATASET_SOURCES.md)
- [Dataset design](ai/DATASET_DESIGN.md)

## Status Summary

- Imported `~/Downloads/Matchmaker-photos-01.zip` (`24` WebP photos -> `14` staged PNGs across `5` items + `10` reserve PNGs including `4` brown wedge sandals) via `experiments/import_local_zip.py`.
- Collected `24` licensed external images (`15` Wikimedia Commons, `9` Openverse) via `experiments/collect_external_dataset.py` into `dataset/v01/originals/external/` and `originals/supplementary/`.
- All `10` unit tests in `experiments/` pass. Total `dataset/v01` disk usage is `76 MB`.
- **Remaining before Phase 4.3:** User confirmation of `rights_status` / `privacy_reviewed` / `independent_capture` in `dataset/v01/manifests/capture_plan.csv`, plus decision on remaining primary staged items (`25/30` staged slots still empty).
