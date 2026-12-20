"""Core Django & PostgreSQL validation/security tests for Phase 4.12 (`image_image.py`).

Runs inside core `.venv` (no NumPy/PyTorch) against PostgreSQL 16.
"""
from __future__ import annotations

import builtins
import io
import os
import stat
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from audit.models import AuditLog
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import ItemImage, LostReport
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import CandidateFilter, InvalidCandidateScopeError
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.encoders import ModelRecipeError
from matching.image_image import (
    EvaluationPhotoRecord,
    InvalidQueryImageError,
    check_evaluation_pair_independence,
    search_image_to_image,
)
from matching.image_preprocessing import (
    ImagePreprocessingError,
    MAX_IMAGE_BYTES,
    ephemeral_query_image_file,
    read_safe_image_file,
)
from matching.models import ItemEmbedding
from matching.similarity import MissingNumPyError

User = get_user_model()


def _pil_bytes(img: Image.Image, fmt: str = "PNG", **save_kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


class ImageToImageCoreDjangoTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.owner = User.objects.create_user("i2i_owner", "i2iowner@example.test", "pass-1234")
        cls.other_user = User.objects.create_user("i2i_other", "i2iother@example.test", "pass-1234")
        cls.inactive_user = User.objects.create_user(
            "i2i_inactive", "i2iinactive@example.test", "pass-1234", is_active=False
        )
        cls.model_version, _ = register_model_version()

    def _create_listed_item(self, *, with_approved_photo=True, desc_en="Brown leather wallet"):
        item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.item.category.pk,
            custody_location_id=self.location.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=self.location.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en=desc_en,
            description_ml="തവിട്ട് വാലറ്റ്",
        )
        img = None
        if with_approved_photo:
            raw = image_services.add_found_image(
                actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=io.BytesIO(picture())
            )
            prep = image_services.prepare_found_image_preview(
                actor=self.staff, organization_id=self.org.pk, image_id=raw.pk
            )
            img = image_services.approve_found_image(
                actor=self.staff, organization_id=self.org.pk, image_id=prep.pk, preview_token=prep.preview_token
            )
            rev = publication.request_publication(
                actor=self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                description_en=desc_en,
                description_ml="തവിട്ട് വാലറ്റ്",
                sensitive=False,
                reviewed=True,
            )
            publication.publish(
                actor=self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                sensitive=False,
                reviewed=True,
            )
        else:
            rev = publication.request_publication(
                actor=self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                description_en=desc_en,
                description_ml="തവിട്ട് വാലറ്റ്",
                sensitive=True,
                reviewed=True,
            )
            publication.approve_photo_exception(
                actor=self.unassigned_admin,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                reason="privacy",
            )
            publication.publish(
                actor=self.unassigned_admin,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                sensitive=True,
                reviewed=True,
            )
        item.refresh_from_db()
        return item, img

    def test_valid_image_variants_short_circuit_empty_and_no_signals_without_torch(self):
        self.assertNotIn("torch", sys.modules)
        self.assertNotIn("transformers", sys.modules)

        exif = Image.Exif()
        exif[274] = 6  # Orientation rotate 270
        variants = {
            "jpeg": _pil_bytes(Image.new("RGB", (240, 180), (40, 90, 180)), fmt="JPEG"),
            "png": _pil_bytes(Image.new("RGB", (200, 200), (80, 140, 60)), fmt="PNG"),
            "grayscale": _pil_bytes(Image.new("L", (160, 160), 120), fmt="PNG"),
            "rgba": _pil_bytes(Image.new("RGBA", (150, 150), (20, 40, 200, 128)), fmt="PNG"),
            "exif_rotated": _pil_bytes(Image.new("RGB", (180, 120), (200, 40, 40)), fmt="JPEG", exif=exif),
            "nonsquare": _pil_bytes(Image.new("RGB", (320, 90), (50, 50, 50)), fmt="JPEG"),
            "small": _pil_bytes(Image.new("RGB", (24, 24), (10, 20, 30)), fmt="PNG"),
        }

        for label, payload in variants.items():
            with self.subTest(variant=label):
                res = search_image_to_image(
                    self.owner,
                    io.BytesIO(payload) if label == "jpeg" else payload,
                    CandidateFilter(location_ids=[self.location.public_id]),
                )
                self.assertEqual(res.status, "empty_candidates")
                self.assertEqual(res.ranked, ())

        # Empty gallery returned, photo-exception & unembedded items produce typed no_image_signals
        self._create_listed_item(with_approved_photo=False, desc_en="No photo wallet")
        self._create_listed_item(with_approved_photo=True, desc_en="Unembedded bottle")
        res_nosig = search_image_to_image(
            self.owner,
            variants["rgba"],
            CandidateFilter(location_ids=[self.location.public_id]),
        )
        self.assertEqual(res_nosig.status, "no_image_signals")
        self.assertTrue(res_nosig.diagnostics.query_had_alpha_flattened)
        self.assertEqual(res_nosig.diagnostics.candidates_without_preview_count, 1)
        self.assertEqual(res_nosig.diagnostics.missing_embedding_count, 1)

    def test_invalid_inputs_path_rejection_decompression_bomb_symlink_and_temp_perms(self):
        filt = CandidateFilter(location_ids=[self.location.public_id])

        # Never accept arbitrary file path strings or Path objects from callers
        with self.assertRaises(InvalidQueryImageError) as ctx_str:
            search_image_to_image(self.owner, "/etc/passwd", filt)  # type: ignore[arg-type]
        self.assertEqual(ctx_str.exception.failure_code, "invalid_source")

        with self.assertRaises(InvalidQueryImageError) as ctx_path:
            search_image_to_image(self.owner, Path("/tmp/test.jpg"), filt)  # type: ignore[arg-type]
        self.assertEqual(ctx_path.exception.failure_code, "invalid_source")

        # Empty, corrupt, WebP, oversized >8 MiB, >6000px side, animated GIF/PNG
        webp_bytes = _pil_bytes(Image.new("RGB", (64, 64), (1, 2, 3)), fmt="WEBP")
        oversized_bytes = b"\xff\xd8\xff" + b"\x00" * (MAX_IMAGE_BYTES + 10)
        wide_png = _pil_bytes(Image.new("RGB", (6001, 10), (1, 2, 3)), fmt="PNG")
        animated_png = io.BytesIO()
        Image.new("RGB", (32, 32), (1, 2, 3)).save(
            animated_png,
            format="PNG",
            save_all=True,
            append_images=[Image.new("RGB", (32, 32), (4, 5, 6))],
        )

        bad_cases = [
            ("empty_image", b""),
            ("corrupt_image", b"not-an-image-at-all"),
            ("corrupt_image", webp_bytes),  # Rejected by formats=("JPEG", "PNG") plugin allowlist
            ("file_too_large", oversized_bytes),
            ("dimensions_too_large", wide_png),
            ("animated_image_unsupported", animated_png.getvalue()),
        ]
        for expected_code, payload in bad_cases:
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(InvalidQueryImageError) as ctx:
                    search_image_to_image(self.owner, payload, filt)
                self.assertEqual(ctx.exception.failure_code, expected_code)

        # Decompression bomb guard check (override Image.MAX_IMAGE_PIXELS inside test via low side*side mock)
        normal_png = _pil_bytes(Image.new("RGB", (100, 100), (10, 20, 30)), fmt="PNG")
        with patch("matching.image_preprocessing.Image.open", side_effect=Image.DecompressionBombError("boom")):
            with self.assertRaises(InvalidQueryImageError) as ctx_bomb:
                search_image_to_image(self.owner, normal_png, filt)
            self.assertEqual(ctx_bomb.exception.failure_code, "decompression_bomb")

        # Symlink & path traversal checks in read_safe_image_file + 0700/0600 temp file permissions
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            target = troot / "real.jpg"
            target.write_bytes(picture())
            link = troot / "sym.jpg"
            link.symlink_to(target)
            with self.assertRaises(ImagePreprocessingError) as ctx_sym:
                read_safe_image_file(link, allowed_root=troot)
            self.assertEqual(ctx_sym.exception.failure_code, "unsafe_path")

            q_spool = troot / "q_spool"
            q_spool.mkdir(mode=0o755)
            with ephemeral_query_image_file(normal_png, temp_root=q_spool) as tmp_path:
                self.assertNotEqual(tmp_path.parent, q_spool)
                dir_mode = stat.S_IMODE(tmp_path.parent.stat().st_mode)
                file_mode = stat.S_IMODE(tmp_path.stat().st_mode)
                self.assertEqual(dir_mode, 0o700)
                self.assertEqual(file_mode, 0o600)
            self.assertEqual(stat.S_IMODE(q_spool.stat().st_mode), 0o755)
            self.assertEqual(list(q_spool.iterdir()), [])

    def test_auth_recipe_missing_numpy_and_duplicate_evaluation_guards(self):
        with self.assertRaises(PermissionDenied):
            search_image_to_image(
                self.inactive_user,
                picture(),
                CandidateFilter(location_ids=[self.location.public_id]),
            )

        report = lost_reports.create_lost_report(
            actor=self.owner, category_id=self.item.category.pk, description_en="Lost wallet"
        )
        lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.location.pk)
        report = lost_reports.open_lost_report(actor=self.owner, report_id=report.pk)
        with self.assertRaises(InvalidCandidateScopeError):
            search_image_to_image(self.other_user, picture(), CandidateFilter(), report_id=report.public_id)

        with self.assertRaises(ModelRecipeError):
            search_image_to_image(
                self.owner,
                picture(),
                CandidateFilter(location_ids=[self.location.public_id]),
                recipe_code="unknown-recipe",
            )

        # Ready gallery embedding + mocked query encoding in core .venv without NumPy fails with MissingNumPyError
        _, img = self._create_listed_item(with_approved_photo=True, desc_en="Ready wallet")
        unit = [0.0] * 512
        unit[0] = 1.0
        refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: unit)
        self.assertEqual(ItemEmbedding.objects.filter(image=img, status=ItemEmbedding.Status.READY).count(), 1)

        real_import = builtins.__import__

        def block_numpy(name, *args, **kwargs):
            if name == "numpy" or name.startswith("numpy."):
                raise ImportError("Simulated core .venv without numpy")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=block_numpy):
            with self.assertRaises((MissingNumPyError, ImportError)):
                search_image_to_image(
                    self.owner,
                    picture(),
                    CandidateFilter(location_ids=[self.location.public_id]),
                )

        # Duplicate-source / transformed same-source evaluation exclusion rules
        g = EvaluationPhotoRecord(
            image_id="img-g1", item_id="itm-1", original_capture_id="cap-100",
            source_image_id="src-g1", source_sha256="a" * 64, sanitized_sha256="b" * 64,
            partition="calibration",
        )
        ok_indep, reason_indep = check_evaluation_pair_independence(
            EvaluationPhotoRecord(
                image_id="img-q1", item_id="itm-1", original_capture_id="cap-101",
                source_image_id="src-q1", source_sha256="c" * 64, sanitized_sha256="d" * 64,
                partition="calibration",
            ),
            g,
        )
        self.assertTrue(ok_indep)
        self.assertIsNone(reason_indep)

        for reason_expected, bad_q in [
            ("identical_image_id", EvaluationPhotoRecord(image_id="img-g1", item_id="itm-1", original_capture_id="cap-109", source_image_id="src-9", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration")),
            ("same_capture_identity", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-100", source_image_id="src-9", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration")),
            ("identical_source_sha256", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-109", source_image_id="src-9", source_sha256="a" * 64, sanitized_sha256="d" * 64, partition="calibration")),
            ("identical_derivative_sha256", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-109", source_image_id="src-9", source_sha256="c" * 64, sanitized_sha256="b" * 64, partition="calibration")),
            ("derived_transformation", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-109", source_image_id="src-9", source_sha256="c" * 64, sanitized_sha256="d" * 64, derived_from_image_id="img-g1", partition="calibration")),
        ]:
            ok, reason = check_evaluation_pair_independence(bad_q, g)
            self.assertFalse(ok)
            self.assertEqual(reason, reason_expected)

        self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
        self.assertEqual(LostReport.objects.filter(pk=report.pk).count(), 1)
