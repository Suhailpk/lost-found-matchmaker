"""Prepare and check the ignored Phase 4.2 staged-photo workspace."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import re
import sys
from collections import Counter
from tempfile import NamedTemporaryFile
import warnings

from PIL import Image

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "dataset" / "v01"
CATEGORY_COUNTS = (
    ("backpacks", 6),
    ("water_bottles", 4),
    ("umbrellas", 4),
    ("wallets", 3),
    ("headphones", 3),
    ("mobile_accessories", 3),
    ("watches", 2),
    ("books_and_notebooks", 3),
    ("keys", 2),
)
SLOTS = ("gallery_01", "query_01", "query_02")
PLAN_FIELDS = (
    "item_id", "category", "slot", "source_type", "rights_status", "rights_basis",
    "privacy_reviewed", "independent_capture", "capture_condition",
)
MANIFEST_FIELDS = (
    "dataset_version", "item_id", "category", "image_id", "role",
    "relative_path", "source_type", "rights_status", "rights_basis", "privacy_reviewed",
    "independent_capture", "capture_condition", "checksum_sha256", "width", "height", "format",
    "capture_status",
)
# Phase 3 image validation limits. Kept independent of Django for offline capture.
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 6000
MIN_RECOMMENDED_SIDE = 640
FILE_NAME = re.compile(r"(itm-\d{4})_(gallery_01|query_0[12])\.(?:jpg|jpeg|png)")


def planned_rows():
    item_number = 0
    for category, count in CATEGORY_COUNTS:
        for _ in range(count):
            item_number += 1
            for slot in SLOTS:
                yield {
                    "item_id": f"itm-{item_number:04d}",
                    "category": category,
                    "slot": slot,
                    "source_type": "staged",
                    "rights_status": "pending",
                    "rights_basis": "",
                    "privacy_reviewed": "pending",
                    "independent_capture": "n/a" if slot == "gallery_01" else "pending",
                    "capture_condition": "",
                }


def prepare(root):
    for relative in (
        "originals/staged", "originals/supplementary", "gallery",
        "queries/calibration", "queries/heldout", "manifests",
        "private_ground_truth", "reports",
    ):
        (root / relative).mkdir(parents=True, exist_ok=True, mode=0o700)
    plan = root / "manifests" / "capture_plan.csv"
    try:
        with plan.open("x", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=PLAN_FIELDS)
            writer.writeheader()
            writer.writerows(planned_rows())
    except FileExistsError:
        # Preserve previously recorded permissions and conditions on every rerun.
        if not plan.is_file() or plan.is_symlink():
            raise ValueError("Capture plan is not a regular file.")
    return plan


def read_plan(root):
    expected = {(row["item_id"], row["slot"]): row for row in planned_rows()}
    plan = root / "manifests" / "capture_plan.csv"
    if plan.is_symlink():
        raise ValueError("Capture plan must be a regular local CSV.")
    with plan.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != PLAN_FIELDS:
            raise ValueError("Capture plan columns changed. Use the original header.")
        rows = list(reader)
    result = {}
    for row in rows:
        key = (row["item_id"], row["slot"])
        if key not in expected or key in result or None in row or None in row.values():
            raise ValueError("Capture plan contains an unknown, duplicate or malformed slot.")
        if row["category"] != expected[key]["category"] or row["source_type"] != "staged":
            raise ValueError("Capture plan category and source must match the staged slots.")
        if row["rights_status"] not in {"pending", "approved", "rejected"}:
            raise ValueError("Rights status must be pending, approved or rejected.")
        if row["privacy_reviewed"] not in {"pending", "yes", "no"}:
            raise ValueError("Privacy review must be pending, yes or no.")
        if row["rights_basis"] not in {"", "own_capture", "consented_capture"}:
            raise ValueError("Rights basis must be own_capture or consented_capture.")
        independent_states = {"n/a"} if row["slot"] == "gallery_01" else {"pending", "yes", "no"}
        if row["independent_capture"] not in independent_states:
            raise ValueError("Independent capture must be confirmed for query photos.")
        result[key] = row
    if result.keys() != expected.keys():
        raise ValueError("Capture plan is missing one or more planned slots.")
    return result


def inspect_image(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("non_regular_file")
    with path.open("rb") as handle:
        data = handle.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("too_large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as image:
                image_format = image.format
                width, height = image.size
                if max(width, height) > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("too_many_pixels")
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("multiple_frames")
                image.verify()
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as image:
                image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValueError("invalid_image") from None
    expected = "PNG" if path.suffix.lower() == ".png" else "JPEG"
    if image_format != expected:
        raise ValueError("extension_mismatch")
    return {
        "checksum_sha256": hashlib.sha256(data).hexdigest(),
        "width": width,
        "height": height,
        "format": image_format,
    }


def write_manifest(root, rows):
    destination = root / "manifests" / "capture_manifest.csv"
    if destination.is_symlink():
        raise ValueError("Capture manifest must be a regular local CSV.")
    # A partial write must never replace a previous manifest.
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=destination.parent,
        prefix="capture_manifest_", suffix=".tmp", delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            temporary.replace(destination)
        finally:
            if temporary.exists():
                temporary.unlink()


def check(root):
    plan = read_plan(root)
    staged = root / "originals" / "staged"
    if staged.is_symlink():
        raise ValueError("Staged photo directory must be local.")
    seen_slots = Counter()
    images = []
    problems = Counter()
    low_resolution = 0
    for path in sorted(staged.iterdir()):
        if path.name == ".DS_Store":
            continue
        match = FILE_NAME.fullmatch(path.name)
        if not match or match.groups() not in plan:
            problems["unexpected_file_or_name"] += 1
            continue
        key = match.groups()
        seen_slots[key] += 1
        row = plan[key]
        try:
            info = inspect_image(path)
        except (ValueError, OSError) as error:
            code = str(error) if isinstance(error, ValueError) else "unreadable_file"
            # Count only fixed reason codes. Never display input filenames.
            problems[code if code in {
                "non_regular_file", "too_large", "too_many_pixels", "multiple_frames",
                "invalid_image", "extension_mismatch", "unreadable_file",
            } else "invalid_image"] += 1
            continue
        if max(info["width"], info["height"]) < MIN_RECOMMENDED_SIDE:
            low_resolution += 1
        status = "pending_review"
        if (
            row["rights_status"] == "approved"
            and row["rights_basis"]
            and row["privacy_reviewed"] == "yes"
            and row["independent_capture"] in {"yes", "n/a"}
            and row["capture_condition"].strip()
        ):
            status = "ready"
        images.append({
            "dataset_version": root.name,
            "item_id": key[0],
            "category": row["category"],
            "image_id": f"{key[0]}_{key[1]}",
            "role": "gallery" if key[1] == "gallery_01" else "independent_query",
            "relative_path": path.relative_to(root).as_posix(),
            "source_type": row["source_type"],
            "rights_status": row["rights_status"],
            "rights_basis": row["rights_basis"],
            "privacy_reviewed": row["privacy_reviewed"],
            "independent_capture": row["independent_capture"],
            "capture_condition": row["capture_condition"],
            **info,
            "capture_status": status,
        })
    digests = Counter(row["checksum_sha256"] for row in images)
    for row in images:
        slot = row["image_id"].removeprefix(row["item_id"] + "_")
        if seen_slots[(row["item_id"], slot)] > 1:
            problems["duplicate_slot"] += 1
            row["capture_status"] = "invalid"
        if digests[row["checksum_sha256"]] > 1:
            problems["duplicate_bytes"] += 1
            row["capture_status"] = "invalid"
        if row["capture_status"] == "pending_review":
            problems["missing_permission_privacy_or_capture_confirmation"] += 1
    write_manifest(root, images)
    ready = [row for row in images if row["capture_status"] == "ready"]
    galleries = {row["item_id"] for row in ready if row["role"] == "gallery"}
    queries = {row["item_id"] for row in ready if row["role"] == "independent_query"}
    complete_items = galleries & queries
    query_count = sum(row["role"] == "independent_query" for row in ready)
    print(f"Planned items: {len(plan) // len(SLOTS)}")
    print(f"Decoded staged photos: {len(images)}")
    print(f"Gallery photos ready: {len(galleries)}/30")
    print(f"Independent query photos ready: {query_count}/60 (30 minimum, one per item)")
    print(f"Items with gallery and independent query: {len(complete_items)}/30")
    print(f"Low-resolution recommendations (<640 px longest side): {low_resolution}")
    for code, count in sorted(problems.items()):
        print(f"{code}: {count}")
    complete = len(complete_items) == 30 and not problems
    print("Capture check: READY FOR ANNOTATION" if complete else "Capture check: INCOMPLETE")
    return complete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "check"))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Local dataset version directory.")
    arguments = parser.parse_args()
    root = arguments.root
    try:
        if arguments.command == "prepare":
            prepare(root)
            print("Local dataset workspace and capture plan prepared.")
            return 0
        return 0 if check(root) else 1
    except (OSError, ValueError, csv.Error):
        print("Dataset check failed. Verify local workspace, capture plan header and values.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
