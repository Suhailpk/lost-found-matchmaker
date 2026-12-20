"""Phase 4.3 dataset reconciliation, quarantine, annotation, partitioning, and validation."""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments import preprocess_images as prep

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "dataset" / "v01"
DEFAULT_SEED = 20261220

APPROVED_CATEGORIES = {
    "backpacks",
    "water_bottles",
    "umbrellas",
    "wallets",
    "headphones",
    "wireless_earbuds",
    "mobile_chargers",
    "power_banks",
    "mobile_accessories",
    "watches",
    "books",
    "notebooks",
    "books_and_notebooks",
    "keys",
    "footwear",
}

ITEM_FIELDS = (
    "item_id",
    "category",
    "primary_colour",
    "secondary_colour",
    "shape",
    "material",
    "brand",
    "pattern",
    "public_visual_features",
    "description_en",
    "description_ml",
    "staged_location",
    "staged_discovery_date",
    "dataset_version",
    "source_cohort",
    "partition",
)

IMAGE_FIELDS = (
    "image_id",
    "item_id",
    "relative_path",
    "sanitized_relative_path",
    "role",
    "view_angle",
    "width",
    "height",
    "format",
    "source_type",
    "license_status",
    "license_id",
    "attribution",
    "checksum_sha256",
    "dhash",
    "privacy_reviewed",
    "rights_status",
    "quarantine_status",
    "evaluation_suitability",
    "dataset_version",
    "partition",
)

QUERY_FIELDS = (
    "query_id",
    "query_modality",
    "language",
    "search_description",
    "query_image_id",
    "selected_location",
    "selected_date_from",
    "selected_date_until",
    "include_unknown_dates",
    "query_classification",
    "scenario",
    "partition",
    "source_cohort",
    "dataset_version",
)

ANSWER_FIELDS = (
    "query_id",
    "expected_item_ids",
    "expected_no_match",
    "ground_truth_source_cohort",
    "evaluation_notes",
)

CHECKLIST_FIELDS = (
    "item_id",
    "image_id",
    "category",
    "proposed_role",
    "relative_path",
    "ownership_confirmed",
    "privacy_reviewed",
    "no_pii_or_banking_confirmed",
    "independent_capture_confirmed",
    "rights_status",
    "reviewer_notes",
)

DEFAULT_EXTERNAL_QUARANTINES = {
    "ext-0003": "near_duplicate_of_ext-0002",
    "ext-0004": "cluttered_multi_object_flatlay_with_passport",
    "ext-0005": "irrelevant_bottle_sculpture_not_lost_item",
    "ext-0006": "identifiable_human_face_privacy_risk",
    "ext-0015": "embedded_promotional_url_banner",
    "ext-0018": "human_portrait_irrelevant_to_watch_category",
    "ext-0022": "archaeological_museum_artifact_not_keys",
}


def _atomic_write_csv(path: Path, fieldnames: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        prefix=f"{path.stem}_",
        suffix=".tmp",
        delete=False,
    ) as handle:
        tmp = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in fieldnames})
            handle.flush()
            tmp.replace(path)
        finally:
            if tmp.exists():
                tmp.unlink()


def _read_csv_if_exists(path: Path, expected_fields: tuple[str, ...] | None = None) -> list[dict]:
    if not path.is_file():
        return []
    if path.is_symlink():
        raise ValueError(f"Symlink CSV is not allowed: {path}")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 in {path.name}") from exc
    reader = csv.DictReader(text.splitlines())
    if expected_fields and tuple(reader.fieldnames or ()) != expected_fields:
        raise ValueError(f"Unexpected CSV header in {path.name}")
    rows = list(reader)
    for row in rows:
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"Malformed CSV row in {path.name}")
    return rows


def _safe_resolve_under(root: Path, rel_path: str) -> Path:
    if not rel_path or rel_path.startswith("/") or ".." in Path(rel_path).parts:
        raise ValueError(f"Unsafe relative path: {rel_path}")
    candidate = root / rel_path
    if candidate.is_symlink():
        raise ValueError(f"Symlink path not allowed: {rel_path}")
    resolved_root = root.resolve()
    resolved = candidate.resolve()
    if resolved != resolved_root and not str(resolved).startswith(str(resolved_root) + "/"):
        raise ValueError(f"Path escapes dataset root: {rel_path}")
    return candidate


def _normalize_license_label(label: str) -> str:
    cleaned = (label or "").strip()
    if cleaned == "CC0 1.0 1.0":
        return "CC0 1.0"
    return cleaned


def apply_external_quarantine(
    root: Path = DEFAULT_ROOT,
    quarantine_reasons: dict[str, str] | None = None,
) -> dict:
    """Normalize license labels, validate required provenance, and quarantine flagged images."""
    manifest_path = root / "manifests" / "external_manifest.csv"
    rows = _read_csv_if_exists(manifest_path)
    if not rows:
        return {"total": 0, "approved_pilot": 0, "quarantined": 0}

    reasons_map = dict(DEFAULT_EXTERNAL_QUARANTINES)
    if quarantine_reasons is not None:
        reasons_map = dict(quarantine_reasons)

    quarantine_dir = root / "originals" / "quarantine"
    quarantine_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    extra_fields = ("quarantine_status", "quarantine_reason")
    base_fields = tuple(rows[0].keys())
    out_fields = base_fields + tuple(f for f in extra_fields if f not in base_fields)

    approved_count = 0
    quarantined_count = 0
    for row in rows:
        row["license"] = _normalize_license_label(row.get("license", ""))
        image_id = row["image_id"]
        category = row["category"]
        supp_path = root / "originals" / "supplementary" / category / f"{image_id}.jpg"
        q_path = quarantine_dir / f"{image_id}.jpg"

        missing_prov = not (
            row.get("license", "").strip()
            and row.get("license_reference_url", "").strip()
            and row.get("original_source_url", "").strip()
            and row.get("creator_or_copyright_holder", "").strip()
        )
        reason = reasons_map.get(image_id, "")
        if missing_prov and not reason:
            reason = "missing_provenance_or_license"

        if reason:
            row["quarantine_status"] = "quarantined"
            row["quarantine_reason"] = reason
            row["evaluation_suitability"] = "quarantined_excluded"
            if supp_path.is_file() and not q_path.exists():
                shutil.move(str(supp_path), str(q_path))
            quarantined_count += 1
        else:
            row["quarantine_status"] = "approved_pilot"
            row["quarantine_reason"] = ""
            approved_count += 1

    _atomic_write_csv(manifest_path, out_fields, rows)
    return {"total": len(rows), "approved_pilot": approved_count, "quarantined": quarantined_count}


def init_annotations(root: Path = DEFAULT_ROOT) -> dict:
    """Initialize/update annotation CSVs and sanitized derivatives while preserving edits."""
    local_rows = _read_csv_if_exists(root / "manifests" / "local_import_manifest.csv")
    ext_rows = _read_csv_if_exists(root / "manifests" / "external_manifest.csv")

    items_path = root / "manifests" / "items.csv"
    images_path = root / "manifests" / "images.csv"
    checklist_path = root / "manifests" / "owner_review_checklist.csv"
    queries_path = root / "manifests" / "queries.csv"
    answers_path = root / "private_ground_truth" / "answers.csv"

    existing_items = {r["item_id"]: r for r in _read_csv_if_exists(items_path, ITEM_FIELDS)}
    existing_images = {r["image_id"]: r for r in _read_csv_if_exists(images_path, IMAGE_FIELDS)}
    existing_checklist = {r["image_id"]: r for r in _read_csv_if_exists(checklist_path, CHECKLIST_FIELDS)}
    existing_queries = _read_csv_if_exists(queries_path, QUERY_FIELDS)
    existing_answers = _read_csv_if_exists(answers_path, ANSWER_FIELDS)

    dataset_version = root.name
    items_by_id: dict[str, dict] = dict(existing_items)
    images_by_id: dict[str, dict] = dict(existing_images)
    checklist_by_id: dict[str, dict] = dict(existing_checklist)

    sandals_idx = 0
    for row in local_rows:
        if row.get("import_status") == "excluded_privacy_or_policy":
            continue
        rel = row["derived_relative_path"]
        src_file = _safe_resolve_under(root, rel)
        zip_item = row["zip_item"]
        raw_role = row["role"]

        if zip_item == "sandals":
            item_id = "pilot-sandals-0001"
            category = "footwear"
            source_cohort = "pilot_extension"
            role = "gallery" if sandals_idx == 0 else "independent_query"
            image_id = f"{item_id}_gallery_01" if sandals_idx == 0 else f"{item_id}_query_{sandals_idx:02d}"
            sandals_idx += 1
            sanitized_rel = f"sanitized/{'gallery' if role == 'gallery' else 'queries'}/{image_id}.jpg"
        elif raw_role == "reserve":
            item_id = row["item_id"]
            category = row["category"]
            source_cohort = "primary_staged_reserve"
            role = "reserve"
            image_id = row["image_id"]
            sanitized_rel = f"sanitized/reserve/{image_id}.jpg"
        else:
            item_id = row["item_id"]
            category = row["category"]
            source_cohort = "primary_staged"
            role = raw_role
            image_id = row["image_id"]
            subdir = "gallery" if role == "gallery" else "queries"
            sanitized_rel = f"sanitized/{subdir}/{image_id}.jpg"

        sanitized_file = _safe_resolve_under(root, sanitized_rel)
        san_meta = prep.sanitize_image(src_file, sanitized_file, output_format="JPEG")

        if item_id not in items_by_id and role != "reserve":
            items_by_id[item_id] = {
                "item_id": item_id,
                "category": category,
                "primary_colour": "",
                "secondary_colour": "",
                "shape": "",
                "material": "",
                "brand": "",
                "pattern": "",
                "public_visual_features": "",
                "description_en": "",
                "description_ml": "",
                "staged_location": "",
                "staged_discovery_date": "",
                "dataset_version": dataset_version,
                "source_cohort": source_cohort,
                "partition": "",
            }

        prev_img = images_by_id.get(image_id, {})
        images_by_id[image_id] = {
            "image_id": image_id,
            "item_id": item_id,
            "relative_path": rel,
            "sanitized_relative_path": sanitized_rel,
            "role": prev_img.get("role") or role,
            "view_angle": prev_img.get("view_angle", ""),
            "width": str(san_meta["width"]),
            "height": str(san_meta["height"]),
            "format": san_meta["format"],
            "source_type": "staged",
            "license_status": prev_img.get("license_status") or row.get("rights_status", "pending"),
            "license_id": prev_img.get("license_id") or "own_capture_pending",
            "attribution": prev_img.get("attribution", ""),
            "checksum_sha256": san_meta["checksum_sha256"],
            "dhash": san_meta["dhash"],
            "privacy_reviewed": prev_img.get("privacy_reviewed") or row.get("privacy_reviewed", "pending"),
            "rights_status": prev_img.get("rights_status") or row.get("rights_status", "pending"),
            "quarantine_status": prev_img.get("quarantine_status") or "active",
            "evaluation_suitability": prev_img.get("evaluation_suitability") or (
                "reserve_only" if role == "reserve" else "text_and_image_to_image"
            ),
            "dataset_version": dataset_version,
            "partition": prev_img.get("partition", ""),
        }

        prev_chk = checklist_by_id.get(image_id, {})
        checklist_by_id[image_id] = {
            "item_id": item_id,
            "image_id": image_id,
            "category": category,
            "proposed_role": role,
            "relative_path": rel,
            "ownership_confirmed": prev_chk.get("ownership_confirmed") or "pending",
            "privacy_reviewed": prev_chk.get("privacy_reviewed") or "pending",
            "no_pii_or_banking_confirmed": prev_chk.get("no_pii_or_banking_confirmed") or "pending",
            "independent_capture_confirmed": prev_chk.get("independent_capture_confirmed") or (
                "n/a" if role in {"gallery", "reserve"} else "pending"
            ),
            "rights_status": prev_chk.get("rights_status") or "pending",
            "reviewer_notes": prev_chk.get("reviewer_notes", ""),
        }

    for row in ext_rows:
        image_id = row["image_id"]
        category = row["category"]
        q_status = row.get("quarantine_status", "approved_pilot")
        if q_status == "quarantined":
            # Ensure stale quarantined rows do not remain in active items.csv
            ext_item = row.get("physical_item_id", "")
            if ext_item and ext_item in items_by_id and not any(
                img["item_id"] == ext_item and img["quarantine_status"] != "quarantined"
                for img in images_by_id.values()
                if img["image_id"] != image_id
            ):
                items_by_id.pop(ext_item, None)
            rel = f"originals/quarantine/{image_id}.jpg"
            sanitized_rel = ""
            width = row.get("width", "")
            height = row.get("height", "")
            fmt = row.get("format", "JPEG")
            checksum = row.get("derived_checksum", row.get("image_checksum", ""))
            dhash = row.get("dhash", "")
        else:
            rel = f"originals/supplementary/{category}/{image_id}.jpg"
            src_file = _safe_resolve_under(root, rel)
            sanitized_rel = f"sanitized/supplementary/{category}/{image_id}.jpg"
            sanitized_file = _safe_resolve_under(root, sanitized_rel)
            san_meta = prep.sanitize_image(src_file, sanitized_file, output_format="JPEG")
            width = str(san_meta["width"])
            height = str(san_meta["height"])
            fmt = san_meta["format"]
            checksum = san_meta["checksum_sha256"]
            dhash = san_meta["dhash"]

        item_id = row.get("physical_item_id") or f"distractor-{image_id}"
        if q_status != "quarantined" and item_id not in items_by_id:
            items_by_id[item_id] = {
                "item_id": item_id,
                "category": category,
                "primary_colour": "",
                "secondary_colour": "",
                "shape": "",
                "material": "",
                "brand": "",
                "pattern": "",
                "public_visual_features": "",
                "description_en": "",
                "description_ml": "",
                "staged_location": "",
                "staged_discovery_date": "",
                "dataset_version": dataset_version,
                "source_cohort": "licensed_external",
                "partition": "",
            }

        prev_img = images_by_id.get(image_id, {})
        images_by_id[image_id] = {
            "image_id": image_id,
            "item_id": item_id,
            "relative_path": rel,
            "sanitized_relative_path": sanitized_rel,
            "role": "quarantined" if q_status == "quarantined" else row.get("image_role", "supplementary_gallery"),
            "view_angle": prev_img.get("view_angle", ""),
            "width": width,
            "height": height,
            "format": fmt,
            "source_type": "licensed_public",
            "license_status": "quarantined" if q_status == "quarantined" else "approved",
            "license_id": _normalize_license_label(row.get("license", "")),
            "attribution": row.get("attribution_requirements", ""),
            "checksum_sha256": checksum,
            "dhash": dhash,
            "privacy_reviewed": "no" if q_status == "quarantined" else (prev_img.get("privacy_reviewed") or "yes"),
            "rights_status": "rejected" if q_status == "quarantined" else "approved",
            "quarantine_status": q_status,
            "evaluation_suitability": "quarantined_excluded" if q_status == "quarantined" else "text_to_image_and_distractor_only",
            "dataset_version": dataset_version,
            "partition": prev_img.get("partition", ""),
        }

    ordered_items = sorted(items_by_id.values(), key=lambda r: r["item_id"])
    ordered_images = sorted(images_by_id.values(), key=lambda r: r["image_id"])
    ordered_checklist = sorted(checklist_by_id.values(), key=lambda r: r["image_id"])

    _atomic_write_csv(items_path, ITEM_FIELDS, ordered_items)
    _atomic_write_csv(images_path, IMAGE_FIELDS, ordered_images)
    _atomic_write_csv(checklist_path, CHECKLIST_FIELDS, ordered_checklist)
    if not queries_path.exists():
        _atomic_write_csv(queries_path, QUERY_FIELDS, existing_queries)
    if not answers_path.exists():
        _atomic_write_csv(answers_path, ANSWER_FIELDS, existing_answers)

    return {
        "items": len(ordered_items),
        "images": len(ordered_images),
        "checklist": len(ordered_checklist),
    }


def assign_partitions(root: Path = DEFAULT_ROOT, seed: int = DEFAULT_SEED) -> dict:
    """Deterministically partition physical items into calibration (~60%) and heldout (~40%)."""
    items_path = root / "manifests" / "items.csv"
    images_path = root / "manifests" / "images.csv"
    queries_path = root / "manifests" / "queries.csv"
    answers_path = root / "private_ground_truth" / "answers.csv"
    split_path = root / "private_ground_truth" / "split.json"

    items = _read_csv_if_exists(items_path, ITEM_FIELDS)
    images = _read_csv_if_exists(images_path, IMAGE_FIELDS)
    queries = _read_csv_if_exists(queries_path, QUERY_FIELDS)
    answers = {r["query_id"]: r for r in _read_csv_if_exists(answers_path, ANSWER_FIELDS)}

    rng = random.Random(seed)
    by_cohort: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        by_cohort[item["source_cohort"]].append(item)

    item_partition: dict[str, str] = {}
    for cohort, group in sorted(by_cohort.items()):
        sorted_group = sorted(group, key=lambda r: r["item_id"])
        rng.shuffle(sorted_group)
        cal_count = max(1, round(len(sorted_group) * 0.6)) if len(sorted_group) > 1 else 1
        for idx, item in enumerate(sorted_group):
            part = "calibration" if idx < cal_count else "heldout"
            item["partition"] = part
            item_partition[item["item_id"]] = part

    for img in images:
        if img["quarantine_status"] == "quarantined":
            img["partition"] = "excluded"
        else:
            img["partition"] = item_partition.get(img["item_id"], "")

    img_item_map = {img["image_id"]: img["item_id"] for img in images}
    for q in queries:
        ans = answers.get(q["query_id"], {})
        exp_ids = [x.strip() for x in ans.get("expected_item_ids", "").split(";") if x.strip()]
        if exp_ids and exp_ids[0] in item_partition:
            q["partition"] = item_partition[exp_ids[0]]
        elif q["query_image_id"] and img_item_map.get(q["query_image_id"]) in item_partition:
            q["partition"] = item_partition[img_item_map[q["query_image_id"]]]
        elif not q["partition"]:
            q["partition"] = "calibration"

    _atomic_write_csv(items_path, ITEM_FIELDS, items)
    _atomic_write_csv(images_path, IMAGE_FIELDS, images)
    if queries:
        _atomic_write_csv(queries_path, QUERY_FIELDS, queries)

    split_meta = {
        "dataset_version": root.name,
        "seed": seed,
        "pilot_only": True,
        "frozen_for_final_evaluation": False,
        "item_partitions": item_partition,
        "counts": dict(Counter(item_partition.values())),
    }
    split_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    split_path.write_text(json.dumps(split_meta, indent=2, sort_keys=True), encoding="utf-8")
    return split_meta


def validate_dataset(root: Path = DEFAULT_ROOT) -> dict:
    """Validate manifests, images, Unicode, licenses, privacy status, and split leakage."""
    errors: list[str] = []
    warnings_list: list[str] = []

    items = _read_csv_if_exists(root / "manifests" / "items.csv", ITEM_FIELDS)
    images = _read_csv_if_exists(root / "manifests" / "images.csv", IMAGE_FIELDS)
    queries = _read_csv_if_exists(root / "manifests" / "queries.csv", QUERY_FIELDS)
    answers = _read_csv_if_exists(root / "private_ground_truth" / "answers.csv", ANSWER_FIELDS)
    checklist = _read_csv_if_exists(root / "manifests" / "owner_review_checklist.csv", CHECKLIST_FIELDS)

    item_ids: set[str] = set()
    items_by_id: dict[str, dict] = {}
    for item in items:
        iid = item["item_id"]
        if not iid or iid in item_ids:
            errors.append(f"duplicate_or_missing_item_id:{iid}")
        item_ids.add(iid)
        items_by_id[iid] = item
        if item["category"] not in APPROVED_CATEGORIES:
            errors.append(f"invalid_category:{iid}:{item['category']}")
        if not item["description_en"].strip() or not item["description_ml"].strip():
            errors.append(f"missing_bilingual_description:{iid}")
        if not unicodedata.is_normalized("NFC", item["description_ml"]):
            errors.append(f"non_nfc_malayalam:{iid}")
        if not item["primary_colour"].strip() or not item["shape"].strip():
            errors.append(f"missing_visual_attributes:{iid}")

    image_ids: set[str] = set()
    images_by_id: dict[str, dict] = {}
    gallery_hashes: dict[str, str] = {}
    active_hashes: dict[str, str] = {}
    active_dhashes: list[tuple[str, str, str]] = []
    item_image_partitions: dict[str, set[str]] = defaultdict(set)

    for img in images:
        img_id = img["image_id"]
        if not img_id or img_id in image_ids:
            errors.append(f"duplicate_or_missing_image_id:{img_id}")
        image_ids.add(img_id)
        images_by_id[img_id] = img

        if img["quarantine_status"] == "quarantined":
            continue

        if img["role"] != "reserve" and img["item_id"] not in items_by_id:
            errors.append(f"image_references_unknown_item:{img_id}:{img['item_id']}")

        # Check path safety & image decode
        for path_col in ("relative_path", "sanitized_relative_path"):
            rel = img.get(path_col, "")
            if not rel:
                errors.append(f"missing_{path_col}:{img_id}")
                continue
            try:
                resolved = _safe_resolve_under(root, rel)
                info = prep.inspect_and_validate_image(resolved)
                if path_col == "sanitized_relative_path":
                    if info["has_metadata"]:
                        errors.append(f"metadata_present_in_sanitized:{img_id}")
                    if img["checksum_sha256"] and info["checksum_sha256"] != img["checksum_sha256"]:
                        errors.append(f"checksum_mismatch:{img_id}")
            except ValueError as exc:
                errors.append(f"invalid_image_file:{img_id}:{path_col}:{exc}")

        # Duplicate & near-duplicate checks across distinct item IDs
        sha = img["checksum_sha256"]
        if sha in active_hashes:
            errors.append(f"exact_duplicate_bytes:{img_id}:{active_hashes[sha]}")
        else:
            active_hashes[sha] = img_id

        if img["role"] in {"gallery", "supplementary_gallery"}:
            gallery_hashes[sha] = img_id

        for prev_id, prev_item, prev_dh in active_dhashes:
            if prev_item != img["item_id"] and prep.hamming_distance_hex(img["dhash"], prev_dh) <= 4:
                warnings_list.append(f"near_duplicate_cross_item:{img_id}:{prev_id}")
        active_dhashes.append((img_id, img["item_id"], img["dhash"]))

        # License & role rules
        if img["source_type"] == "licensed_public":
            if not img["license_id"].strip() or img["license_status"] != "approved":
                errors.append(f"missing_external_license:{img_id}")
            if img["role"] == "independent_query":
                errors.append(f"single_view_external_cannot_be_independent_query:{img_id}")

        if img["role"] != "reserve" and img["partition"]:
            item_image_partitions[img["item_id"]].add(img["partition"])
            expected_part = items_by_id.get(img["item_id"], {}).get("partition", "")
            if expected_part and img["partition"] != expected_part:
                errors.append(f"image_item_partition_mismatch:{img_id}")

    for iid, parts in item_image_partitions.items():
        if len(parts) > 1:
            errors.append(f"same_item_split_leakage:{iid}")

    # Queries & private ground truth validation
    query_ids: set[str] = set()
    queries_by_id: dict[str, dict] = {}
    for q in queries:
        qid = q["query_id"]
        if not qid or qid in query_ids:
            errors.append(f"duplicate_or_missing_query_id:{qid}")
        query_ids.add(qid)
        queries_by_id[qid] = q
        if q["include_unknown_dates"] not in {"true", "false"}:
            errors.append(f"invalid_include_unknown_dates:{qid}")
        if not unicodedata.is_normalized("NFC", q["search_description"]):
            errors.append(f"non_nfc_query_text:{qid}")
        q_img_id = q["query_image_id"].strip()
        if q["query_modality"] in {"image", "combined"}:
            if not q_img_id or q_img_id not in images_by_id:
                errors.append(f"missing_query_image:{qid}:{q_img_id}")
            else:
                q_img = images_by_id[q_img_id]
                if q_img["role"] != "independent_query":
                    errors.append(f"query_image_not_independent_query_role:{qid}:{q_img_id}")
                if q_img["checksum_sha256"] in gallery_hashes:
                    errors.append(f"gallery_image_used_as_query:{qid}:{q_img_id}")

    answer_qids: set[str] = set()
    for ans in answers:
        qid = ans["query_id"]
        if qid in answer_qids or qid not in queries_by_id:
            errors.append(f"invalid_or_orphan_answer:{qid}")
        answer_qids.add(qid)
        no_match = ans["expected_no_match"]
        if no_match not in {"true", "false"}:
            errors.append(f"invalid_expected_no_match:{qid}")
        exp_ids = [x.strip() for x in ans["expected_item_ids"].split(";") if x.strip()]
        if no_match == "true" and exp_ids:
            errors.append(f"no_match_cannot_have_expected_items:{qid}")
        if no_match == "false" and not exp_ids:
            errors.append(f"positive_query_missing_expected_items:{qid}")
        q_part = queries_by_id.get(qid, {}).get("partition", "")
        for exp_id in exp_ids:
            if exp_id not in items_by_id:
                errors.append(f"answer_unknown_item:{qid}:{exp_id}")
            elif q_part and items_by_id[exp_id]["partition"] != q_part:
                errors.append(f"query_answer_partition_leakage:{qid}:{exp_id}")

    if query_ids != answer_qids:
        errors.append("queries_and_answers_mismatch")

    pending_privacy = sum(1 for r in checklist if r.get("privacy_reviewed") == "pending")
    pending_rights = sum(1 for r in checklist if r.get("rights_status") == "pending")
    pending_indep = sum(1 for r in checklist if r.get("independent_capture_confirmed") == "pending")

    primary_staged_items = sum(1 for r in items if r["source_cohort"] == "primary_staged")
    ready_for_pilot = bool(items) and bool(queries) and not errors
    ready_for_final_eval = (
        ready_for_pilot
        and primary_staged_items >= 30
        and pending_privacy == 0
        and pending_rights == 0
        and pending_indep == 0
    )

    stats = {
        "total_distinct_items": len(items),
        "items_by_cohort": dict(Counter(r["source_cohort"] for r in items)),
        "items_by_category": dict(Counter(r["category"] for r in items)),
        "items_by_partition": dict(Counter(r["partition"] for r in items)),
        "total_image_records": len(images),
        "personal_images_active": sum(
            1 for r in images if r["source_type"] == "staged" and r["role"] != "reserve"
        ),
        "personal_images_reserve": sum(1 for r in images if r["role"] == "reserve"),
        "external_images_approved": sum(
            1 for r in images if r["source_type"] == "licensed_public" and r["quarantine_status"] == "approved_pilot"
        ),
        "quarantined_images": sum(1 for r in images if r["quarantine_status"] == "quarantined"),
        "gallery_images": sum(1 for r in images if r["role"] == "gallery"),
        "independent_query_images": sum(1 for r in images if r["role"] == "independent_query"),
        "text_only_external_candidates": sum(
            1 for r in images if r["role"] == "supplementary_gallery" and r["quarantine_status"] == "approved_pilot"
        ),
        "total_queries": len(queries),
        "queries_by_partition": dict(Counter(r["partition"] for r in queries)),
        "queries_by_modality": dict(Counter(r["query_modality"] for r in queries)),
        "queries_by_language": dict(Counter(r["language"] for r in queries)),
        "pending_privacy_reviews": pending_privacy,
        "pending_rights_reviews": pending_rights,
        "pending_independent_capture_confirmations": pending_indep,
        "missing_annotations": sum(
            1 for r in items if not r["description_en"].strip() or not r["description_ml"].strip()
        ),
    }

    report = {
        "dataset_version": root.name,
        "status_flags": {
            "imported": bool(images),
            "annotated": bool(items) and stats["missing_annotations"] == 0,
            "privacy_review_pending": pending_privacy > 0 or pending_rights > 0,
            "validated": not errors,
            "ready_for_pilot_experimentation": ready_for_pilot,
            "ready_for_final_evaluation": ready_for_final_eval,
        },
        "statistics": stats,
        "errors": errors,
        "warnings": warnings_list,
    }
    report_path = root / "reports" / "dataset_validation_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


_APPROVED_TOKENS = frozenset({"yes", "approved", "true"})
_DENIED_TOKENS = frozenset({"no", "denied", "rejected", "failed"})
_UNREVIEWED_TOKENS = frozenset({"", "unreviewed", "unknown"})
_PENDING_TOKENS = frozenset({"pending"})


def audit_personal_dataset_permissions(root: Path = DEFAULT_ROOT) -> dict:
    """Audit personal dataset permissions without treating non-pending as approved.

    Categorizes every personal photograph strictly into mutually exclusive buckets:
    `approved`, `pending`, `denied`, `quarantined`, `unreviewed`, and
    `invalid_or_excluded`.
    """
    images = _read_csv_if_exists(root / "manifests" / "images.csv", IMAGE_FIELDS)
    checklist = _read_csv_if_exists(root / "manifests" / "owner_review_checklist.csv", CHECKLIST_FIELDS)

    personal_images = {
        r["image_id"]: r for r in images if r.get("source_type") != "licensed_public"
    }
    checklist_by_id = {r["image_id"]: r for r in checklist}

    counts: Counter[str] = Counter()
    approved_image_ids: list[str] = []
    status_by_image_id: dict[str, str] = {}
    all_personal_ids = sorted(set(personal_images) | set(checklist_by_id))

    for img_id in all_personal_ids:
        img_row = personal_images.get(img_id)
        chk_row = checklist_by_id.get(img_id)
        if img_row is None or chk_row is None:
            status = "invalid_or_excluded"
        elif (
            chk_row.get("item_id") != img_row.get("item_id")
            or chk_row.get("proposed_role") != img_row.get("role")
        ):
            status = "invalid_or_excluded"
        else:
            q_stat = (img_row.get("quarantine_status") or "").strip().lower()
            lic_stat = (img_row.get("license_status") or "").strip().lower()
            fields = [
                (chk_row.get("ownership_confirmed") or "").strip().lower(),
                (chk_row.get("privacy_reviewed") or "").strip().lower(),
                (chk_row.get("no_pii_or_banking_confirmed") or "").strip().lower(),
                (chk_row.get("rights_status") or "").strip().lower(),
            ]
            indep = (chk_row.get("independent_capture_confirmed") or "").strip().lower()
            is_query_role = img_row.get("role") == "independent_query"
            required_indep_ok = (indep in _APPROVED_TOKENS) if is_query_role else (indep in (_APPROVED_TOKENS | {"n/a"}))

            if q_stat == "quarantined" or any(v == "quarantined" for v in fields + [indep]):
                status = "quarantined"
            elif q_stat not in {"active", "approved_pilot"} or lic_stat in {"rejected", "excluded", "invalid"}:
                status = "invalid_or_excluded"
            elif any(v in _DENIED_TOKENS for v in fields + [indep]):
                status = "denied"
            elif any(v in _UNREVIEWED_TOKENS for v in fields + [indep]):
                status = "unreviewed"
            elif any(v in _PENDING_TOKENS for v in fields + [indep]):
                status = "pending"
            elif all(v in _APPROVED_TOKENS for v in fields) and required_indep_ok and lic_stat in _APPROVED_TOKENS:
                status = "approved"
                approved_image_ids.append(img_id)
            else:
                status = "invalid_or_excluded"

        counts[status] += 1
        status_by_image_id[img_id] = status

    imgs_list = list(personal_images.values())
    return {
        "total_personal_photos": len(personal_images),
        "checklist_rows": len(checklist),
        "approved_count": counts["approved"],
        "pending_count": counts["pending"],
        "denied_count": counts["denied"],
        "quarantined_count": counts["quarantined"],
        "unreviewed_count": counts["unreviewed"],
        "invalid_or_excluded_count": counts["invalid_or_excluded"],
        "approved_image_ids": approved_image_ids,
        "status_by_image_id": status_by_image_id,
        "personal_groups_count": len({r["item_id"] for r in checklist if r.get("item_id")}),
        "calibration_personal_photos": sum(1 for r in imgs_list if r.get("partition") == "calibration"),
        "heldout_personal_photos": sum(1 for r in imgs_list if r.get("partition") == "heldout"),
        "unique_source_sha256": len({r["checksum_sha256"] for r in imgs_list if r.get("checksum_sha256")}),
        "unique_dhash": len({r["dhash"] for r in imgs_list if r.get("dhash")}),
        "real_multiview_evaluation_status": (
            "ready_for_calibration_owner_approved" if counts["approved"] > 0 else "pending_owner_confirmation"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("quarantine", "init-annotations", "partition", "validate", "all"),
    )
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    if args.command in ("quarantine", "all"):
        q_res = apply_external_quarantine(args.root)
        print("Quarantine:", json.dumps(q_res))
    if args.command in ("init-annotations", "all"):
        i_res = init_annotations(args.root)
        print("Init annotations:", json.dumps(i_res))
    if args.command in ("partition", "all"):
        p_res = assign_partitions(args.root, seed=args.seed)
        print("Partition:", json.dumps(p_res["counts"]))
    if args.command in ("validate", "all"):
        v_res = validate_dataset(args.root)
        print("Validation status:", json.dumps(v_res["status_flags"], indent=2))
        print("Errors:", len(v_res["errors"]), v_res["errors"][:10])
        return 0 if v_res["status_flags"]["validated"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
