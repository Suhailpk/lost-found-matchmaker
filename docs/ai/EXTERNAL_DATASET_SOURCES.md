# External Dataset Sources & Provenance (Phase 4.2)

## Accessed Platforms & Methods

1. **Wikimedia Commons (`wikimedia_commons`)**
   - **Access method:** Official MediaWiki Action API (`https://commons.wikimedia.org/w/api.php`, `action=query`, `generator=search`, `prop=imageinfo&iiprop=url|size|mime|extmetadata`).
   - **Authentication:** None required (public read-only API with descriptive `User-Agent`).
   - **Images collected:** `15`
   - **Licenses verified:** `CC BY-SA 4.0` (`10`), `CC BY-SA 3.0` (`4`), `CC BY 3.0` (`1`), `CC BY-SA 2.0` (`1`) — *(note: 15 total across Wikimedia Commons)*

2. **Openverse (`openverse`)**
   - **Access method:** Official Openverse REST API (`https://api.openverse.org/v1/images/`, `license_type=commercial,modification`).
   - **Authentication:** None required for search/metadata.
   - **Images collected:** `9`
   - **Licenses verified:** `CC0 1.0` (`6`), `CC BY 2.0` (`2`), `CC BY-SA 4.0` / `CC BY` (`1` included in counts above)

## Collection & Validation Summary

- **Total external images downloaded:** `24` (distinct `ext-itm-0001`..`ext-itm-0024`), stored in `dataset/v01/originals/external/<platform>/` with sanitized JPEG derivatives in `dataset/v01/originals/supplementary/<category>/`.
- **Provenance manifest:** `dataset/v01/manifests/external_manifest.csv` (ignored by Git) records `image_id`, `physical_item_id`, `category`, `source_platform`, `original_source_url`, `direct_image_url`, `creator_or_copyright_holder`, `license`, `license_reference_url`, `attribution_requirements`, `download_date`, `image_checksum`, `derived_checksum`, dimensions, `dhash`, `image_role`, `source_type`, `same_item_identity_verification_status`, and `evaluation_suitability`.
- **Rejected / failed during collection:** `3` rejected (size/corrupt/decode checks), `13` failed HTTP/network fetches across both runs, `0` duplicates.
- **Category coverage (24 external items):** `backpacks` (4), `water_bottles` (2), `umbrellas` (2), `wallets` (2), `headphones` (2), `wireless_earbuds` (2), `mobile_chargers` (2), `power_banks` (2), `watches` (2), `books` (2), `keys` (2). (`notebooks` and external `footwear` yielded 0 valid downloads; `footwear` is represented by 4 reserve personal photos of brown wedge sandals.)

## Evaluation & Licensing Limitations

- All 24 external images are single-view photographs (`single_view_unverified_same_item`) and are marked **`text_to_image_and_distractor_only`**. They do **not** provide independent same-item query views for image-to-image evaluation.
- Attribution is required for `CC BY` and `CC BY-SA` assets if redistributed or displayed publicly; `CC BY-SA` derivatives carry share-alike terms.
- Primary 30-item staged evaluation (`dataset/v01/manifests/capture_plan.csv`) remains separate and incomplete (`5/30` items populated locally, `pending` user rights/privacy confirmation).
