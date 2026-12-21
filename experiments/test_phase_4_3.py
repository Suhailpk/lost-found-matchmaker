"""Comprehensive tests for Phase 4.3 preprocessing, annotation, partitioning, and validation."""
from __future__ import annotations

import csv
import hashlib
import io
import unicodedata
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from experiments import dataset_pipeline as dp
from experiments import preprocess_images as prep


def _write_png_or_jpeg(path: Path, size: tuple[int, int] = (800, 600), color=(40, 80, 120), fmt="PNG") -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    with Image.new("RGB", size, color) as img:
        exif = img.getexif()
        exif[274] = 1  # Orientation tag
        buf = io.BytesIO()
        img.save(buf, format=fmt, exif=exif)
        data = buf.getvalue()
    path.write_bytes(data)
    return data


class PreprocessImagesTests(unittest.TestCase):
    def test_sanitize_preserves_aspect_ratio_and_strips_metadata(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src.jpg"
            dst = root / "dst.jpg"
            _write_png_or_jpeg(src, size=(2000, 1000), fmt="JPEG")
            src_info = prep.inspect_and_validate_image(src)
            self.assertTrue(src_info["has_metadata"])

            out_info = prep.sanitize_image(src, dst, output_format="JPEG", max_side=1600)
            self.assertFalse(out_info["has_metadata"])
            self.assertEqual((out_info["width"], out_info["height"]), (1600, 800))


class Phase43PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "v01"
        (self.root / "manifests").mkdir(parents=True)
        (self.root / "private_ground_truth").mkdir(parents=True)

        # Create staged personal photos (gallery + independent query) + reserve sandals
        g_bytes = _write_png_or_jpeg(self.root / "originals" / "staged" / "itm-0015_gallery_01.png", (640, 480), (10, 20, 30))
        q_bytes = _write_png_or_jpeg(self.root / "originals" / "staged" / "itm-0015_query_01.png", (640, 480), (200, 50, 50))
        s_bytes = _write_png_or_jpeg(self.root / "originals" / "reserve" / "sandals" / "s1.png", (640, 480), (100, 70, 40))

        local_rows = [
            {
                "image_id": "itm-0015_gallery_01",
                "item_id": "itm-0015",
                "zip_item": "wallet",
                "category": "wallets",
                "role": "gallery",
                "source_type": "staged_personal",
                "raw_source_path": "originals/local_zip_raw/wallet_g.webp",
                "raw_sha256": hashlib.sha256(g_bytes).hexdigest(),
                "derived_relative_path": "originals/staged/itm-0015_gallery_01.png",
                "derived_sha256": hashlib.sha256(g_bytes).hexdigest(),
                "width": "640",
                "height": "480",
                "format": "PNG",
                "dhash": "0000000000000000",
                "rights_status": "pending",
                "privacy_reviewed": "pending",
                "import_status": "imported_pending_review",
                "notes": "",
            },
            {
                "image_id": "itm-0015_query_01",
                "item_id": "itm-0015",
                "zip_item": "wallet",
                "category": "wallets",
                "role": "independent_query",
                "source_type": "staged_personal",
                "raw_source_path": "originals/local_zip_raw/wallet_q.webp",
                "raw_sha256": hashlib.sha256(q_bytes).hexdigest(),
                "derived_relative_path": "originals/staged/itm-0015_query_01.png",
                "derived_sha256": hashlib.sha256(q_bytes).hexdigest(),
                "width": "640",
                "height": "480",
                "format": "PNG",
                "dhash": "ffffffffffffffff",
                "rights_status": "pending",
                "privacy_reviewed": "pending",
                "import_status": "imported_pending_review",
                "notes": "",
            },
            {
                "image_id": "reserve-sandals_s1",
                "item_id": "reserve-sandals",
                "zip_item": "sandals",
                "category": "footwear",
                "role": "reserve",
                "source_type": "staged_personal",
                "raw_source_path": "originals/local_zip_raw/s1.webp",
                "raw_sha256": hashlib.sha256(s_bytes).hexdigest(),
                "derived_relative_path": "originals/reserve/sandals/s1.png",
                "derived_sha256": hashlib.sha256(s_bytes).hexdigest(),
                "width": "640",
                "height": "480",
                "format": "PNG",
                "dhash": "1111111111111111",
                "rights_status": "pending",
                "privacy_reviewed": "pending",
                "import_status": "imported_pending_review",
                "notes": "",
            },
        ]
        with (self.root / "manifests" / "local_import_manifest.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(local_rows[0].keys()))
            w.writeheader()
            w.writerows(local_rows)

        # Create 2 external images (1 valid, 1 missing license -> quarantined)
        e1 = _write_png_or_jpeg(self.root / "originals" / "supplementary" / "books" / "ext-0001.jpg", (640, 480), (15, 90, 20), fmt="JPEG")
        e2 = _write_png_or_jpeg(self.root / "originals" / "supplementary" / "books" / "ext-0002.jpg", (640, 480), (80, 15, 90), fmt="JPEG")
        ext_fields = [
            "image_id", "physical_item_id", "category", "source_platform",
            "original_source_url", "direct_image_url", "creator_or_copyright_holder",
            "license", "license_reference_url", "attribution_requirements",
            "download_date", "image_checksum", "derived_checksum",
            "width", "height", "format", "dhash", "image_role", "source_type",
            "same_item_identity_verification_status", "evaluation_suitability",
        ]
        ext_rows = [
            {
                "image_id": "ext-0001",
                "physical_item_id": "ext-itm-0001",
                "category": "books",
                "source_platform": "wikimedia_commons",
                "original_source_url": "https://commons.wikimedia.org/wiki/File:Book1.jpg",
                "direct_image_url": "https://example.test/book1.jpg",
                "creator_or_copyright_holder": "Alice",
                "license": "CC0 1.0 1.0",
                "license_reference_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "attribution_requirements": "None",
                "download_date": "2026-12-20",
                "image_checksum": hashlib.sha256(e1).hexdigest(),
                "derived_checksum": hashlib.sha256(e1).hexdigest(),
                "width": "640",
                "height": "480",
                "format": "JPEG",
                "dhash": "aaaa0000aaaa0000",
                "image_role": "supplementary_gallery",
                "source_type": "licensed_public",
                "same_item_identity_verification_status": "single_view_unverified_same_item",
                "evaluation_suitability": "text_to_image_and_distractor_only",
            },
            {
                "image_id": "ext-0002",
                "physical_item_id": "ext-itm-0002",
                "category": "books",
                "source_platform": "openverse",
                "original_source_url": "",
                "direct_image_url": "https://example.test/book2.jpg",
                "creator_or_copyright_holder": "",
                "license": "",
                "license_reference_url": "",
                "attribution_requirements": "",
                "download_date": "2026-12-20",
                "image_checksum": hashlib.sha256(e2).hexdigest(),
                "derived_checksum": hashlib.sha256(e2).hexdigest(),
                "width": "640",
                "height": "480",
                "format": "JPEG",
                "dhash": "5555000055550000",
                "image_role": "supplementary_gallery",
                "source_type": "licensed_public",
                "same_item_identity_verification_status": "single_view_unverified_same_item",
                "evaluation_suitability": "text_to_image_and_distractor_only",
            },
        ]
        with (self.root / "manifests" / "external_manifest.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=ext_fields)
            w.writeheader()
            w.writerows(ext_rows)

    def _populate_valid_annotations(self):
        items = dp._read_csv_if_exists(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS)
        for item in items:
            item["primary_colour"] = "brown"
            item["shape"] = "rectangular"
            item["description_en"] = f"Sample {item['item_id']}"
            item["description_ml"] = unicodedata.normalize("NFC", "തവിട്ട് നിറത്തിലുള്ള വസ്തു")
        dp._atomic_write_csv(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS, items)
        part = {r["item_id"]: r["partition"] for r in items}

        queries = [
            {
                "query_id": "q-1",
                "query_modality": "image",
                "language": "n/a",
                "search_description": "",
                "query_image_id": "itm-0015_query_01",
                "selected_location": "Bus Bay",
                "selected_date_from": "",
                "selected_date_until": "",
                "include_unknown_dates": "true",
                "query_classification": "positive",
                "scenario": "image_only",
                "partition": part["itm-0015"],
                "source_cohort": "primary_staged",
                "dataset_version": "v01",
            },
            {
                "query_id": "q-2",
                "query_modality": "text",
                "language": "ml",
                "search_description": unicodedata.normalize("NFC", "തവിട്ട് വാലറ്റ്"),
                "query_image_id": "",
                "selected_location": "",
                "selected_date_from": "",
                "selected_date_until": "",
                "include_unknown_dates": "true",
                "query_classification": "negative",
                "scenario": "absent_item",
                "partition": "heldout",
                "source_cohort": "synthetic_negative",
                "dataset_version": "v01",
            },
        ]
        answers = [
            {
                "query_id": "q-1",
                "expected_item_ids": "itm-0015",
                "expected_no_match": "false",
                "ground_truth_source_cohort": "primary_staged",
                "evaluation_notes": "Valid image query",
            },
            {
                "query_id": "q-2",
                "expected_item_ids": "",
                "expected_no_match": "true",
                "ground_truth_source_cohort": "synthetic_negative",
                "evaluation_notes": "Absent negative",
            },
        ]
        dp._atomic_write_csv(self.root / "manifests" / "queries.csv", dp.QUERY_FIELDS, queries)
        dp._atomic_write_csv(self.root / "private_ground_truth" / "answers.csv", dp.ANSWER_FIELDS, answers)

    def test_quarantine_init_preserves_edits_and_validates_readiness(self):
        q_res = dp.apply_external_quarantine(self.root, quarantine_reasons={})
        self.assertEqual(q_res["approved_pilot"], 1)
        self.assertEqual(q_res["quarantined"], 1)
        self.assertTrue((self.root / "originals" / "quarantine" / "ext-0002.jpg").is_file())

        dp.init_annotations(self.root)
        dp.assign_partitions(self.root, seed=42)
        self._populate_valid_annotations()

        # Re-running init_annotations must preserve manual English/Malayalam descriptions
        dp.init_annotations(self.root)
        items_after = dp._read_csv_if_exists(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS)
        self.assertTrue(all(r["description_en"].startswith("Sample ") for r in items_after))
        self.assertTrue(all(r["description_ml"] for r in items_after))

        report = dp.validate_dataset(self.root)
        self.assertTrue(report["status_flags"]["validated"], report["errors"])
        self.assertTrue(report["status_flags"]["ready_for_pilot_experimentation"])
        self.assertTrue(report["status_flags"]["privacy_review_pending"])
        self.assertFalse(report["status_flags"]["ready_for_final_evaluation"])

        # Same-item grouping: gallery and query of itm-0015 share partition
        imgs = dp._read_csv_if_exists(self.root / "manifests" / "images.csv", dp.IMAGE_FIELDS)
        itm15_parts = {r["partition"] for r in imgs if r["item_id"] == "itm-0015"}
        self.assertEqual(len(itm15_parts), 1)

    def test_validation_catches_leakage_non_nfc_missing_files_and_bad_roles(self):
        dp.apply_external_quarantine(self.root, quarantine_reasons={})
        dp.init_annotations(self.root)
        dp.assign_partitions(self.root, seed=42)
        self._populate_valid_annotations()

        # 1. Inject non-NFC Malayalam (കോ decomposes under NFD), partition leakage, bad role, missing image
        items = dp._read_csv_if_exists(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS)
        items[0]["description_ml"] = unicodedata.normalize("NFD", "കോഴി വാലറ്റ്")
        dp._atomic_write_csv(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS, items)

        imgs = dp._read_csv_if_exists(self.root / "manifests" / "images.csv", dp.IMAGE_FIELDS)
        for img in imgs:
            if img["image_id"] == "ext-0001":
                img["role"] = "independent_query"
            if img["image_id"] == "itm-0015_query_01":
                img["partition"] = "heldout" if items[0]["partition"] == "calibration" else "calibration"
        dp._atomic_write_csv(self.root / "manifests" / "images.csv", dp.IMAGE_FIELDS, imgs)

        # Delete sanitized file to trigger missing image error
        (self.root / "sanitized" / "gallery" / "itm-0015_gallery_01.jpg").unlink()

        report = dp.validate_dataset(self.root)
        self.assertFalse(report["status_flags"]["validated"])
        err_text = "\n".join(report["errors"])
        self.assertIn("non_nfc_malayalam", err_text)
        self.assertIn("single_view_external_cannot_be_independent_query", err_text)
        self.assertIn("same_item_split_leakage", err_text)
        self.assertIn("invalid_image_file:itm-0015_gallery_01", err_text)

    def test_validation_catches_duplicate_ids_ground_truth_and_gallery_query_leak(self):
        dp.apply_external_quarantine(self.root, quarantine_reasons={})
        dp.init_annotations(self.root)
        dp.assign_partitions(self.root, seed=42)
        self._populate_valid_annotations()

        items = dp._read_csv_if_exists(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS)
        items.append(dict(items[0]))  # Duplicate item_id
        dp._atomic_write_csv(self.root / "manifests" / "items.csv", dp.ITEM_FIELDS, items)

        # Ground-truth inconsistency + gallery-as-query checksum leak
        answers = dp._read_csv_if_exists(self.root / "private_ground_truth" / "answers.csv", dp.ANSWER_FIELDS)
        answers[1]["expected_item_ids"] = "itm-0015"  # expected_no_match is true
        dp._atomic_write_csv(self.root / "private_ground_truth" / "answers.csv", dp.ANSWER_FIELDS, answers)

        queries = dp._read_csv_if_exists(self.root / "manifests" / "queries.csv", dp.QUERY_FIELDS)
        queries[0]["query_image_id"] = "itm-0015_gallery_01"
        dp._atomic_write_csv(self.root / "manifests" / "queries.csv", dp.QUERY_FIELDS, queries)

        report = dp.validate_dataset(self.root)
        self.assertFalse(report["status_flags"]["validated"])
        err_text = "\n".join(report["errors"])
        self.assertIn("duplicate_or_missing_item_id", err_text)
        self.assertIn("no_match_cannot_have_expected_items", err_text)
        self.assertIn("gallery_image_used_as_query", err_text)

    def test_invalid_utf8_and_malformed_csv_raise(self):
        bad_csv = self.root / "manifests" / "items.csv"
        bad_csv.write_bytes(b"\xff\xfe\x00\x00")
        with self.assertRaises(ValueError):
            dp.validate_dataset(self.root)

        bad_csv.write_text("wrong,header\n1,2\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            dp.validate_dataset(self.root)


if __name__ == "__main__":
    unittest.main()
