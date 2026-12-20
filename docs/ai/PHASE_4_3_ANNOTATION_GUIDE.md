# Phase 4.3 — Dataset Annotation, Sanitization & Validation Guide

## Reusable Schema Templates

Empty UTF-8 CSV header templates live in `experiments/templates/` (safe in Git):

- `items.template.csv` — Item attributes, English & Malayalam NFC descriptions, cohort, and partition.
- `images.template.csv` — Raw & sanitized paths, roles, dimensions, checksums, dHashes, licences, privacy/quarantine status.
- `queries.template.csv` — Evaluation queries across English, Malayalam, Manglish, mixed-language, image-only, and combined modalities.
- `answers.template.csv` — Private ground-truth answer key (stored separately under `dataset/v01/private_ground_truth/`).
- `owner_review_checklist.template.csv` — Human confirmation checklist for ownership, privacy, banking/ID absence, and independent capture.

## Executable Commands (Safe & Repeatable)

Run from the repository root using `.venv/bin/python`:

```bash
# 1. Validate external licences & move quarantined images out of supplementary/
.venv/bin/python experiments/dataset_pipeline.py quarantine

# 2. Initialize/update annotation CSVs & sanitized RGB derivatives (preserves human edits)
.venv/bin/python experiments/dataset_pipeline.py init-annotations

# 3. Assign deterministic item-grouped calibration/heldout partitions (seed 20261220)
.venv/bin/python experiments/dataset_pipeline.py partition

# 4. Run all 15 dataset validation checks & export reports/dataset_validation_report.json
.venv/bin/python experiments/dataset_pipeline.py validate

# Or run the full pipeline in one step:
.venv/bin/python experiments/dataset_pipeline.py all
```

## Owner Confirmation Checklist (`dataset/v01/manifests/owner_review_checklist.csv`)

Before freezing a final evaluation dataset, review the 24 personal photographs in `owner_review_checklist.csv` (and `capture_plan.csv` for the 14 staged slots) and update `pending` fields manually:

1. `ownership_confirmed`: `yes` if you own or have explicit consent to use the photographed item.
2. `privacy_reviewed`: `yes` after verifying no faces, addresses, serial numbers, or reflections appear.
3. `no_pii_or_banking_confirmed`: `yes` after confirming no IDs, cards, or private notes are visible.
4. `independent_capture_confirmed`: `yes` for genuinely separate query shots (`n/a` for gallery/reserve).
5. `rights_status`: `approved` once confirmed.
