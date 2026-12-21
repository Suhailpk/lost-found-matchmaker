"""Unit tests for local ZIP import and external licensed dataset collection."""
from __future__ import annotations

import csv
import hashlib
import io
import unittest
import urllib.error
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from experiments import collect_external_dataset as ext
from experiments import import_local_zip as local_imp


def _make_image_bytes(fmt: str = "WEBP", size: tuple[int, int] = (640, 480), color=(20, 40, 60)) -> bytes:
    buf = io.BytesIO()
    with Image.new("RGB", size, color) as img:
        img.save(buf, format=fmt)
    return buf.getvalue()


class LocalZipImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "v01"
        self.zip_path = Path(self.tmp.name) / "photos.zip"

    def _build_zip(self, entries: list[tuple[str, str, str, str, bytes]]) -> None:
        rows = []
        with zipfile.ZipFile(self.zip_path, "w") as zf:
            for src, item, slot, suggested, data in entries:
                zf.writestr(src, data)
                rows.append({
                    "source": src,
                    "item": item,
                    "suggested_slot": slot,
                    "suggested_png_name": suggested,
                    "review_status": "pending",
                    "sha256": hashlib.sha256(data).hexdigest(),
                })
            buf = io.StringIO()
            writer = csv.DictWriter(
                buf,
                fieldnames=["source", "item", "suggested_slot", "suggested_png_name", "review_status", "sha256"],
            )
            writer.writeheader()
            writer.writerows(rows)
            zf.writestr("import-map.csv", buf.getvalue())

    def test_import_converts_webp_remaps_watch_and_preserves_idempotency(self):
        b1 = _make_image_bytes("WEBP", (640, 480), (10, 20, 30))
        b2 = _make_image_bytes("WEBP", (640, 480), (50, 60, 70))
        b3 = _make_image_bytes("WEBP", (640, 480), (90, 100, 110))
        self._build_zip([
            ("proposed/watch/1.webp", "watch", "gallery_01", "itm-0023_gallery_01.png", b1),
            ("reserve/sandals/2.webp", "sandals", "reserve", "", b2),
            ("proposed/wallet/3.webp", "wallet", "gallery_01", "itm-0015_gallery_01.png", b3),
        ])

        rows = local_imp.import_local_zip(self.zip_path, self.root, exclude_sources={"proposed/wallet/3.webp"})
        self.assertEqual(len(rows), 3)
        watch_row = next(r for r in rows if r["zip_item"] == "watch")
        self.assertEqual(watch_row["item_id"], "itm-0024")
        self.assertTrue((self.root / "originals" / "staged" / "itm-0024_gallery_01.png").is_file())
        self.assertTrue((self.root / "originals" / "reserve" / "sandals" / "2.png").is_file())

        excluded_row = next(r for r in rows if r["zip_item"] == "wallet")
        self.assertEqual(excluded_row["import_status"], "excluded_privacy_or_policy")
        self.assertFalse((self.root / "originals" / "staged" / "itm-0015_gallery_01.png").exists())

        # Repeated run must preserve existing file bytes without overwriting
        staged_file = self.root / "originals" / "staged" / "itm-0024_gallery_01.png"
        before_bytes = staged_file.read_bytes()
        rows_again = local_imp.import_local_zip(self.zip_path, self.root, exclude_sources={"proposed/wallet/3.webp"})
        self.assertEqual(staged_file.read_bytes(), before_bytes)
        self.assertIn("Preserved existing derived PNG", rows_again[0]["notes"])


class ExternalCollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "v01"

    def test_collect_handles_duplicates_corrupt_failed_and_idempotency(self):
        valid_img_1 = _make_image_bytes("JPEG", (640, 480), (120, 30, 40))
        valid_img_2 = _make_image_bytes("PNG", (640, 480), (10, 180, 90))
        # Different color layout for distinct dHash
        buf3 = io.BytesIO()
        with Image.new("RGB", (640, 480), (255, 255, 255)) as img:
            for x in range(320):
                for y in range(480):
                    img.putpixel((x, y), (0, 0, 0))
            img.save(buf3, format="JPEG")
        valid_img_3 = buf3.getvalue()
        small_img = _make_image_bytes("JPEG", (100, 100), (10, 10, 10))

        url_map = {
            "https://example.test/ok1.jpg": valid_img_1,
            "https://example.test/dup.jpg": valid_img_1,
            "https://example.test/small.jpg": small_img,
            "https://example.test/corrupt.jpg": b"not-an-image",
            "https://example.test/ok2.png": valid_img_3,
            "https://example.test/ok3.jpg": valid_img_2,
        }

        def fake_search(query: str, limit: int = 8):
            if "backpack" in query:
                return [
                    {
                        "source_platform": "wikimedia_commons",
                        "original_source_url": "https://commons.wikimedia.org/wiki/File:Ok1.jpg",
                        "direct_image_url": "https://example.test/ok1.jpg",
                        "creator_or_copyright_holder": "Author 1",
                        "license": "CC0 1.0",
                        "license_reference_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                        "attribution_requirements": "None",
                    },
                    {
                        "source_platform": "wikimedia_commons",
                        "original_source_url": "https://commons.wikimedia.org/wiki/File:Dup.jpg",
                        "direct_image_url": "https://example.test/dup.jpg",
                        "creator_or_copyright_holder": "Author 1",
                        "license": "CC0 1.0",
                        "license_reference_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                        "attribution_requirements": "None",
                    },
                    {
                        "source_platform": "openverse",
                        "original_source_url": "https://example.test/fail-page",
                        "direct_image_url": "https://example.test/fail.jpg",
                        "creator_or_copyright_holder": "Author 2",
                        "license": "CC BY 4.0",
                        "license_reference_url": "https://creativecommons.org/licenses/by/4.0/",
                        "attribution_requirements": "Credit Author 2",
                    },
                    {
                        "source_platform": "openverse",
                        "original_source_url": "https://example.test/small-page",
                        "direct_image_url": "https://example.test/small.jpg",
                        "creator_or_copyright_holder": "Author 3",
                        "license": "CC BY 4.0",
                        "license_reference_url": "https://creativecommons.org/licenses/by/4.0/",
                        "attribution_requirements": "Credit Author 3",
                    },
                    {
                        "source_platform": "openverse",
                        "original_source_url": "https://example.test/corrupt-page",
                        "direct_image_url": "https://example.test/corrupt.jpg",
                        "creator_or_copyright_holder": "Author 4",
                        "license": "CC BY 4.0",
                        "license_reference_url": "https://creativecommons.org/licenses/by/4.0/",
                        "attribution_requirements": "Credit Author 4",
                    },
                    {
                        "source_platform": "openverse",
                        "original_source_url": "https://example.test/ok2-page",
                        "direct_image_url": "https://example.test/ok2.png",
                        "creator_or_copyright_holder": "Author 5",
                        "license": "CC BY 4.0",
                        "license_reference_url": "https://creativecommons.org/licenses/by/4.0/",
                        "attribution_requirements": "Credit Author 5",
                    },
                ]
            return []

        def fake_download(url: str) -> bytes:
            if url not in url_map:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return url_map[url]

        stats = ext.collect_external(
            root=self.root,
            max_distinct_items=24,
            search_fns=(fake_search,),
            download_fn=fake_download,
        )
        self.assertEqual(stats["downloaded"], 2)
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(stats["rejected"], 2)
        self.assertEqual(stats["failed_downloads"], 1)
        self.assertEqual(stats["total_external_images"], 2)

        # Repeated run skips existing URLs without re-downloading
        stats2 = ext.collect_external(
            root=self.root,
            max_distinct_items=24,
            search_fns=(fake_search,),
            download_fn=fake_download,
        )
        self.assertEqual(stats2["downloaded"], 0)
        self.assertEqual(stats2["skipped_existing"], 2)
        self.assertEqual(stats2["total_external_images"], 2)


if __name__ == "__main__":
    unittest.main()
