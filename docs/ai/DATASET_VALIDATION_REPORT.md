# Phase 4.3 — Dataset Validation Report

**Dataset Version:** `v01` (Pilot Collection — Not Frozen for Final Evaluation)  
**Validation Status:** `validated = true`, `ready_for_pilot_experimentation = true`, `ready_for_final_evaluation = false`  
**Total Dataset Storage:** `88 MB` (originals, sanitized derivatives, quarantine, and manifests)

## Readiness Flags

| Flag | Status | Notes |
| --- | --- | --- |
| `imported` | `true` | 48 source images reconciled (`24` personal + `24` external) |
| `annotated` | `true` | All `23` active items have NFC English & Malayalam descriptions (`0` missing) |
| `privacy_review_pending` | `true` | `24` personal photos remain `pending` owner confirmation |
| `validated` | `true` | `0` validation errors, `0` warnings across all 15 integrity/leakage checks |
| `ready_for_pilot_experimentation` | `true` | Pilot calibration/heldout experiments can run cleanly |
| `ready_for_final_evaluation` | `false` | Blocked until primary 30-item staged capture & owner confirmations complete |

## Reconciled Counts

- **Total distinct active physical items:** `23`
  - `primary_staged`: `5` (`itm-0007`, `itm-0011`, `itm-0015`, `itm-0018`, `itm-0024`)
  - `pilot_extension`: `1` (`pilot-sandals-0001` — brown wedge sandals, `footwear`)
  - `licensed_external`: `17` (`ext-itm-0001`, `0002`, `0007`–`0014`, `0016`, `0017`, `0019`–`0021`, `0023`, `0024`)
- **Total image records:** `48`
  - Active personal images: `18` (`6` gallery + `12` independent queries)
  - Personal reserve images: `6` (extra viewpoints for bottle, umbrella, earbuds, watch)
  - Approved external single-view images: `17` (`text_to_image_and_distractor_only`)
  - Quarantined external images: `7` (near-duplicate `ext-0003`, cluttered flatlay+passport `ext-0004`, bottle sculpture `ext-0005`, human face `ext-0006`, watermark banner `ext-0015`, human portrait `ext-0018`, museum artifact `ext-0022`)
- **Pilot Partition (`seed=20261220`):**
  - `calibration`: `14` items, `21` queries
  - `heldout`: `9` items, `14` queries
- **Evaluation Query Matrix (`35` queries):**
  - Modalities: `26` text, `6` image-only, `3` combined image+text
  - Languages: `17` English, `6` Malayalam (NFC), `3` Manglish, `3` mixed, `6` n/a

## Category Distribution & Gaps

| Category | Active Items | Notes & Recommendations |
| --- | ---: | --- |
| `umbrellas` | 3 | `1` personal multi-view + `2` external |
| `wallets` | 3 | `1` personal multi-view + `2` external |
| `headphones` | 3 | `1` personal multi-view (earbuds) + `2` external over-ear |
| `backpacks` | 2 | External only (`0` personal multi-view — **recommend staged capture**) |
| `wireless_earbuds` | 2 | External only (`ext-0014` is multi-item desk shot) |
| `power_banks` | 2 | External only (`Romoss` white vs silver bar) |
| `watches` | 2 | `1` personal multi-view + `1` external |
| `books` | 2 | External only (`0` `notebooks` — **recommend 2–3 staged notebooks**) |
| `water_bottles` | 1 | Personal only after quarantining `ext-0005`/`ext-0006` (**recommend 2–3 more**) |
| `mobile_chargers` | 1 | External solar charger (`ext-0015` quarantined for watermark) |
| `keys` | 1 | External keychain (`ext-0022` quarantined as museum artifact) |
| `footwear` | 1 | Personal `pilot_extension` (`4` photos of brown wedge sandals) |
| `notebooks` | 0 | **Gap: 0 items** — target 2–3 clean notebook captures |

## Remaining Manual Confirmations

- Owner review of the `24` personal photographs in `dataset/v01/manifests/owner_review_checklist.csv` (`ownership_confirmed`, `privacy_reviewed`, `no_pii_or_banking_confirmed`, `independent_capture_confirmed`, `rights_status`).
- Confirm `capture_plan.csv` entries for the `14` staged slots (`itm-0007`, `0011`, `0015`, `0018`, `0024`) if proceeding toward the 30-item staged baseline.
