"""Offline ML unit, numerical parity, privacy, and gallery generation tests for Phase 4.9.

Run using the isolated AI environment:
    .venv-ai/bin/python -m unittest experiments/test_embeddings_ml.py -v
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from transformers import AutoProcessor

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (str(BACKEND_DIR), str(EXPERIMENTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from generate_gallery_embeddings import (  # noqa: E402
    generate_gallery_embeddings,
    load_saved_gallery_embeddings,
)
from matching.encoders import (  # noqa: E402
    ArtifactVerificationError,
    DualEncoder,
    EmbeddingValidationError,
    ModelRecipe,
    normalize_and_validate_batch,
    validate_cosine_similarity,
)
from matching.image_preprocessing import (  # noqa: E402
    ImagePreprocessingError,
    preprocess_image_bytes,
)
from pretrained_adapter import (  # noqa: E402
    ExperimentalDualEncoder,
    ModelRecipe as RefModelRecipe,
)


def _encode_pil(img: Image.Image, fmt: str = "JPEG", *, exif_orientation: int | None = None) -> bytes:
    buf = io.BytesIO()
    kwargs = {"format": fmt}
    if fmt == "JPEG" and exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif.tobytes()
    img.save(buf, **kwargs)
    return buf.getvalue()


class Phase49ParityAndEncoderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipe = ModelRecipe.from_json_file(EXPERIMENTS_DIR / "selected_model_recipe.json")
        cls.encoder = DualEncoder(cls.recipe, project_root=PROJECT_ROOT, verify_checksums=True, num_threads=2)
        cls.ref_recipe = RefModelRecipe.from_json_file(EXPERIMENTS_DIR / "selected_model_recipe.json")
        cls.ref_encoder = ExperimentalDualEncoder(cls.ref_recipe, project_root=PROJECT_ROOT, verify_checksums=True, num_threads=2)
        cls.hf_processor = AutoProcessor.from_pretrained(
            str(cls.recipe.resolve_artifact_dir(PROJECT_ROOT)), local_files_only=True
        )

    @classmethod
    def tearDownClass(cls):
        cls.encoder.close()
        cls.ref_encoder.close()

    def test_image_tensor_and_embedding_parity_with_phase48_and_hf_processor(self):
        rng = np.random.default_rng(2026)
        sizes = [(320, 240), (240, 320), (120, 90), (224, 224), (500, 333)]
        for w, h in sizes:
            with self.subTest(size=(w, h)):
                arr = rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)
                png_bytes = _encode_pil(Image.fromarray(arr, mode="RGB"), fmt="PNG")
                prep = preprocess_image_bytes(png_bytes)
                self.assertEqual(prep.tensor.shape, (3, 224, 224))
                self.assertEqual(prep.tensor.dtype, np.float32)

                with Image.open(io.BytesIO(png_bytes)) as pil_im:
                    ref_tensor = self.hf_processor(images=pil_im.convert("RGB"), return_tensors="pt")[
                        "pixel_values"
                    ][0].numpy()
                    max_tensor_diff = float(np.max(np.abs(prep.tensor - ref_tensor)))
                    self.assertLessEqual(max_tensor_diff, 1e-5)

                prod_vec = self.encoder.encode_image(png_bytes).vector
                with Image.open(io.BytesIO(png_bytes)) as pil_im:
                    ref_vec = self.ref_encoder.encode_image(pil_im)
                emb_diff = float(np.max(np.abs(prod_vec - ref_vec)))
                self.assertLessEqual(emb_diff, 1e-5)
                self.assertGreaterEqual(validate_cosine_similarity(prod_vec, ref_vec, expected_dim=512), 0.99999)

    def test_text_embedding_parity_and_multilingual_variants(self):
        queries = [
            "black nike backpack with red zip",
            "തവിട്ട് ലെതർ വാലറ്റ്",
            "karutha bag chuvanna zip",
            "കറുത്ത Nike ബാഗ്",
        ]
        for q in queries:
            with self.subTest(query=q):
                prod_res = self.encoder.encode_text(q, use_alternatives=True)
                ref_vec = self.ref_encoder.encode_text(q)
                self.assertEqual(prod_res.primary_vector.shape, (512,))
                self.assertEqual(prod_res.variant_vectors.shape, (prod_res.variant_count, 512))
                self.assertEqual(prod_res.primary_vector.dtype, np.float32)
                self.assertTrue(np.all(np.isfinite(prod_res.variant_vectors)))
                self.assertLessEqual(float(np.max(np.abs(prod_res.primary_vector - ref_vec))), 1e-5)
                for row in prod_res.variant_vectors:
                    self.assertAlmostEqual(float(np.linalg.norm(row)), 1.0, places=5)

    def test_long_text_reports_truncation_and_empty_text_fails(self):
        long_text = " ".join(["black backpack"] * 80)
        res = self.encoder.encode_text(long_text, use_alternatives=False)
        self.assertEqual(res.was_truncated, (True,))
        self.assertEqual(res.primary_vector.shape, (512,))

        for bad in ("", "   ", "\x00bad"):
            with self.assertRaises(EmbeddingValidationError):
                self.encoder.encode_text(bad)

    def test_batch_vs_single_encoding_and_repeatability_and_zero_network(self):
        rng = np.random.default_rng(7)
        samples = [
            _encode_pil(Image.fromarray(rng.integers(0, 255, (180, 240, 3), dtype=np.uint8)), fmt="PNG")
            for _ in range(5)
        ]

        def deny_network(*args, **kwargs):
            raise AssertionError("Network access forbidden during offline inference!")

        with patch.object(socket, "create_connection", side_effect=deny_network):
            singles = [self.encoder.encode_image(s).vector for s in samples]
            singles_repeat = [self.encoder.encode_image(s).vector for s in samples]
            batched = [r.vector for r in self.encoder.encode_image_batch(samples, batch_size=3)]

        for v1, v2, vb in zip(singles, singles_repeat, batched):
            self.assertLessEqual(float(np.max(np.abs(v1 - v2))), 1e-6)
            self.assertLessEqual(float(np.max(np.abs(v1 - vb))), 1e-5)

    def test_no_fabricated_vectors_on_inference_or_checksum_errors(self):
        with self.assertRaises(EmbeddingValidationError):
            normalize_and_validate_batch(np.zeros((1, 512), dtype=np.float32), expected_dim=512)

        with tempfile.TemporaryDirectory() as tmp:
            bad_dir = Path(tmp) / "tampered_model"
            bad_dir.mkdir()
            for fname in self.recipe.artifact_sha256:
                (bad_dir / fname).write_bytes(b"tampered")
            bad_recipe = ModelRecipe.from_dict({
                **json.loads((EXPERIMENTS_DIR / "selected_model_recipe.json").read_text(encoding="utf-8")),
                "artifact_dir": str(bad_dir),
            })
            bad_enc = DualEncoder(bad_recipe, verify_checksums=True)
            with self.assertRaises(ArtifactVerificationError):
                bad_enc.ensure_loaded()

    def test_ephemeral_query_cleanup_on_success_and_simulated_inference_failure(self):
        img_bytes = _encode_pil(Image.new("RGB", (160, 160), color=(40, 120, 200)), fmt="JPEG")
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp) / "q_spool"
            res = self.encoder.encode_ephemeral_query_image(img_bytes, temp_root=temp_root)
            self.assertEqual(res.vector.shape, (512,))
            self.assertEqual(list(temp_root.iterdir()), [])

            # Simulate model forward failure during ephemeral encoding; temp file must vanish.
            with patch.object(self.encoder._model, "get_image_features", side_effect=RuntimeError("Simulated OOM")):
                with self.assertRaises(RuntimeError):
                    self.encoder.encode_ephemeral_query_image(img_bytes, temp_root=temp_root)
            self.assertEqual(list(temp_root.iterdir()), [])


class OfflineGalleryGenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipe = ModelRecipe.from_json_file(EXPERIMENTS_DIR / "selected_model_recipe.json")
        cls.encoder = DualEncoder(cls.recipe, project_root=PROJECT_ROOT, verify_checksums=True, num_threads=2)

    @classmethod
    def tearDownClass(cls):
        cls.encoder.close()

    def test_synthetic_gallery_eligibility_incremental_reuse_and_stale_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = root / "dataset"
            out = root / "out"
            (ds / "manifests").mkdir(parents=True)
            (ds / "sanitized" / "gallery").mkdir(parents=True)

            img1 = ds / "sanitized" / "gallery" / "ok1.jpg"
            img2 = ds / "sanitized" / "gallery" / "ok2.jpg"
            pending_img = ds / "sanitized" / "gallery" / "pending.jpg"
            corrupt_img = ds / "sanitized" / "gallery" / "bad.jpg"

            img1.write_bytes(_encode_pil(Image.new("RGB", (180, 180), color=(20, 40, 200)), fmt="JPEG"))
            img2.write_bytes(_encode_pil(Image.new("RGB", (180, 180), color=(200, 40, 20)), fmt="JPEG"))
            pending_img.write_bytes(_encode_pil(Image.new("RGB", (180, 180), color=(20, 200, 40)), fmt="JPEG"))
            corrupt_img.write_bytes(b"corrupt-bytes")

            rows = [
                # Valid gallery item
                {"image_id": "img-001", "item_id": "itm-001", "sanitized_relative_path": "sanitized/gallery/ok1.jpg", "role": "supplementary_gallery", "license_status": "approved", "privacy_reviewed": "yes", "rights_status": "approved", "quarantine_status": "approved_pilot", "partition": "calibration"},
                # Duplicate image_id must be skipped
                {"image_id": "img-001", "item_id": "itm-001", "sanitized_relative_path": "sanitized/gallery/ok1.jpg", "role": "supplementary_gallery", "license_status": "approved", "privacy_reviewed": "yes", "rights_status": "approved", "quarantine_status": "approved_pilot", "partition": "calibration"},
                # Valid second gallery item
                {"image_id": "img-002", "item_id": "itm-002", "sanitized_relative_path": "sanitized/gallery/ok2.jpg", "role": "gallery", "license_status": "approved", "privacy_reviewed": "yes", "rights_status": "approved", "quarantine_status": "approved_pilot", "partition": "calibration"},
                # Pending privacy/rights personal photo -> excluded!
                {"image_id": "img-003", "item_id": "itm-003", "sanitized_relative_path": "sanitized/gallery/pending.jpg", "role": "gallery", "license_status": "approved", "privacy_reviewed": "pending", "rights_status": "pending", "quarantine_status": "active", "partition": "calibration"},
                # Independent query photo -> excluded from gallery vectors!
                {"image_id": "img-004", "item_id": "itm-001", "sanitized_relative_path": "sanitized/gallery/ok1.jpg", "role": "independent_query", "license_status": "approved", "privacy_reviewed": "yes", "rights_status": "approved", "quarantine_status": "approved_pilot", "partition": "calibration"},
                # Eligible manifest row whose file is corrupted -> reported in failed, never fabricated!
                {"image_id": "img-005", "item_id": "itm-005", "sanitized_relative_path": "sanitized/gallery/bad.jpg", "role": "gallery", "license_status": "approved", "privacy_reviewed": "yes", "rights_status": "approved", "quarantine_status": "approved_pilot", "partition": "calibration"},
            ]
            fieldnames = list(rows[0].keys())
            with (ds / "manifests" / "images.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)

            sum1 = generate_gallery_embeddings(dataset_root=ds, output_dir=out, encoder=self.encoder, batch_size=2)
            self.assertEqual(sum1.encoded_count, 2)
            self.assertEqual(sum1.regenerated_count, 2)
            self.assertEqual(sum1.skipped_unapproved_count, 3)  # 1 duplicate + 1 pending + 1 independent_query
            self.assertEqual(sum1.failed_count, 1)  # corrupt_img

            arr, manifest = load_saved_gallery_embeddings(sum1.npz_path, sum1.manifest_path)
            self.assertEqual(arr.shape, (2, 512))
            self.assertEqual(manifest["counts"]["encoded_ready"], 2)

            # Re-run unchanged -> reuses all 2 cleanly without recomputing
            sum2 = generate_gallery_embeddings(dataset_root=ds, output_dir=out, encoder=self.encoder)
            self.assertEqual(sum2.reused_count, 2)
            self.assertEqual(sum2.regenerated_count, 0)

            # Modify img2 bytes -> detects changed source checksum & re-encodes only img2
            img2.write_bytes(_encode_pil(Image.new("RGB", (190, 190), color=(250, 220, 10)), fmt="JPEG"))
            sum3 = generate_gallery_embeddings(dataset_root=ds, output_dir=out, encoder=self.encoder)
            self.assertEqual(sum3.reused_count, 1)
            self.assertEqual(sum3.regenerated_count, 1)

            # Revoke/quarantine img2 in manifest -> removed from gallery & counted stale_removed=1
            rows[2]["quarantine_status"] = "quarantined"
            with (ds / "manifests" / "images.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)
            sum4 = generate_gallery_embeddings(dataset_root=ds, output_dir=out, encoder=self.encoder)
            self.assertEqual(sum4.encoded_count, 1)
            self.assertEqual(sum4.stale_removed_count, 1)


if __name__ == "__main__":
    unittest.main()
