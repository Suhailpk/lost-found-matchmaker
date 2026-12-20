"""Collect, validate, and record licensed external images for Phase 4.2."""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
import warnings

from PIL import Image, ImageOps

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "dataset" / "v01"
USER_AGENT = "LostFoundMatchmakerDatasetBot/1.0 (https://github.com/Suhailpk/lost-found-matchmaker)"
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
MAX_COLLECTION_BYTES = 200 * 1024 * 1024  # Well under 250 MB budget
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 6000
MIN_IMAGE_SIDE = 320

EXTERNAL_MANIFEST_FIELDS = (
    "image_id",
    "physical_item_id",
    "category",
    "source_platform",
    "original_source_url",
    "direct_image_url",
    "creator_or_copyright_holder",
    "license",
    "license_reference_url",
    "attribution_requirements",
    "download_date",
    "image_checksum",
    "derived_checksum",
    "width",
    "height",
    "format",
    "dhash",
    "image_role",
    "source_type",
    "same_item_identity_verification_status",
    "evaluation_suitability",
)

# Target categories and search queries (24 distinct items + supplementary distractors)
CATEGORY_QUERIES = (
    ("backpacks", "backpack bag", 4),
    ("water_bottles", "reusable water bottle", 2),
    ("umbrellas", "folding umbrella", 2),
    ("wallets", "leather wallet", 2),
    ("headphones", "over ear headphones", 2),
    ("wireless_earbuds", "wireless earbuds case", 2),
    ("mobile_chargers", "phone charger", 2),
    ("power_banks", "portable power bank", 2),
    ("watches", "wristwatch", 2),
    ("books", "paperback book", 2),
    ("notebooks", "notebook stationery", 2),
    ("keys", "keys keychain", 2),
    ("footwear", "sneakers shoes", 2),
)

ALLOWED_WIKIMEDIA_LICENSES = {
    "cc0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", "No attribution required (CC0)"),
    "public domain": ("Public Domain", "https://creativecommons.org/publicdomain/mark/1.0/", "No attribution required (Public Domain)"),
    "pd": ("Public Domain", "https://creativecommons.org/publicdomain/mark/1.0/", "No attribution required (Public Domain)"),
    "cc by 4.0": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/", "Credit creator, title, source URL, and CC BY 4.0 license"),
    "cc by 3.0": ("CC BY 3.0", "https://creativecommons.org/licenses/by/3.0/", "Credit creator, title, source URL, and CC BY 3.0 license"),
    "cc by 2.0": ("CC BY 2.0", "https://creativecommons.org/licenses/by/2.0/", "Credit creator, title, source URL, and CC BY 2.0 license"),
    "cc by-sa 4.0": ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/", "Credit creator, source URL, CC BY-SA 4.0, share-alike"),
    "cc by-sa 3.0": ("CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/", "Credit creator, source URL, CC BY-SA 3.0, share-alike"),
    "cc by-sa 2.0": ("CC BY-SA 2.0", "https://creativecommons.org/licenses/by-sa/2.0/", "Credit creator, source URL, CC BY-SA 2.0, share-alike"),
}

ALLOWED_OPENVERSE_LICENSES = {
    "cc0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", "No attribution required (CC0)"),
    "pdm": ("Public Domain Mark", "https://creativecommons.org/publicdomain/mark/1.0/", "No attribution required (PDM)"),
    "by": ("CC BY", "https://creativecommons.org/licenses/by/4.0/", "Credit creator, title, source URL, and CC BY license"),
    "by-sa": ("CC BY-SA", "https://creativecommons.org/licenses/by-sa/4.0/", "Credit creator, source URL, CC BY-SA, share-alike"),
}


def strip_html(text: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def compute_dhash(image: Image.Image, hash_size: int = 8) -> str:
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.tobytes())
    bits = []
    for row in range(hash_size):
        offset = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
    return f"{int(''.join(bits), 2):016x}"


def _fetch_json(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("too_large")
    return data


def search_wikimedia(query: str, limit: int = 8) -> list[dict]:
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {query}",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1200",
        "format": "json",
    })
    data = _fetch_json(f"https://commons.wikimedia.org/w/api.php?{params}")
    pages = data.get("query", {}).get("pages", {})
    candidates = []
    for page in sorted(pages.values(), key=lambda p: p.get("pageid", 0)):
        ii = (page.get("imageinfo") or [{}])[0]
        mime = (ii.get("mime") or "").lower()
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            continue
        meta = ii.get("extmetadata", {})
        raw_license = strip_html((meta.get("LicenseShortName") or {}).get("value", "")).lower()
        lic_info = ALLOWED_WIKIMEDIA_LICENSES.get(raw_license)
        if not lic_info:
            continue
        direct_url = ii.get("thumburl") or ii.get("url")
        if not direct_url:
            continue
        creator = strip_html((meta.get("Artist") or {}).get("value", "")) or "Wikimedia Commons contributor"
        candidates.append({
            "source_platform": "wikimedia_commons",
            "original_source_url": ii.get("descriptionurl") or f"https://commons.wikimedia.org/?curid={page.get('pageid')}",
            "direct_image_url": direct_url,
            "creator_or_copyright_holder": creator[:160],
            "license": lic_info[0],
            "license_reference_url": (meta.get("LicenseUrl") or {}).get("value") or lic_info[1],
            "attribution_requirements": lic_info[2],
        })
    return candidates


def search_openverse(query: str, limit: int = 8) -> list[dict]:
    params = urllib.parse.urlencode({
        "q": query,
        "license_type": "commercial,modification",
        "page_size": str(limit),
    })
    data = _fetch_json(f"https://api.openverse.org/v1/images/?{params}")
    candidates = []
    for item in data.get("results", []):
        lic_code = (item.get("license") or "").lower()
        lic_info = ALLOWED_OPENVERSE_LICENSES.get(lic_code)
        if not lic_info:
            continue
        direct_url = item.get("url")
        if not direct_url:
            continue
        creator = (item.get("creator") or "Openverse contributor").strip()
        lic_ver = (item.get("license_version") or "").strip()
        lic_label = lic_info[0] if lic_code in ("cc0", "pdm") or not lic_ver else f"{lic_info[0]} {lic_ver}"
        candidates.append({
            "source_platform": "openverse",
            "original_source_url": item.get("foreign_landing_url") or direct_url,
            "direct_image_url": direct_url,
            "creator_or_copyright_holder": creator[:160],
            "license": lic_label,
            "license_reference_url": item.get("license_url") or lic_info[1],
            "attribution_requirements": lic_info[2],
        })
    return candidates


def validate_and_sanitize(raw_bytes: bytes) -> tuple[bytes, dict]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw_bytes)) as img:
                width, height = img.size
                if max(width, height) > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("too_many_pixels")
                if max(width, height) < MIN_IMAGE_SIDE:
                    raise ValueError("too_small")
                if getattr(img, "n_frames", 1) != 1:
                    raise ValueError("multiple_frames")
                img.load()
                transposed = ImageOps.exif_transpose(img)
                if max(transposed.size) > 1280:
                    transposed.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
                rgb = transposed.convert("RGB")
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=88, optimize=True)
                sanitized_bytes = buf.getvalue()
                dhash = compute_dhash(rgb)
                final_w, final_h = rgb.size
    except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("invalid_image") from exc

    return sanitized_bytes, {
        "image_checksum": hashlib.sha256(raw_bytes).hexdigest(),
        "derived_checksum": hashlib.sha256(sanitized_bytes).hexdigest(),
        "width": final_w,
        "height": final_h,
        "format": "JPEG",
        "dhash": dhash,
    }


def _load_existing_manifest(manifest_path: Path) -> list[dict]:
    if not manifest_path.is_file():
        return []
    with manifest_path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_manifest(manifest_path: Path, rows: list[dict]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=manifest_path.parent,
        prefix="external_manifest_",
        suffix=".tmp",
        delete=False,
    ) as handle:
        tmp = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=EXTERNAL_MANIFEST_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            tmp.replace(manifest_path)
        finally:
            if tmp.exists():
                tmp.unlink()


def collect_external(
    root: Path = DEFAULT_ROOT,
    max_distinct_items: int = 24,
    search_fns: tuple = (search_wikimedia, search_openverse),
    download_fn=_download_bytes,
) -> dict:
    manifest_path = root / "manifests" / "external_manifest.csv"
    rows = _load_existing_manifest(manifest_path)
    seen_urls = {r["direct_image_url"] for r in rows}
    seen_hashes = {r["image_checksum"] for r in rows}
    seen_dhashes = {r["dhash"] for r in rows}
    total_bytes = sum(
        (root / "originals" / "supplementary" / r["category"] / f"{r['image_id']}.jpg").stat().st_size
        for r in rows
        if (root / "originals" / "supplementary" / r["category"] / f"{r['image_id']}.jpg").exists()
    )

    stats = {"downloaded": 0, "skipped_existing": len(rows), "duplicates": 0, "rejected": 0, "failed_downloads": 0}
    next_item_num = sum(1 for r in rows if r["physical_item_id"]) + 1
    next_img_num = len(rows) + 1
    today = date.today().isoformat()

    for category, query, target_count in CATEGORY_QUERIES:
        existing_cat_count = sum(1 for r in rows if r["category"] == category)
        needed = max(0, target_count - existing_cat_count)
        if needed == 0:
            continue

        candidates: list[dict] = []
        for fn in search_fns:
            try:
                candidates.extend(fn(query, limit=max(6, needed * 4)))
            except Exception:
                stats["failed_downloads"] += 1

        collected_for_cat = 0
        for cand in candidates:
            if collected_for_cat >= needed or total_bytes >= MAX_COLLECTION_BYTES:
                break
            if cand["direct_image_url"] in seen_urls:
                continue
            try:
                raw_bytes = download_fn(cand["direct_image_url"])
                sanitized_bytes, meta = validate_and_sanitize(raw_bytes)
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
                stats["failed_downloads"] += 1
                continue
            except ValueError:
                stats["rejected"] += 1
                continue

            if meta["image_checksum"] in seen_hashes or meta["dhash"] in seen_dhashes:
                stats["duplicates"] += 1
                continue

            seen_urls.add(cand["direct_image_url"])
            seen_hashes.add(meta["image_checksum"])
            seen_dhashes.add(meta["dhash"])

            image_id = f"ext-{next_img_num:04d}"
            next_img_num += 1
            if next_item_num <= max_distinct_items:
                physical_item_id = f"ext-itm-{next_item_num:04d}"
                next_item_num += 1
                role = "supplementary_gallery"
            else:
                physical_item_id = ""
                role = "supplementary_distractor"

            ext = ".jpg"
            orig_dir = root / "originals" / "external" / cand["source_platform"]
            orig_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            orig_path = orig_dir / f"{image_id}{ext}"
            if not orig_path.exists():
                orig_path.write_bytes(raw_bytes)

            supp_dir = root / "originals" / "supplementary" / category
            supp_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            supp_path = supp_dir / f"{image_id}.jpg"
            if not supp_path.exists():
                supp_path.write_bytes(sanitized_bytes)

            total_bytes += len(raw_bytes) + len(sanitized_bytes)
            rows.append({
                "image_id": image_id,
                "physical_item_id": physical_item_id,
                "category": category,
                "source_platform": cand["source_platform"],
                "original_source_url": cand["original_source_url"],
                "direct_image_url": cand["direct_image_url"],
                "creator_or_copyright_holder": cand["creator_or_copyright_holder"],
                "license": cand["license"],
                "license_reference_url": cand["license_reference_url"],
                "attribution_requirements": cand["attribution_requirements"],
                "download_date": today,
                **meta,
                "image_role": role,
                "source_type": "licensed_public",
                "same_item_identity_verification_status": "single_view_unverified_same_item",
                "evaluation_suitability": "text_to_image_and_distractor_only",
            })
            stats["downloaded"] += 1
            collected_for_cat += 1

    _write_manifest(manifest_path, rows)
    stats["total_external_images"] = len(rows)
    stats["total_bytes"] = total_bytes
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--max-distinct-items", type=int, default=24)
    args = parser.parse_args()
    stats = collect_external(args.root, args.max_distinct_items)
    print("External collection summary:", json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
