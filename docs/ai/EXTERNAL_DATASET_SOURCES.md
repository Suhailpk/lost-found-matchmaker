# External Dataset Sources & Provenance (Phase 4.2)

## Accessed Platforms & Methods

1. **Wikimedia Commons (`wikimedia_commons`)**
   - **Access method:** Official MediaWiki Action API (`https://commons.wikimedia.org/w/api.php`, `action=query`, `generator=search`, `prop=imageinfo&iiprop=url|size|mime|extmetadata`).
   - **Authentication:** None required (public read-only API with descriptive `User-Agent`).
   - **Images collected:** `15` (`11` approved for pilot, `4` quarantined after Phase 4.3 audit)
   - **Verified live licences (`15` total):** `CC BY-SA 4.0` (`8`), `CC BY-SA 3.0` (`4`), `CC BY 2.0` (`1`), `CC BY-SA 2.0` (`1`), `CC BY 3.0` (`1`) — *(corrected from Phase 4.2 summary which miscounted 16 by mixing Openverse CC BY-SA 4.0 entries).*

2. **Openverse (`openverse`)**
   - **Access method:** Official Openverse REST API (`https://api.openverse.org/v1/images/`, `license_type=commercial,modification`).
   - **Authentication:** None required for search/metadata.
   - **Images collected:** `9` (`6` approved for pilot, `3` quarantined after Phase 4.3 audit)
   - **Verified licences (`9` total):** `CC0 1.0` (`6`, normalized from `CC0 1.0 1.0`), `CC BY-SA 4.0` (`2`), `CC BY 2.0` (`1`)

## Phase 4.3 Quarantine & Validation Audit

After visual and provenance review of all `24` external images:
- **Approved for pilot text-to-image & distractor use (`17`):** `ext-0001`, `ext-0002`, `ext-0007`, `ext-0008`, `ext-0009`, `ext-0010`, `ext-0011`, `ext-0012`, `ext-0013`, `ext-0014`, `ext-0016`, `ext-0017`, `ext-0019`, `ext-0020`, `ext-0021`, `ext-0023`, `ext-0024`.
- **Quarantined (`7`, moved to `dataset/v01/originals/quarantine/`):**
  - `ext-0003`: Near-duplicate of `ext-0002` (same backpack in metro).
  - `ext-0004`: Cluttered multi-item travel flat-lay showing a passport cover.
  - `ext-0005`: Outdoor wire sculpture filled with crushed bottles (irrelevant subject).
  - `ext-0006`: Identifiable human face drinking from a bottle (privacy risk).
  - `ext-0015`: Embedded promotional URL watermark banner.
  - `ext-0018`: Portrait of a person (human face, irrelevant to watches).
  - `ext-0022`: Archaeological museum artifact (not house keys).

## Collection & Validation Summary

- **Total external images downloaded:** `24` (distinct `ext-itm-0001`..`ext-itm-0024`), stored in `dataset/v01/originals/external/<platform>/` with sanitized JPEG derivatives in `dataset/v01/originals/supplementary/<category>/`.
- **Provenance manifest:** `dataset/v01/manifests/external_manifest.csv` (ignored by Git) records `image_id`, `physical_item_id`, `category`, `source_platform`, `original_source_url`, `direct_image_url`, `creator_or_copyright_holder`, `license`, `license_reference_url`, `attribution_requirements`, `download_date`, `image_checksum`, `derived_checksum`, dimensions, `dhash`, `image_role`, `source_type`, `same_item_identity_verification_status`, and `evaluation_suitability`.
- **Rejected / failed during collection:** `3` rejected (size/corrupt/decode checks), `13` failed HTTP/network fetches across both runs, `0` duplicates.
- **Category coverage (24 external items):** `backpacks` (4), `water_bottles` (2), `umbrellas` (2), `wallets` (2), `headphones` (2), `wireless_earbuds` (2), `mobile_chargers` (2), `power_banks` (2), `watches` (2), `books` (2), `keys` (2). (`notebooks` and external `footwear` yielded 0 valid downloads; `footwear` is represented by 4 reserve personal photos of brown wedge sandals.)

## Evaluation & Licensing Limitations

- All 24 external images are single-view photographs (`single_view_unverified_same_item`) and are marked **`text_to_image_and_distractor_only`**. They do **not** provide independent same-item query views for image-to-image evaluation.
- Attribution is required for `CC BY` and `CC BY-SA` assets if redistributed or displayed publicly; `CC BY-SA` derivatives carry share-alike terms.
- Primary 30-item staged evaluation (`dataset/v01/manifests/capture_plan.csv`) remains separate and incomplete (`5/30` items populated locally, `pending` user rights/privacy confirmation).
