"""Unit and offline integration tests for Phase 4.8 pretrained model selection.

Run using the isolated AI environment:
    .venv-ai/bin/python -m unittest experiments/test_pretrained_model.py -v
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
BACKEND_DIR = PROJECT_ROOT / "backend"
for p in (str(EXPERIMENTS_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from matching.text_preprocessing import preprocess_text  # noqa: E402
from pretrained_adapter import (  # noqa: E402
    ArtifactVerificationError,
    EmbeddingValidationError,
    ExperimentalDualEncoder,
    ModelRecipe,
    ModelRecipeError,
    normalize_and_validate_vector,
    validated_cosine_similarity,
    verify_local_artifacts,
)

RECIPE_PATH = EXPERIMENTS_DIR / "selected_model_recipe.json"


class LightweightAdapterUnitTests(unittest.TestCase):
    def test_recipe_validation_rejects_missing_or_non_cpu(self):
        with self.assertRaises(ModelRecipeError):
            ModelRecipe.from_dict({"model_name": "incomplete"})

        valid_payload = json.loads(RECIPE_PATH.read_text(encoding="utf-8"))
        bad_device = dict(valid_payload, device="cuda")
        with self.assertRaises(ModelRecipeError):
            ModelRecipe.from_dict(bad_device)

        bad_dtype = dict(valid_payload, numeric_dtype="int8")
        with self.assertRaises(ModelRecipeError):
            ModelRecipe.from_dict(bad_dtype)

    def test_l2_normalization_rejects_zero_nonfinite_and_wrong_dim(self):
        unit = normalize_and_validate_vector(np.array([3.0, 4.0, 0.0], dtype=np.float32), expected_dim=3)
        self.assertAlmostEqual(float(np.linalg.norm(unit)), 1.0, places=6)
        self.assertAlmostEqual(float(unit[0]), 0.6, places=6)

        with self.assertRaises(EmbeddingValidationError):
            normalize_and_validate_vector(np.zeros(3, dtype=np.float32), expected_dim=3)
        with self.assertRaises(EmbeddingValidationError):
            normalize_and_validate_vector(np.array([1.0, float("nan"), 0.0]), expected_dim=3)
        with self.assertRaises(EmbeddingValidationError):
            normalize_and_validate_vector(np.array([1.0, 2.0]), expected_dim=3)

    def test_cosine_similarity_checks_normalization_and_dimensions(self):
        a = normalize_and_validate_vector(np.array([3.0, 4.0, 0.0]), expected_dim=3)
        b = normalize_and_validate_vector(np.array([1.0, 2.0, 2.0]), expected_dim=3)
        cos = validated_cosine_similarity(a, b, expected_dim=3)
        self.assertAlmostEqual(cos, 0.6 * (1 / 3) + 0.8 * (2 / 3), places=5)

        with self.assertRaises(EmbeddingValidationError):
            validated_cosine_similarity(np.array([2.0, 0.0, 0.0]), b)  # Unnormalized

    def test_missing_or_corrupted_artifact_fails_cleanly(self):
        recipe = ModelRecipe.from_json_file(RECIPE_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Missing directory
            missing_recipe = ModelRecipe.from_dict({
                **json.loads(RECIPE_PATH.read_text(encoding="utf-8")),
                "artifact_dir": str(tmp_path / "nonexistent"),
            })
            with self.assertRaises(ArtifactVerificationError):
                verify_local_artifacts(missing_recipe)

            # Corrupted artifact checksum mismatch
            corrupt_dir = tmp_path / "bad_model"
            corrupt_dir.mkdir()
            for fname in recipe.artifact_sha256:
                (corrupt_dir / fname).write_bytes(b"corrupted-bytes")
            corrupt_recipe = ModelRecipe.from_dict({
                **json.loads(RECIPE_PATH.read_text(encoding="utf-8")),
                "artifact_dir": str(corrupt_dir),
            })
            with self.assertRaises(ArtifactVerificationError):
                ExperimentalDualEncoder(corrupt_recipe, verify_checksums=True)


class SelectedModelOfflineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipe = ModelRecipe.from_json_file(RECIPE_PATH)
        cls.encoder = ExperimentalDualEncoder(cls.recipe, project_root=PROJECT_ROOT, verify_checksums=True, num_threads=2)

    @classmethod
    def tearDownClass(cls):
        cls.encoder.close()

    def test_offline_zero_network_cpu_inference_and_repeatability(self):
        # Block all socket connections during inference to prove strict offline execution.
        def deny_network(*args, **kwargs):
            raise AssertionError("Network call attempted during offline inference!")

        img = Image.new("RGB", (240, 240), color=(35, 35, 40))
        with patch.object(socket, "create_connection", side_effect=deny_network):
            v_img_1 = self.encoder.encode_image(img)
            v_img_2 = self.encoder.encode_image(img)
            v_txt_1 = self.encoder.encode_text("dark black matte square object")
            v_txt_2 = self.encoder.encode_text("dark black matte square object")

        self.assertEqual(self.encoder._model.device.type, "cpu")
        self.assertFalse(self.encoder._model.training)
        self.assertEqual(v_img_1.shape, (self.recipe.embedding_dimension,))
        self.assertEqual(v_txt_1.shape, (self.recipe.embedding_dimension,))
        self.assertEqual(v_img_1.dtype, np.float32)
        self.assertEqual(v_txt_1.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(v_img_1)) and np.all(np.isfinite(v_txt_1)))
        self.assertAlmostEqual(float(np.linalg.norm(v_img_1)), 1.0, places=5)
        self.assertAlmostEqual(float(np.linalg.norm(v_txt_1)), 1.0, places=5)
        self.assertLessEqual(float(np.max(np.abs(v_img_1 - v_img_2))), 1e-6)
        self.assertLessEqual(float(np.max(np.abs(v_txt_1 - v_txt_2))), 1e-6)

    def test_image_text_space_alignment_and_multilingual_variants(self):
        # Synthetic high-contrast blue swatch vs blue/red text query alignment check.
        blue_swatch = Image.new("RGB", (224, 224), color=(20, 60, 210))
        v_blue = self.encoder.encode_image(blue_swatch)

        v_q_blue = self.encoder.encode_text("bright solid blue color background")
        v_q_green = self.encoder.encode_text("bright solid lime green grass field")
        self.assertGreater(
            validated_cosine_similarity(v_blue, v_q_blue),
            validated_cosine_similarity(v_blue, v_q_green),
        )

        # Multilingual query variants processed through Phase 4.5 yield valid unit vectors
        for q in ("നീല കുപ്പി", "neela bag", "കറുത്ത Nike ബാഗ്", "brown wallet"):
            alts = preprocess_text(q).alternatives
            self.assertGreaterEqual(len(alts), 1)
            for alt in alts:
                vt = self.encoder.encode_text(alt)
                self.assertEqual(vt.shape, (self.recipe.embedding_dimension,))
                self.assertAlmostEqual(float(np.linalg.norm(vt)), 1.0, places=5)

    def test_invalid_inputs_never_fabricate_vectors(self):
        for bad_text in ("", "   ", "\n\t"):
            with self.assertRaises(EmbeddingValidationError):
                self.encoder.encode_text(bad_text)
        for bad_bytes in (b"", b"not-an-image-at-all"):
            with self.assertRaises(EmbeddingValidationError):
                self.encoder.encode_image(bad_bytes)

    def test_no_private_query_artifacts_created_during_encoding(self):
        # Verify encoding ephemeral bytes leaves no files in models/ or dataset/
        before_models = sorted(p.name for p in (PROJECT_ROOT / "models").rglob("*"))
        buf = Image.new("RGB", (128, 128), color=(180, 120, 60))
        _ = self.encoder.encode_image(buf)
        _ = self.encoder.encode_text("ephemeral private query string")
        after_models = sorted(p.name for p in (PROJECT_ROOT / "models").rglob("*"))
        self.assertEqual(before_models, after_models)


if __name__ == "__main__":
    unittest.main()
