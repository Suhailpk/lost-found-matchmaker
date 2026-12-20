"""Reproducible offline gallery embedding generator (Phase 4.9).

Consumes ONLY approved, privacy-reviewed, sanitized matching derivatives from
validated dataset manifests (`images.csv`) and writes atomic NumPy `.npz` arrays
(`allow_pickle=False`) plus a local private manifest inside ignored
`experiments/private_outputs/`. Excluded/pending personal photos and quarantined
items are reported explicitly without modifying approvals or partitions.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from matching.encoders import DualEncoder, ModelRecipe  # noqa: E402
from matching.image_preprocessing import (  # noqa: E402
    IMAGE_PREPROCESSING_VERSION,
    ImagePreprocessingError,
    compute_bytes_sha256,
    read_safe_image_file,
)


ALLOWED_GALLERY_ROLES = frozenset({"gallery", "supplementary_gallery"})


@dataclass(frozen=True)
class GalleryGenerationSummary:
    encoded_count: int
    reused_count: int
    regenerated_count: int
    skipped_unapproved_count: int
    failed_count: int
    stale_removed_count: int
    npz_path: Path
    manifest_path: Path
    manifest_records: tuple[dict[str, Any], ...]
    skipped_records: tuple[dict[str, Any], ...]
    failed_records: tuple[dict[str, Any], ...]


def is_eligible_gallery_row(row: dict[str, str]) -> tuple[bool, str]:
    """Return (eligible, reason) enforcing privacy, rights, quarantine, and role."""
    role = (row.get("role") or "").strip()
    if role not in ALLOWED_GALLERY_ROLES:
        return False, f"role_excluded:{role or 'missing'}"
    if (row.get("quarantine_status") or "").strip() not in {"approved_pilot", "active"}:
        return False, f"quarantined:{row.get('quarantine_status', '')}"
    if (row.get("license_status") or "").strip() != "approved":
        return False, f"license_unapproved:{row.get('license_status', '')}"
    if (row.get("privacy_reviewed") or "").strip() != "yes":
        return False, f"privacy_pending:{row.get('privacy_reviewed', '')}"
    if (row.get("rights_status") or "").strip() != "approved":
        return False, f"rights_pending:{row.get('rights_status', '')}"
    rel = (row.get("sanitized_relative_path") or "").strip()
    if not rel:
        return False, "missing_sanitized_derivative"
    return True, "eligible"


def _atomic_write_bytes(target_path: Path, payload: bytes) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(target_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _atomic_save_npz(target_path: Path, **arrays: Any) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".npz", dir=str(target_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            np.savez(fh, allow_pickle=False, **arrays)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def load_saved_gallery_embeddings(npz_path: Path, manifest_path: Path) -> tuple[np.ndarray, dict[str, Any]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with np.load(npz_path, allow_pickle=False) as archive:
        embeddings = np.array(archive["embeddings"], dtype=np.float32, copy=True)
    return embeddings, manifest


def generate_gallery_embeddings(
    *,
    dataset_root: Path | None = None,
    output_dir: Path | None = None,
    encoder: DualEncoder | None = None,
    recipe_path: Path | None = None,
    batch_size: int = 4,
) -> GalleryGenerationSummary:
    ds_root = (dataset_root or (PROJECT_ROOT / "dataset/v01")).resolve()
    out_dir = (output_dir or (PROJECT_ROOT / "experiments/private_outputs")).resolve()
    npz_path = out_dir / "gallery_embeddings_clip_vit_b32.npz"
    manifest_path = out_dir / "gallery_embeddings_manifest.json"

    owns_encoder = encoder is None
    active_encoder = encoder or DualEncoder(
        ModelRecipe.from_json_file(recipe_path) if recipe_path else ModelRecipe.from_json_file(),
        project_root=PROJECT_ROOT,
    )
    recipe = active_encoder.recipe

    try:
        images_csv = ds_root / "manifests" / "images.csv"
        with images_csv.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))

        # Load any previous manifest/npz to detect unchanged vs stale embeddings safely.
        cached_vectors: dict[str, tuple[dict[str, Any], np.ndarray]] = {}
        if npz_path.is_file() and manifest_path.is_file():
            try:
                old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                with np.load(npz_path, allow_pickle=False) as arch:
                    old_vecs = np.asarray(arch["embeddings"], dtype=np.float32)
                for idx, rec in enumerate(old_manifest.get("records", [])):
                    if rec.get("status") == "ready" and idx < old_vecs.shape[0]:
                        cached_vectors[rec["image_id"]] = (rec, np.array(old_vecs[idx], dtype=np.float32))
            except Exception:
                cached_vectors = {}

        # Sort deterministically and deduplicate by (item_id, image_id).
        seen_image_ids: set[str] = set()
        eligible_rows: list[dict[str, str]] = []
        skipped_records: list[dict[str, Any]] = []
        failed_records: list[dict[str, Any]] = []

        for row in sorted(rows, key=lambda r: (r.get("item_id", ""), r.get("image_id", ""))):
            iid = (row.get("image_id") or "").strip()
            if not iid or iid in seen_image_ids:
                if iid:
                    skipped_records.append({"image_id": iid, "item_id": row.get("item_id", ""), "reason": "duplicate_image_id"})
                continue
            seen_image_ids.add(iid)

            ok, reason = is_eligible_gallery_row(row)
            if not ok:
                skipped_records.append({
                    "image_id": iid,
                    "item_id": row.get("item_id", ""),
                    "role": row.get("role", ""),
                    "partition": row.get("partition", ""),
                    "reason": reason,
                })
                continue
            eligible_rows.append(row)

        reused_count = 0
        regenerated_count = 0
        pending_encode: list[tuple[dict[str, str], bytes, str]] = []
        ready_map: dict[str, tuple[dict[str, Any], np.ndarray]] = {}

        for row in eligible_rows:
            iid = row["image_id"].strip()
            item_id = row["item_id"].strip()
            img_path = ds_root / row["sanitized_relative_path"].strip()
            try:
                raw_bytes = read_safe_image_file(img_path, allowed_root=ds_root)
                source_sha = compute_bytes_sha256(raw_bytes)
            except ImagePreprocessingError as exc:
                failed_records.append({
                    "image_id": iid,
                    "item_id": item_id,
                    "status": "failed",
                    "failure_code": exc.failure_code,
                })
                continue

            cached = cached_vectors.get(iid)
            if cached is not None:
                prev_rec, prev_vec = cached
                if (
                    prev_rec.get("source_checksum_sha256") == source_sha
                    and prev_rec.get("model_name") == recipe.model_name
                    and prev_rec.get("model_revision") == recipe.model_revision
                    and prev_rec.get("recipe_version") == recipe.recipe_version
                    and prev_rec.get("preprocessing_version") == IMAGE_PREPROCESSING_VERSION
                    and prev_vec.shape == (recipe.embedding_dimension,)
                    and bool(np.all(np.isfinite(prev_vec)))
                ):
                    reused_count += 1
                    ready_map[iid] = (prev_rec, prev_vec)
                    continue
            pending_encode.append((row, raw_bytes, source_sha))

        if pending_encode:
            try:
                encoded_batch = active_encoder.encode_image_batch(
                    [raw for _, raw, _ in pending_encode], batch_size=batch_size
                )
                for (row, _, source_sha), enc_res in zip(pending_encode, encoded_batch):
                    iid = row["image_id"].strip()
                    rec = {
                        "item_id": row["item_id"].strip(),
                        "image_id": iid,
                        "partition": row.get("partition", ""),
                        "role": row.get("role", ""),
                        "model_id": recipe.model_name,
                        "model_name": recipe.model_name,
                        "model_revision": recipe.model_revision,
                        "recipe_version": recipe.recipe_version,
                        "recipe_code": recipe.code,
                        "source_checksum_sha256": source_sha,
                        "preprocessing_version": IMAGE_PREPROCESSING_VERSION,
                        "dimensions": int(recipe.embedding_dimension),
                        "dtype": recipe.numeric_dtype,
                        "status": "ready",
                    }
                    ready_map[iid] = (rec, np.asarray(enc_res.vector, dtype=np.float32))
                    regenerated_count += 1
            except Exception:
                # Fall back individually so one bad image never breaks valid neighbors.
                for row, raw_bytes, source_sha in pending_encode:
                    iid = row["image_id"].strip()
                    try:
                        enc_res = active_encoder.encode_image(raw_bytes)
                        rec = {
                            "item_id": row["item_id"].strip(),
                            "image_id": iid,
                            "partition": row.get("partition", ""),
                            "role": row.get("role", ""),
                            "model_id": recipe.model_name,
                            "model_name": recipe.model_name,
                            "model_revision": recipe.model_revision,
                            "recipe_version": recipe.recipe_version,
                            "recipe_code": recipe.code,
                            "source_checksum_sha256": source_sha,
                            "preprocessing_version": IMAGE_PREPROCESSING_VERSION,
                            "dimensions": int(recipe.embedding_dimension),
                            "dtype": recipe.numeric_dtype,
                            "status": "ready",
                        }
                        ready_map[iid] = (rec, np.asarray(enc_res.vector, dtype=np.float32))
                        regenerated_count += 1
                    except Exception as exc:
                        code = getattr(exc, "failure_code", type(exc).__name__)
                        failed_records.append({
                            "image_id": iid,
                            "item_id": row.get("item_id", ""),
                            "status": "failed",
                            "failure_code": code,
                        })

        ordered_ids = sorted(ready_map.keys(), key=lambda iid: (ready_map[iid][0]["item_id"], iid))
        manifest_records = tuple(ready_map[iid][0] for iid in ordered_ids)
        if ordered_ids:
            embeddings_mat = np.stack([ready_map[iid][1] for iid in ordered_ids], axis=0).astype(np.float32)
        else:
            embeddings_mat = np.zeros((0, recipe.embedding_dimension), dtype=np.float32)

        active_id_set = set(ordered_ids)
        stale_removed_count = sum(1 for k in cached_vectors if k not in active_id_set)

        _atomic_save_npz(
            npz_path,
            embeddings=embeddings_mat,
            item_ids=np.array([r["item_id"] for r in manifest_records]),
            image_ids=np.array([r["image_id"] for r in manifest_records]),
            checksums=np.array([r["source_checksum_sha256"] for r in manifest_records]),
        )

        manifest_payload = {
            "recipe_version": recipe.recipe_version,
            "recipe_code": recipe.code,
            "model_name": recipe.model_name,
            "model_revision": recipe.model_revision,
            "preprocessing_version": IMAGE_PREPROCESSING_VERSION,
            "dimensions": int(recipe.embedding_dimension),
            "dtype": recipe.numeric_dtype,
            "counts": {
                "encoded_ready": len(manifest_records),
                "reused_unchanged": reused_count,
                "newly_encoded": regenerated_count,
                "skipped_unapproved": len(skipped_records),
                "failed": len(failed_records),
                "stale_removed": stale_removed_count,
            },
            "records": list(manifest_records),
            "skipped": skipped_records,
            "failed": failed_records,
        }
        _atomic_write_bytes(
            manifest_path, json.dumps(manifest_payload, indent=2, ensure_ascii=False).encode("utf-8")
        )

        return GalleryGenerationSummary(
            encoded_count=len(manifest_records),
            reused_count=reused_count,
            regenerated_count=regenerated_count,
            skipped_unapproved_count=len(skipped_records),
            failed_count=len(failed_records),
            stale_removed_count=stale_removed_count,
            npz_path=npz_path,
            manifest_path=manifest_path,
            manifest_records=manifest_records,
            skipped_records=tuple(skipped_records),
            failed_records=tuple(failed_records),
        )
    finally:
        if owns_encoder:
            active_encoder.close()


if __name__ == "__main__":
    summary = generate_gallery_embeddings()
    print(json.dumps({
        "encoded_ready": summary.encoded_count,
        "reused_unchanged": summary.reused_count,
        "newly_encoded": summary.regenerated_count,
        "skipped_unapproved": summary.skipped_unapproved_count,
        "failed": summary.failed_count,
        "stale_removed": summary.stale_removed_count,
        "npz_path": str(summary.npz_path.relative_to(PROJECT_ROOT)),
        "manifest_path": str(summary.manifest_path.relative_to(PROJECT_ROOT)),
    }, indent=2))
