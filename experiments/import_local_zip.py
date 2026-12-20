"""Import personally captured local ZIP photographs into dataset/v01 safely."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import zipfile
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

DEFAULT_ZIP = Path.home() / "Downloads" / "Matchmaker-photos-01.zip"
DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "dataset" / "v01"

# Compatible mapping from ZIP item names to capture_plan.csv item IDs.
# Note: import-map.csv suggested itm-0023 for watch, but itm-0023 is mobile_accessories
# in capture_plan.csv; itm-0024 is the first watches slot.
ITEM_ID_MAP = {
    "bottle": ("itm-0007", "water_bottles"),
    "umbrella": ("itm-0011", "umbrellas"),
    "wallet": ("itm-0015", "wallets"),
    "earbuds": ("itm-0018", "headphones"),
    "watch": ("itm-0024", "watches"),
}

RESERVE_CATEGORY_MAP = {
    "sandals": "footwear",
    "watch": "watches",
    "umbrella": "umbrellas",
    "bottle": "water_bottles",
    "earbuds": "headphones",
}

LOCAL_MANIFEST_FIELDS = (
    "image_id",
    "item_id",
    "zip_item",
    "category",
    "role",
    "source_type",
    "raw_source_path",
    "raw_sha256",
    "derived_relative_path",
    "derived_sha256",
    "width",
    "height",
    "format",
    "dhash",
    "rights_status",
    "privacy_reviewed",
    "import_status",
    "notes",
)


def compute_dhash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) for near-duplicate detection."""
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.tobytes())
    bits = []
    for row in range(hash_size):
        offset = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
    return f"{int(''.join(bits), 2):016x}"


def _safe_extract_zip(zip_path: Path, raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    resolved_root = raw_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            target = (raw_dir / member.filename).resolve()
            if not str(target).startswith(str(resolved_root) + "/") and target != resolved_root:
                raise ValueError(f"Unsafe ZIP entry path: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not target.exists():
                target.write_bytes(zf.read(member.filename))


def _convert_to_clean_png(raw_bytes: bytes, dest_path: Path) -> dict:
    """Decode image, apply EXIF orientation, strip metadata, and save as PNG."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        transposed = ImageOps.exif_transpose(img)
        mode = "RGBA" if transposed.mode in ("RGBA", "LA", "PA") else "RGB"
        clean = Image.new(mode, transposed.size)
        clean.paste(transposed.convert(mode))
        buf = io.BytesIO()
        clean.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()
        width, height = clean.size
        dhash = compute_dhash(clean)

    dest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not dest_path.exists():
        dest_path.write_bytes(png_bytes)
        actual_bytes = png_bytes
    else:
        actual_bytes = dest_path.read_bytes()
        with Image.open(io.BytesIO(actual_bytes)) as existing:
            existing.load()
            width, height = existing.size
            dhash = compute_dhash(existing)

    return {
        "derived_sha256": hashlib.sha256(actual_bytes).hexdigest(),
        "width": width,
        "height": height,
        "format": "PNG",
        "dhash": dhash,
    }


def import_local_zip(
    zip_path: Path = DEFAULT_ZIP,
    root: Path = DEFAULT_ROOT,
    exclude_sources: set[str] | None = None,
) -> list[dict]:
    if not zip_path.is_file():
        raise FileNotFoundError(f"Local ZIP not found: {zip_path}")

    exclude_sources = exclude_sources or set()
    raw_dir = root / "originals" / "local_zip_raw"
    _safe_extract_zip(zip_path, raw_dir)

    import_map_path = raw_dir / "import-map.csv"
    with import_map_path.open(encoding="utf-8-sig", newline="") as handle:
        map_rows = list(csv.DictReader(handle))

    manifest_rows: list[dict] = []
    seen_raw_hashes: set[str] = set()
    seen_dhashes: dict[str, str] = {}

    for row in map_rows:
        source_rel = row["source"].strip()
        zip_item = row["item"].strip()
        slot = row["suggested_slot"].strip()
        expected_sha = row["sha256"].strip()
        raw_file = raw_dir / source_rel
        raw_bytes = raw_file.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(f"SHA-256 mismatch for {source_rel}")

        if source_rel in exclude_sources:
            manifest_rows.append({
                "image_id": f"excluded_{raw_file.stem}",
                "item_id": ITEM_ID_MAP.get(zip_item, ("", ""))[0],
                "zip_item": zip_item,
                "category": ITEM_ID_MAP.get(zip_item, ("", RESERVE_CATEGORY_MAP.get(zip_item, zip_item)))[1],
                "role": "excluded",
                "source_type": "staged_personal",
                "raw_source_path": f"originals/local_zip_raw/{source_rel}",
                "raw_sha256": actual_sha,
                "derived_relative_path": "",
                "derived_sha256": "",
                "width": "",
                "height": "",
                "format": "",
                "dhash": "",
                "rights_status": "rejected",
                "privacy_reviewed": "no",
                "import_status": "excluded_privacy_or_policy",
                "notes": "Excluded during privacy/policy review",
            })
            continue

        if actual_sha in seen_raw_hashes:
            continue
        seen_raw_hashes.add(actual_sha)

        notes: list[str] = []
        if slot == "reserve" or zip_item not in ITEM_ID_MAP:
            category = RESERVE_CATEGORY_MAP.get(zip_item, zip_item)
            item_id = ITEM_ID_MAP[zip_item][0] if zip_item in ITEM_ID_MAP else f"reserve-{zip_item}"
            role = "reserve"
            dest_path = root / "originals" / "reserve" / zip_item / f"{raw_file.stem}.png"
            image_id = f"{item_id}_reserve_{raw_file.stem}"
            if zip_item == "sandals":
                notes.append("Kept in reserve: footwear category not in primary 9-category capture_plan.csv")
            else:
                notes.append("Reserve viewpoint kept outside staged/ directory")
        else:
            item_id, category = ITEM_ID_MAP[zip_item]
            role = "gallery" if slot == "gallery_01" else "independent_query"
            dest_path = root / "originals" / "staged" / f"{item_id}_{slot}.png"
            image_id = f"{item_id}_{slot}"
            suggested_name = row.get("suggested_png_name", "").strip()
            if suggested_name and suggested_name != dest_path.name:
                notes.append(f"Remapped from {suggested_name} to {dest_path.name} for capture_plan.csv compatibility")

        already_existed = dest_path.exists()
        info = _convert_to_clean_png(raw_bytes, dest_path)
        if already_existed:
            notes.append("Preserved existing derived PNG without overwriting")

        if info["dhash"] in seen_dhashes:
            notes.append(f"Near-duplicate dHash match with {seen_dhashes[info['dhash']]}")
        else:
            seen_dhashes[info["dhash"]] = image_id

        manifest_rows.append({
            "image_id": image_id,
            "item_id": item_id,
            "zip_item": zip_item,
            "category": category,
            "role": role,
            "source_type": "staged_personal",
            "raw_source_path": f"originals/local_zip_raw/{source_rel}",
            "raw_sha256": actual_sha,
            "derived_relative_path": dest_path.relative_to(root).as_posix(),
            **info,
            "rights_status": "pending",
            "privacy_reviewed": "pending",
            "import_status": "imported_pending_review",
            "notes": "; ".join(notes),
        })

    manifest_path = root / "manifests" / "local_import_manifest.csv"
    manifest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=manifest_path.parent,
        prefix="local_import_manifest_",
        suffix=".tmp",
        delete=False,
    ) as handle:
        tmp = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=LOCAL_MANIFEST_FIELDS)
            writer.writeheader()
            writer.writerows(manifest_rows)
            handle.flush()
            tmp.replace(manifest_path)
        finally:
            if tmp.exists():
                tmp.unlink()

    return manifest_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--exclude", nargs="*", default=[])
    args = parser.parse_args()
    rows = import_local_zip(args.zip, args.root, set(args.exclude))
    staged = sum(1 for r in rows if r["role"] in ("gallery", "independent_query"))
    reserve = sum(1 for r in rows if r["role"] == "reserve")
    print(f"Local ZIP import complete: {len(rows)} rows ({staged} staged, {reserve} reserve).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
