"""Core Django, privacy, fusion math & PG16 boundary tests for Phase 4.13 (`hybrid.py`).

Designed to run inside core `.venv` (no NumPy/PyTorch/scikit-learn required for unit &
error-boundary coverage) against PostgreSQL 16.
"""
from __future__ import annotations

import builtins
import logging
import os
import stat
import sys
import tempfile
import time
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from audit.models import AuditLog
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import LostReport
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import CandidateFilter, InvalidCandidateScopeError
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.encoders import ModelRecipeError
from matching.hybrid import (
    DEFAULT_RRF_K,
    FusionConfig,
    HybridEncoderError,
    InvalidHybridQueryError,
    NormalizationConfig,
    compute_rrf_fusion,
    compute_weighted_fusion,
    normalize_signal_score,
    resolve_query_mode,
    search_hybrid,
    validate_fusion_weights,
)
from matching.image_image import (
    EvaluationPhotoRecord,
    InvalidQueryImageError,
    check_evaluation_pair_independence,
)
from matching.image_preprocessing import (
    ImagePreprocessingError,
    ephemeral_query_image_file,
    reconcile_stale_query_temp_dirs,
    validate_temp_root,
)
from matching.models import ItemEmbedding
from organizations.models import OrganizationMembership

User = get_user_model()


class HybridPureMathAndProvenanceTests(SimpleTestCase):
    def test_weight_validation_and_normalization_strategies(self):
        normed = validate_fusion_weights({"tfidf": 0.4, "clip_text_image": 0.6})
        self.assertAlmostEqual(sum(normed.values()), 1.0, places=9)
        self.assertAlmostEqual(normed["tfidf"], 0.4, places=9)

        for bad in [
            {},
            {"unknown_signal": 1.0},
            {"tfidf": -0.1, "clip_text_image": 1.0},
            {"tfidf": float("nan")},
            {"tfidf": float("inf")},
            {"tfidf": True},
            {"tfidf": 0.0, "clip_text_image": 0.0},
        ]:
            with self.assertRaises(ValueError):
                validate_fusion_weights(bad)

        with self.assertRaises(ValueError):
            NormalizationConfig(method="invalid_norm")
        with self.assertRaises(ValueError):
            NormalizationConfig(clip_text_image_bounds=(0.4, 0.4))

        cal = NormalizationConfig(method="calibrated_piecewise")
        aff = NormalizationConfig(method="affine_cosine")
        ident = NormalizationConfig(method="identity")

        # Negative CLIP cosine preserved under identity, shifted safely under affine, clamped under calibrated.
        self.assertAlmostEqual(normalize_signal_score("clip_image_image", -0.5, ident), -0.5)
        self.assertAlmostEqual(normalize_signal_score("clip_image_image", -0.5, aff), 0.25)
        self.assertAlmostEqual(normalize_signal_score("clip_image_image", -0.5, cal), 0.0)
        # Bounds check: weak TI 0.15 maps to 0.0, strong 0.40 maps to 1.0 (no per-query min-max stretching).
        self.assertAlmostEqual(normalize_signal_score("clip_text_image", 0.15, cal), 0.0)
        self.assertAlmostEqual(normalize_signal_score("clip_text_image", 0.275, cal), 0.5)
        self.assertAlmostEqual(normalize_signal_score("clip_text_image", 0.40, cal), 1.0)

        for bad_sig, bad_val in [
            ("tfidf", -0.05),
            ("tfidf", float("nan")),
            ("tfidf", float("inf")),
            ("clip_text_image", float("-inf")),
            ("clip_image_image", 1.25),
            ("clip_image_image", False),
        ]:
            with self.assertRaises(ValueError):
                normalize_signal_score(bad_sig, bad_val, cal)

    def test_weighted_fusion_rrf_tie_breaking_and_missing_policies(self):
        id_a = UUID("00000000-0000-0000-0000-000000000001")
        id_b = UUID("00000000-0000-0000-0000-000000000002")
        id_c = UUID("00000000-0000-0000-0000-000000000003")
        raw = {
            id_a: {"tfidf": 0.35, "clip_text_image": 0.30, "clip_image_image": 0.80},
            id_b: {"tfidf": 0.70, "clip_text_image": None, "clip_image_image": None},
            id_c: {"tfidf": 0.35, "clip_text_image": 0.30, "clip_image_image": 0.80},
        }
        cal = NormalizationConfig(method="calibrated_piecewise")
        weights = {"tfidf": 0.25, "clip_text_image": 0.30, "clip_image_image": 0.45}

        # Under fixed_mode_denominator, partial item id_b (tfidf=0.70 -> 1.0) gets 0.25*1.0 = 0.25
        # and does NOT overtake full 3-signal evidence item id_a (~0.6736).
        fixed = compute_weighted_fusion(
            raw,
            active_signals=("tfidf", "clip_text_image", "clip_image_image"),
            weights=weights,
            normalization=cal,
            missing_signal_policy="fixed_mode_denominator",
        )
        self.assertGreater(fixed[id_a][0], fixed[id_b][0])
        self.assertAlmostEqual(fixed[id_b][0], 0.25, places=6)
        self.assertAlmostEqual(fixed[id_b][2], 0.25, places=6)  # coverage

        # Under require_all_active, id_b is omitted cleanly.
        req_all = compute_weighted_fusion(
            raw,
            active_signals=("tfidf", "clip_text_image", "clip_image_image"),
            weights=weights,
            normalization=cal,
            missing_signal_policy="require_all_active",
        )
        self.assertNotIn(id_b, req_all)

        # RRF hand-worked formula check & zero-TF-IDF rank omission:
        rrf_scores = {
            id_a: {"tfidf": 0.60, "clip_text_image": 0.25},  # tfidf rank 1, ti rank 2 -> 1/61 + 1/62
            id_b: {"tfidf": 0.00, "clip_text_image": 0.35},  # tfidf ignored (0.0), ti rank 1 -> 1/61
        }
        rrf_res = compute_rrf_fusion(
            rrf_scores,
            active_signals=("tfidf", "clip_text_image"),
            normalization=cal,
            rrf_k=DEFAULT_RRF_K,
        )
        self.assertAlmostEqual(rrf_res[id_a][0], (1.0 / 61.0) + (1.0 / 62.0), places=9)
        self.assertAlmostEqual(rrf_res[id_b][0], 1.0 / 61.0, places=9)
        self.assertEqual(rrf_res[id_a][2]["tfidf"], 1)
        self.assertIsNone(rrf_res[id_b][2]["tfidf"])

    def test_mode_resolution_and_strengthened_provenance_independence(self):
        self.assertEqual(resolve_query_mode("auto", query_text="blue bottle", image_source=None), "text")
        self.assertEqual(resolve_query_mode("auto", query_text=None, image_source=b"abc"), "image")
        self.assertEqual(resolve_query_mode("auto", query_text="blue", image_source=b"abc"), "combined")
        with self.assertRaises(InvalidHybridQueryError) as ctx_e:
            resolve_query_mode("auto", query_text="   ", image_source=None)
        self.assertEqual(ctx_e.exception.failure_code, "empty_query")
        with self.assertRaises(InvalidHybridQueryError):
            resolve_query_mode("text", query_text="blue", image_source=b"abc")
        with self.assertRaises(InvalidHybridQueryError):
            resolve_query_mode("image", query_text="blue", image_source=b"abc")

        g = EvaluationPhotoRecord(
            image_id="img-g",
            item_id="itm-1",
            original_capture_id="cap-g",
            source_image_id="src-g",
            source_sha256="a" * 64,
            sanitized_sha256="b" * 64,
            partition="calibration",
            perceptual_dhash="00000000000000ff",
        )
        # Independently captured pair with identical perceptual hash STILL passes (provenance governs!).
        q_similar_phash = EvaluationPhotoRecord(
            image_id="img-q",
            item_id="itm-1",
            original_capture_id="cap-q",
            source_image_id="src-q",
            source_sha256="c" * 64,
            sanitized_sha256="d" * 64,
            partition="calibration",
            perceptual_dhash="00000000000000ff",
        )
        ok, reason = check_evaluation_pair_independence(q_similar_phash, g)
        self.assertTrue(ok)
        self.assertIsNone(reason)

        # Incomplete provenance, indirect ancestry, synthetic augmentation, split mismatch, and pending status fail.
        bad_cases = [
            ("incomplete_provenance", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="", source_image_id="src-q", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration")),
            ("synthetic_augmentation_not_independent", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-q", source_image_id="src-q", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration", is_synthetic_augmentation=True)),
            ("unapproved_or_pending_provenance", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-q", source_image_id="src-q", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration", rights_status="pending")),
            ("split_mismatch", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-q", source_image_id="src-q", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="heldout")),
            ("derived_transformation", EvaluationPhotoRecord(image_id="img-q", item_id="itm-1", original_capture_id="cap-q", source_image_id="src-q", source_sha256="c" * 64, sanitized_sha256="d" * 64, partition="calibration", ancestry_ids=("mid-step", "src-g"))),
        ]
        for expected_reason, bad_rec in bad_cases:
            ok_b, reason_b = check_evaluation_pair_independence(bad_rec, g)
            self.assertFalse(ok_b)
            self.assertEqual(reason_b, expected_reason)


class HybridSecurityBoundaryAndCleanupTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.owner = User.objects.create_user("hyb_owner", "hybowner@example.test", "pass-1234")
        cls.other_user = User.objects.create_user("hyb_other", "hybother@example.test", "pass-1234")
        cls.inactive_user = User.objects.create_user("hyb_inactive", "hybinact@example.test", "pass-1234", is_active=False)
        cls.model_version, _ = register_model_version()

    def test_ephemeral_temp_isolation_unsafe_roots_cleanup_failure_and_reconciliation(self):
        png = picture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Unsafe temp roots rejected cleanly: traversal "..", symlink, file target, world-writable without sticky.
            with self.assertRaises(ImagePreprocessingError) as ctx_tr:
                validate_temp_root(root / ".." / "escape")
            self.assertEqual(ctx_tr.exception.failure_code, "unsafe_temp_root")

            real_dir = root / "real_dir"
            real_dir.mkdir(mode=0o700)
            sym_dir = root / "sym_dir"
            sym_dir.symlink_to(real_dir)
            with self.assertRaises(ImagePreprocessingError) as ctx_sy:
                validate_temp_root(sym_dir)
            self.assertEqual(ctx_sy.exception.failure_code, "unsafe_temp_root")

            reg_file = root / "not_a_dir"
            reg_file.write_bytes(b"x")
            with self.assertRaises(ImagePreprocessingError) as ctx_fd:
                validate_temp_root(reg_file)
            self.assertEqual(ctx_fd.exception.failure_code, "unsafe_temp_root")

            ww_dir = root / "ww_dir"
            ww_dir.mkdir()
            os.chmod(ww_dir, 0o777)
            try:
                with self.assertRaises(ImagePreprocessingError) as ctx_ww:
                    validate_temp_root(ww_dir)
                self.assertEqual(ctx_ww.exception.failure_code, "unsafe_temp_root")
            finally:
                os.chmod(ww_dir, 0o700)

            # Shared temp_root preserves its permissions (0o755) while creating isolated 0o700/0o600 child.
            shared_spool = root / "shared_spool"
            shared_spool.mkdir(mode=0o755)
            with ephemeral_query_image_file(png, temp_root=shared_spool) as tpath:
                self.assertNotEqual(tpath.parent, shared_spool)
                self.assertEqual(stat.S_IMODE(tpath.parent.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(tpath.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(shared_spool.stat().st_mode), 0o755)
            self.assertEqual(list(shared_spool.iterdir()), [])

            # Simulated cleanup failure logs privacy-safe diagnostic (no raw paths) and records error code.
            cleanup_codes: list[str] = []
            with self.assertLogs("matching.ephemeral", level=logging.WARNING) as cm_log:
                with patch.object(Path, "unlink", side_effect=OSError("simulated permission denied")):
                    with ephemeral_query_image_file(
                        png, temp_root=shared_spool, cleanup_diagnostics=cleanup_codes
                    ) as leaked_path:
                        held_dir = leaked_path.parent
                self.assertIn("temp_file_unlink_failed", cleanup_codes)
                self.assertNotIn(str(shared_spool), "\n".join(cm_log.output))
            # Manually remove simulated leaked file then test reconciliation of stale dirs vs active dirs.
            for child in held_dir.iterdir():
                child.unlink()
            held_dir.rmdir()

            stale_dir = shared_spool / "lf_query_dir_stale"
            stale_dir.mkdir(mode=0o700)
            stale_file = stale_dir / "lf_query_orphan.img"
            stale_file.write_bytes(b"stale")
            old_ts = time.time() - 3600
            os.utime(stale_file, (old_ts, old_ts))
            os.utime(stale_dir, (old_ts, old_ts))

            active_dir = shared_spool / "lf_query_dir_active"
            active_dir.mkdir(mode=0o700)
            rec_res = reconcile_stale_query_temp_dirs(shared_spool, max_age_seconds=600)
            self.assertEqual(rec_res.removed_files, 1)
            self.assertEqual(rec_res.removed_dirs, 1)
            self.assertEqual(rec_res.skipped_active, 1)
            self.assertFalse(stale_dir.exists())
            self.assertTrue(active_dir.exists())
            active_dir.rmdir()

    def test_hybrid_authorization_input_validation_and_missing_ml_behavior(self):
        with self.assertRaises(PermissionDenied):
            search_hybrid(
                self.inactive_user,
                CandidateFilter(location_ids=[self.location.public_id]),
                query_text="black bag",
                mode="text",
            )

        with self.assertRaises(InvalidCandidateScopeError):
            search_hybrid(
                self.owner,
                CandidateFilter(location_ids=[uuid4()]),
                query_text="black bag",
                mode="text",
            )

        # Unsupported script / overlong text / path image_source rejected cleanly.
        with self.assertRaises(InvalidHybridQueryError) as ctx_lang:
            search_hybrid(
                self.owner,
                CandidateFilter(location_ids=[self.location.public_id]),
                query_text="пример",
                mode="text",
            )
        self.assertEqual(ctx_lang.exception.failure_code, "unsupported_language")

        with self.assertRaises(InvalidQueryImageError) as ctx_path:
            search_hybrid(
                self.owner,
                CandidateFilter(location_ids=[self.location.public_id]),
                image_source="/etc/passwd",  # type: ignore[arg-type]
                mode="image",
            )
        self.assertEqual(ctx_path.exception.failure_code, "invalid_source")

        # Empty candidates short-circuit cleanly with no ML imports required.
        empty_res = search_hybrid(
            self.owner,
            CandidateFilter(location_ids=[self.location.public_id]),
            query_text="black bag",
            mode="text",
        )
        self.assertEqual(empty_res.status, "empty_candidates")
        self.assertEqual(empty_res.suggestions, ())
        self.assertEqual(empty_res.threshold_status, "uncalibrated_ranked_suggestions")

        # With a published candidate + ready embedding, simulate missing scikit-learn / torch/numpy in .venv.
        item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.item.category.pk,
            custody_location_id=self.location.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=self.location.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en="Black wallet",
            description_ml="കറുത്ത വാലറ്റ്",
        )
        raw = image_services.add_found_image(
            actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture())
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
            description_en="Black wallet",
            description_ml="കറുത്ത വാലറ്റ്",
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
        vec = [0.0] * 512
        vec[0] = 1.0
        refresh_embeddings_for_model(self.model_version, encode_fn=lambda _b: vec)
        self.assertEqual(ItemEmbedding.objects.filter(image=img, status=ItemEmbedding.Status.READY).count(), 1)

        real_import = builtins.__import__

        def block_torch_and_sklearn(name, *args, **kwargs):
            if name in {"numpy", "torch", "transformers", "sklearn", "scipy"} or name.startswith(
                ("numpy.", "torch.", "transformers.", "sklearn.", "scipy.")
            ):
                raise ImportError(f"Simulated core .venv without {name}")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=block_torch_and_sklearn):
            # In core .venv missing ML deps raises explicit typed HybridEncoderError rather than fake no-match.
            with self.assertRaises(HybridEncoderError) as ctx_ml:
                search_hybrid(
                    self.owner,
                    CandidateFilter(location_ids=[self.location.public_id]),
                    query_text="black wallet",
                    mode="text",
                )
            self.assertIn(ctx_ml.exception.failure_code, {"keyword_dependency_missing", "encoder_unavailable"})

        self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
