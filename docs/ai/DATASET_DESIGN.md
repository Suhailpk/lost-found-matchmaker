# Dataset and annotation design

## Capture target

Primary v1 contains around 30 distinct physical staged items and one separate searchable gallery photograph per item. Query photos are additional. Expand to 100–300 gallery photographs with stable IDs and versioned manifests, without changing evaluation partition membership of existing physical items.

| Category | Gallery targets | Similarity challenges |
| --- | ---: | --- |
| Backpacks | 6 | Similar black bags with different zipper colors, sizes and straps |
| Water bottles | 4 | Blue/black, plastic versus steel, cap shape |
| Umbrellas | 4 | Folded versus open, handles, patterns |
| Wallets | 3 | Color, material and stitching; empty, no private contents |
| Headphones | 3 | Shape, earbud versus headband, cable |
| Mobile accessories | 3 | Cable, charger, case, connector type |
| Watches | 2 | Strap color, face shape |
| Books and notebooks | 3 | Cover, size, binding, no personal notes |
| Keys | 2 | Key-ring color and accessories; avoid revealing real usable key cuts |
| **Total** | **30** | |

Personally capture staged possessions with permission. Use only safe, non-identifying photos. For each item take one gallery shot and ideally two independently captured query shots from different angle, distance, background or illumination. Thus about 30 gallery plus 60 independent query photos are proposed. Identical indexed files, simple crops of the same image or synthetic transforms of the gallery are unsuitable as primary image-query examples. Capture visual attributes independently, cover distinguishing details, keep realistic variation, avoid watermark or repeated background as a shortcut.

Supplementary AI-generated/licensed public photographs are allowed only with rights metadata, asset-level source type, provenance and separate reported metrics. Do not use random web images with unclear rights. Do not assume public availability grants reuse. Prefer public-domain/CC0 or suitable attribution license where verified. Review rights to distribute derivatives and comply with attribution, restrictions and notices. No photograph collection or creation in 4.1.

## Folder and naming proposal

Everything below resides under the already ignored `dataset/` directory. Use lower-case IDs, no owner names, contact info or precise real locations. Separate source photos, sanitized gallery inputs and query samples.

```text
dataset/v01/
  originals/
    staged/itm-0001_gallery_01.jpg
    supplementary/
  gallery/
    itm-0001_g01.jpg
  queries/
    calibration/itm-0001_q01.jpg
    heldout/itm-0021_q01.jpg
  manifests/
    items.csv
    images.csv
    queries.csv
  private_ground_truth/
    answers.csv
    split.json
  reports/
    calibration-metrics.json
    heldout-metrics.json
```

Originals and query photos are private, gallery contains reviewed sanitized derivatives. The folder is illustrative. Phase 4.2 uses the initialized [capture workspace and checklist](PHASE_4_2_CAPTURE_GUIDE.md) with raw staged gallery and query files in originals/staged and preliminary capture manifests. Put reusable empty annotation schema templates in `experiments/templates/` during 4.3, never real manifests or photos in Git.

## Field schema

| Manifest | Field | Type and rule |
| --- | --- | --- |
| items | item_id | Unique stable opaque string, one per physical object |
| items | category | Approved taxonomy code or staged mapping |
| items | description_en, description_ml | Reviewed public-safe inventory descriptions, at least one nonempty, both preferred |
| items | visual_attributes | JSON object of observable color, zip color, size class, shape, material, pattern, safe logo and accessories; null for unknown |
| items | location_id | Fictional staged participating location mapped to test UUID |
| items | found_on | ISO calendar date or null, staged only |
| items | public_state | Fixture eligibility, listed/held/reserved/returned, tenant and location flags stored as fixture fields |
| items | dataset_version, partition | Version string, calibration or heldout assigned at physical-item group level |
| images | image_id, item_id | Unique photo ID and existing item link |
| images | role, relative_path | gallery or independent_query; safe relative path confined to dataset |
| images | source_type | staged, generated, licensed_public |
| images | source_reference, creator_alias, capture_condition | Local source reference or licensed public URL, nonidentifying creator, angle/lighting; for generated content record generator/version and provenance without personal prompt data |
| images | license_id, rights_status, attribution | Rights text/reference, approved/unknown/rejected, required attribution, consent/use scope documented separately |
| images | checksum_sha256, width, height, format | Integrity, dimensions and detected format |
| images | dataset_version, partition | Inherit item group partition strictly |
| queries | query_id, mode, language | Unique ID, text/image/combined; en/ml/manglish/mixed or n/a |
| queries | text, query_image_id | Independent text and/or a separate query image |
| queries | location_ids, found_from, found_until, include_unknown_dates | Explicit fixture filters |
| queries | scenario, partition, source_type, dataset_version | Failure class, split, origin and version |
| private answers | query_id, relevant_item_ids, expected_no_match, reason | Independent private ground truth with zero or more eligible acceptable IDs; mark ambiguous separately |

Use CSV with UTF-8 NFC fields and explicit header schema, JSON encode arrays and attributes, enforce unique IDs, valid references, date consistency and partition agreement. Store exact hash of raw and sanitized bytes where available. Verify content using existing JPEG/PNG approach, one frame, at most 8 MiB/12 MP/6,000 px per side, reasonable clean in-focus framing. Recommend at least 640 px longest side and no forced stretching. Strip metadata and remove visible private details before gallery approval. Keep camera conditions varied. Never include people, addresses, serial numbers, payment/ID documents, ownership evidence or real location metadata.

## Annotation and evaluation separation

Ask a second person to write independent descriptions after viewing the physical item or their distinct query photo, with no access to the gallery labels. If only one annotator is available, capture independently and label queries in a separate session before viewing catalog text, disclose weaker independence. Assign physical IDs and near-duplicate groups before splitting. Keep each physical item's gallery and all alternate photos and queries in the same assigned partition. Target 18 calibration and 12 held-out item groups, stratifying category where feasible; adjust counts in manifest for small categories. All gallery partitions may coexist in a single fixed searchable corpus as realistic distractors, but no held-out query text/answer or feedback is used to tune any decision. Report separate primary staged and supplementary runs; hold out new physical groups for future extensions. [Evaluation protocol](EVALUATION_STRATEGY.md).

4.2 acceptance is an inventory/capture manifest with about 30 staged gallery candidates and independent query shots, checksums and permission records. 4.3 validates rights, decode, dedup and partition integrity, review text and independent query ground truth before freezing the dataset version.

> **Phase 4.2/4.3 Update:** `Matchmaker-photos-01.zip` (`6` items / `24` photos) has been imported and sanitized (`5` primary staged items + `1` `pilot_extension` `footwear` item `pilot-sandals-0001` + `6` reserve views), and `17` of `24` licensed external single-view items passed quarantine into `originals/supplementary/` and `sanitized/supplementary/` (`7` quarantined; see [EXTERNAL_DATASET_SOURCES.md](EXTERNAL_DATASET_SOURCES.md) and [DATASET_VALIDATION_REPORT.md](DATASET_VALIDATION_REPORT.md)). Reusable empty templates live in `experiments/templates/`. Primary staged capture remains `5/30` items pending user rights/privacy confirmation (`ready_for_pilot_experimentation = true`, `ready_for_final_evaluation = false`).

> **Phase 4.12 Permission & Integrity Re-verification:** Re-audited `dataset/v01/manifests/owner_review_checklist.csv` (`24` personal photos across `6` items: `15` calibration, `9` heldout; `24/24` unique SHA-256 and `dhash`, `0` EXIF/XMP in sanitized files). All `24` remain `pending` owner rights/privacy confirmation (`0` approved); Phase 4.12 therefore kept all personal photos excluded and separated synthetic transform diagnostics from independent capture accuracy via `check_evaluation_pair_independence()`. See [Phase 4.12 report](PHASE_4_12_IMAGE_TO_IMAGE_MATCHING.md).

> **Phase 4.13 Permission Audit & Provenance Enforcement:** Added mutually exclusive `audit_personal_dataset_permissions()` in [dataset_pipeline.py](../../experiments/dataset_pipeline.py) (`approved=0, pending=24, denied=0, quarantined=0, unreviewed=0, invalid_or_excluded=0` on `dataset/v01`) and strengthened `check_evaluation_pair_independence()` in [image_image.py](../../backend/matching/image_image.py) to require complete verified capture/SHA-256/partition/approval provenance and block direct/indirect derived ancestry while never rejecting genuine independent captures by perceptual hash alone. See [Phase 4.13 report](PHASE_4_13_HYBRID_COMBINED_MATCHING.md).


> **Owner Approval Update (2026-12-21, `TD-039`):** The project owner confirmed rights and authorized local evaluation use of privacy-safe sanitized derivatives for all `24` personal photographs (`15` calibration: `itm-0007` water bottle `4`, `itm-0015` wallet `3`, `itm-0018` earbuds `4`, `pilot-sandals-0001` sandals `4`; `9` held-out: `itm-0011` umbrella `5`, `itm-0024` wristwatch `4`). Held-out isolation is preserved, all `7` quarantined external images remain excluded, and `dataset/` remains uncommitted and gitignored.

> **Phase 4.16 Provenance & Shortfall Verification:** [evaluate_matching.py](../../experiments/evaluate_matching.py) verified all `12` personal `(independent_query, gallery)` pairs (`8` calibration, `4` held-out) pass `check_evaluation_pair_independence()` with unique capture IDs, raw SHA-256s, sanitized SHA-256s, and strict partition matching, while all `7` quarantined external images stay excluded (`ready_for_final_evaluation = false` due to `5/30` primary staged items). See [Phase 4.16 report](PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md).

## Phase 4.18 review

Phase 4.18 reverified TD-039, all 24 local-import original and derivative hashes, approved/quarantined external provenance records, and the v4.16 manifest/split hashes. Personal approval for local evaluation remains valid. 5/30 primary physical objects, 25-object shortfall, and final readiness false. See the [final review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md).
