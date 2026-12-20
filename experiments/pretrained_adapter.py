"""Minimal experimental dual-encoder adapter for Phase 4.8 model selection.

Enforces CPU-only offline inference (`local_files_only=True`, `trust_remote_code=False`),
artifact SHA-256 verification before loading, `model.eval()` + `torch.inference_mode()`,
and strict FP32 L2-normalized finite vector guarantees without fabricating fallback outputs.
Full reusable image preprocessing and production encoder services belong to Phase 4.9.
"""
from __future__ import annotations

import gc
import hashlib
import io
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError


class ModelRecipeError(ValueError):
    """Raised when a model recipe is incomplete, unsupported, or misconfigured."""


class ArtifactVerificationError(RuntimeError):
    """Raised when local model artifacts are missing, unreadable, or fail SHA-256 verification."""


class EmbeddingValidationError(ValueError):
    """Raised when input data or generated embedding vectors violate numeric contracts."""


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class ModelRecipe:
    recipe_version: str
    model_name: str
    model_revision: str
    image_encoder_id: str
    text_encoder_id: str
    artifact_dir: str
    artifact_sha256: dict[str, str]
    embedding_dimension: int
    image_resolution: int
    resize_crop_config: dict[str, Any]
    normalization_mean: tuple[float, float, float]
    normalization_std: tuple[float, float, float]
    tokenizer_config: dict[str, Any]
    max_token_length: int
    runtime_dependencies: dict[str, str]
    device: str
    numeric_dtype: str
    normalization: str
    license_info: dict[str, str]

    @classmethod
    def from_json_file(cls, path: Path) -> "ModelRecipe":
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            raise ModelRecipeError(f"Could not read recipe JSON: {exc}") from exc
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelRecipe":
        required = {
            "recipe_version",
            "model_name",
            "model_revision",
            "image_encoder_id",
            "text_encoder_id",
            "artifact_dir",
            "artifact_sha256",
            "embedding_dimension",
            "image_resolution",
            "resize_crop_config",
            "normalization_mean",
            "normalization_std",
            "tokenizer_config",
            "max_token_length",
            "runtime_dependencies",
            "device",
            "numeric_dtype",
            "normalization",
            "license_info",
        }
        missing = sorted(required - set(data.keys()))
        if missing:
            raise ModelRecipeError(f"Recipe missing required fields: {', '.join(missing)}")
        if data["device"] != "cpu":
            raise ModelRecipeError("Phase 4.8 requires CPU-only device configuration.")
        if data["numeric_dtype"] != "float32":
            raise ModelRecipeError("Phase 4.8 baseline requires FP32 (float32) precision.")
        if data["normalization"] != "l2":
            raise ModelRecipeError("Phase 4.8 baseline requires L2 normalization.")
        if int(data["embedding_dimension"]) <= 0 or int(data["image_resolution"]) <= 0:
            raise ModelRecipeError("Embedding dimension and image resolution must be positive.")
        if not data["artifact_sha256"]:
            raise ModelRecipeError("Recipe must pin at least one artifact SHA-256 checksum.")
        return cls(
            recipe_version=str(data["recipe_version"]),
            model_name=str(data["model_name"]),
            model_revision=str(data["model_revision"]),
            image_encoder_id=str(data["image_encoder_id"]),
            text_encoder_id=str(data["text_encoder_id"]),
            artifact_dir=str(data["artifact_dir"]),
            artifact_sha256={str(k): str(v) for k, v in data["artifact_sha256"].items()},
            embedding_dimension=int(data["embedding_dimension"]),
            image_resolution=int(data["image_resolution"]),
            resize_crop_config=dict(data["resize_crop_config"]),
            normalization_mean=tuple(float(x) for x in data["normalization_mean"]),
            normalization_std=tuple(float(x) for x in data["normalization_std"]),
            tokenizer_config=dict(data["tokenizer_config"]),
            max_token_length=int(data["max_token_length"]),
            runtime_dependencies={str(k): str(v) for k, v in data["runtime_dependencies"].items()},
            device=str(data["device"]),
            numeric_dtype=str(data["numeric_dtype"]),
            normalization=str(data["normalization"]),
            license_info={str(k): str(v) for k, v in data["license_info"].items()},
        )


def verify_local_artifacts(recipe: ModelRecipe, project_root: Path | None = None) -> Path:
    root = project_root or Path(__file__).resolve().parents[1]
    artifact_path = Path(recipe.artifact_dir)
    if not artifact_path.is_absolute():
        artifact_path = (root / artifact_path).resolve()
    if not artifact_path.is_dir():
        raise ArtifactVerificationError(f"Model artifact directory not found: {artifact_path}")

    for filename, expected_digest in recipe.artifact_sha256.items():
        file_path = artifact_path / filename
        if not file_path.is_file():
            raise ArtifactVerificationError(f"Missing pinned artifact file: {filename}")
        actual_digest = compute_file_sha256(file_path)
        if actual_digest != expected_digest.lower():
            raise ArtifactVerificationError(
                f"SHA-256 mismatch for {filename}: expected {expected_digest}, got {actual_digest}"
            )
    return artifact_path


def normalize_and_validate_vector(vec: np.ndarray, expected_dim: int) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    if arr.shape != (expected_dim,):
        raise EmbeddingValidationError(
            f"Expected {expected_dim}-dimensional vector, got shape {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise EmbeddingValidationError("Nonfinite values (NaN/Inf) detected in raw embedding.")
    norm = float(np.linalg.norm(arr))
    if not np.isfinite(norm) or norm <= 1e-12:
        raise EmbeddingValidationError("Zero or near-zero embedding norm cannot be normalized.")
    unit = (arr / norm).astype(np.float32)
    if not np.all(np.isfinite(unit)):
        raise EmbeddingValidationError("Nonfinite values after L2 normalization.")
    post_norm = float(np.linalg.norm(unit))
    if abs(post_norm - 1.0) > 1e-5:
        raise EmbeddingValidationError(f"Unit norm tolerance exceeded: {post_norm}")
    return unit


def validated_cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray, expected_dim: int | None = None) -> float:
    a = np.asarray(vec_a, dtype=np.float32).reshape(-1)
    b = np.asarray(vec_b, dtype=np.float32).reshape(-1)
    if a.shape != b.shape or a.ndim != 1 or a.size == 0:
        raise EmbeddingValidationError("Incompatible vector dimensions for cosine similarity.")
    if expected_dim is not None and a.shape[0] != expected_dim:
        raise EmbeddingValidationError(f"Expected dimension {expected_dim}, got {a.shape[0]}.")
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        raise EmbeddingValidationError("Cosine similarity requires finite vectors.")
    if abs(float(np.linalg.norm(a)) - 1.0) > 1e-4 or abs(float(np.linalg.norm(b)) - 1.0) > 1e-4:
        raise EmbeddingValidationError("Vectors must be L2-normalized before cosine dot product.")
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


class ExperimentalDualEncoder:
    """Offline, CPU-only experimental dual encoder backed by verified local artifacts."""

    def __init__(
        self,
        recipe: ModelRecipe,
        *,
        project_root: Path | None = None,
        verify_checksums: bool = True,
        num_threads: int = 2,
    ) -> None:
        self.recipe = recipe
        self.num_threads = max(1, int(num_threads))
        self._model = None
        self._processor = None
        self._torch = None

        artifact_path = (
            verify_local_artifacts(recipe, project_root=project_root)
            if verify_checksums
            else ((project_root or Path(__file__).resolve().parents[1]) / recipe.artifact_dir).resolve()
        )
        if not artifact_path.is_dir():
            raise ArtifactVerificationError(f"Missing model directory: {artifact_path}")

        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

        try:
            import torch
            from transformers import AutoModel, AutoProcessor
        except ImportError as exc:
            raise RuntimeError("ExperimentalDualEncoder requires torch and transformers in .venv-ai.") from exc

        torch.set_num_threads(self.num_threads)
        try:
            processor = AutoProcessor.from_pretrained(
                str(artifact_path), local_files_only=True, trust_remote_code=False
            )
            model = AutoModel.from_pretrained(
                str(artifact_path), local_files_only=True, trust_remote_code=False
            )
            model.to("cpu")
            model.eval()
        except Exception as exc:
            raise ArtifactVerificationError(f"Failed loading offline model artifacts: {exc}") from exc

        self._torch = torch
        self._processor = processor
        self._model = model

    def _require_loaded(self) -> None:
        if self._model is None or self._processor is None or self._torch is None:
            raise RuntimeError("Encoder has been closed.")

    def encode_image(self, image_input: Path | str | bytes | Image.Image) -> np.ndarray:
        self._require_loaded()
        opened_locally = False
        img: Image.Image | None = None
        try:
            if isinstance(image_input, Image.Image):
                img = image_input
            elif isinstance(image_input, (bytes, bytearray)):
                img = Image.open(io.BytesIO(bytes(image_input)))
                opened_locally = True
            elif isinstance(image_input, (str, Path)):
                img = Image.open(Path(image_input))
                opened_locally = True
            else:
                raise EmbeddingValidationError("Unsupported image input type.")

            rgb = img.convert("RGB")
            if rgb.width <= 0 or rgb.height <= 0:
                raise EmbeddingValidationError("Image dimensions must be positive.")
            inputs = self._processor(images=rgb, return_tensors="pt")
        except EmbeddingValidationError:
            raise
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise EmbeddingValidationError(f"Invalid or corrupted image input: {exc}") from exc
        finally:
            if opened_locally and img is not None:
                img.close()

        inputs = {k: v.to("cpu") for k, v in inputs.items()}
        with self._torch.inference_mode():
            feats = self._model.get_image_features(**inputs)
        raw = feats[0].detach().cpu().numpy()
        return normalize_and_validate_vector(raw, self.recipe.embedding_dimension)

    def encode_text(self, text: str) -> np.ndarray:
        self._require_loaded()
        if not isinstance(text, str) or not text.strip():
            raise EmbeddingValidationError("Text input must be a non-empty string.")
        cleaned = text.strip()
        inputs = self._processor(
            text=[cleaned],
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self.recipe.max_token_length,
        )
        inputs = {k: v.to("cpu") for k, v in inputs.items()}
        with self._torch.inference_mode():
            feats = self._model.get_text_features(**inputs)
        raw = feats[0].detach().cpu().numpy()
        return normalize_and_validate_vector(raw, self.recipe.embedding_dimension)

    def close(self) -> None:
        self._model = None
        self._processor = None
        self._torch = None
        gc.collect()

    def __enter__(self) -> "ExperimentalDualEncoder":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
