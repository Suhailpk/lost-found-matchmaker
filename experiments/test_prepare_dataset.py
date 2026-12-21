import csv
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from experiments import prepare_dataset as capture


class CapturePreparationTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "v01"
        self.plan = capture.prepare(self.root)
        self.staged = self.root / "originals" / "staged"

    def confirm_slots(self, slots):
        with self.plan.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        for row in rows:
            if (row["item_id"], row["slot"]) in slots:
                row["rights_status"] = "approved"
                row["rights_basis"] = "own_capture"
                row["privacy_reviewed"] = "yes"
                row["capture_condition"] = "synthetic test"
                if row["slot"].startswith("query"):
                    row["independent_capture"] = "yes"
        with self.plan.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=capture.PLAN_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def image(self, item, slot, color=(0, 0, 0), extension="png"):
        path = self.staged / f"{item}_{slot}.{extension}"
        with Image.new("RGB", (640, 32), color) as image:
            image.save(path)
        return path

    def check(self):
        output = StringIO()
        with redirect_stdout(output):
            result = capture.check(self.root)
        return result, output.getvalue()

    def manifest(self):
        with (self.root / "manifests" / "capture_manifest.csv").open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def test_prepare_is_idempotent_and_preserves_edits(self):
        self.confirm_slots({("itm-0001", "gallery_01")})
        before = self.plan.read_bytes()
        self.assertEqual(capture.prepare(self.root), self.plan)
        self.assertEqual(self.plan.read_bytes(), before)
        self.assertEqual(len(capture.read_plan(self.root)), 90)

    def test_empty_workspace_remains_incomplete(self):
        result, output = self.check()
        self.assertFalse(result)
        self.assertIn("Gallery photos ready: 0/30", output)
        self.assertEqual(self.manifest(), [])

    def test_confirmed_photos_have_metadata_and_hashes(self):
        slots = {("itm-0001", "gallery_01"), ("itm-0001", "query_01")}
        self.confirm_slots(slots)
        self.image("itm-0001", "gallery_01")
        self.image("itm-0001", "query_01", (1, 2, 3))
        result, output = self.check()
        self.assertFalse(result)
        self.assertIn("Items with gallery and independent query: 1/30", output)
        rows = self.manifest()
        self.assertEqual({row["capture_status"] for row in rows}, {"ready"})
        self.assertEqual(len({row["checksum_sha256"] for row in rows}), 2)
        self.assertTrue(all(row["format"] == "PNG" and row["width"] == "640" for row in rows))

    def test_byte_duplicate_and_missing_confirmation_are_reported(self):
        gallery = self.image("itm-0001", "gallery_01")
        (self.staged / "itm-0001_query_01.png").write_bytes(gallery.read_bytes())
        self.image("itm-0002", "gallery_01", (1, 0, 0))
        result, output = self.check()
        self.assertFalse(result)
        self.assertIn("duplicate_bytes: 2", output)
        self.assertIn("missing_permission_privacy_or_capture_confirmation: 1", output)

    def test_invalid_mislabeled_and_oversized_files_are_rejected(self):
        (self.staged / "itm-0001_gallery_01.jpg").write_bytes(b"broken")
        path = self.image("itm-0001", "query_01")
        path.rename(path.with_suffix(".jpg"))
        (self.staged / "itm-0001_query_02.png").write_bytes(b"a" * (capture.MAX_IMAGE_BYTES + 1))
        result, output = self.check()
        self.assertFalse(result)
        for code in ("invalid_image: 1", "extension_mismatch: 1", "too_large: 1"):
            self.assertIn(code, output)
        self.assertEqual(self.manifest(), [])

    def test_unexpected_and_symlinked_file_never_count(self):
        (self.staged / "unplanned.png").write_bytes(b"test")
        external = self.root / "outside.png"
        external.write_bytes(b"test")
        (self.staged / "itm-0001_gallery_01.png").symlink_to(external)
        result, output = self.check()
        self.assertFalse(result)
        self.assertIn("unexpected_file_or_name: 1", output)
        self.assertIn("non_regular_file: 1", output)
        self.assertEqual(self.manifest(), [])

    def test_alternate_extensions_do_not_create_duplicate_slot(self):
        slot = ("itm-0001", "gallery_01")
        self.confirm_slots({slot})
        self.image(*slot, color=(1, 2, 3))
        self.image(*slot, color=(4, 5, 6), extension="jpg")
        result, output = self.check()
        self.assertFalse(result)
        self.assertIn("duplicate_slot: 2", output)
        self.assertIn("Gallery photos ready: 0/30", output)

    def test_all_required_slots_can_pass_with_second_query_optional(self):
        slots = {(f"itm-{number:04d}", slot)
                 for number in range(1, 31) for slot in ("gallery_01", "query_01")}
        self.confirm_slots(slots)
        for number, (item, slot) in enumerate(sorted(slots), 1):
            self.image(item, slot, color=(number, 10, 20))
        result, output = self.check()
        self.assertTrue(result)
        self.assertIn("Gallery photos ready: 30/30", output)
        self.assertIn("Independent query photos ready: 30/60", output)
        self.assertEqual(len(self.manifest()), 60)


if __name__ == "__main__":
    unittest.main()
