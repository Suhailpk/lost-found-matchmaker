"""Reusable, offline, lazy-loaded CLIP dual encoders for Phase 4.9.

Enforces the frozen Phase 4.8 recipe (`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`,
512-D FP32 L2-normalized shared space, CPU-only, max 2 inference threads,
SHA-256 verification, `local_files_only=True`, `trust_remote_code=False`).

Keeps Django `.venv` free of PyTorch/Transformers at startup by lazy-importing
ML libraries inside `DualEncoder`, raising `MissingMLDependencyError` cleanly
when absent.
"""
from __future__ import annotations

import gc
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Sequence

from matching.image_preprocessing import (
    IMAGE_PREPROCESSING_VERSION,
    ImagePreprocessingError,
    PreprocessedImageMetadata,
    PreprocessedImageResult,
    ephemeral_query_image_file,
    preprocess_image_bytes,
    preprocess_image_file,
    stack_image_tensors,
)
from matching.text_preprocessing import (
    PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION,
    PreprocessingError,
    preprocess_text,
)

ENCODERS_VERSION = "4.9.0"
DEFAULT_MAX_THREADS = 2
DEFAULT_BATCH_SIZE = 4
UNIT_NORM_TOLERANCE = 1e-5
DEFAULT_RECIPE_RELATIVE = Path("experiments") / "selected_model_recipe.json"


class MissingMLDependencyError(ImportError):
    """Raised when encoder inference runs without numpy/torch/transformers."""


class ModelRecipeError(ValueError):
    """Raised when a model recipe fails schema, safety, or precision validation."""


class ArtifactVerificationError(RuntimeError):
    """Raised when pinned model weights or tokenizer configs fail SHA-256 checks."""


class EmbeddingValidationError(ValueError):
    """Raised when inputs or generated vectors violate dimension/finite/norm contracts."""


class EncoderUnavailableError(RuntimeError):
    """Raised when offline loading or runtime forward execution fails."""


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_recipe_path() -> Path:
    return _project_root() / DEFAULT_RECIPE_RELATIVE


def _require_encoder_libs():
    try:
        import numpy as np
        import torch
        from transformers import AutoModel, AutoTokenizer
    except ImportError as exc:
        raise MissingMLDependencyError(
            "Dual-encoder inference requires numpy, torch, and transformers (available in .venv-ai)."
        ) from exc
    return np, torch, AutoModel, AutoTokenizer


def compute_file_sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


_RECIPE_CACHE_LOCK = threading.RLock()
_RECIPE_CACHE: dict[tuple[str, str], "ModelRecipe"] = {}
MAX_RECIPE_CACHE = 8


def clear_recipe_cache() -> None:
    """Clear the bounded validated ModelRecipe JSON cache."""
    with _RECIPE_CACHE_LOCK:
        _RECIPE_CACHE.clear()


@dataclass(frozen=True)
class ModelRecipe:
    recipe_version: str
    code: str
    model_name: str
    model_revision: str
    image_encoder_id: str
    text_encoder_id: str
    artifact_dir: str
    artifact_sha256: dict[str, str]
    embedding_dimension: int
    image_resolution: int
    normalization_mean: tuple[float, float, float]
    normalization_std: tuple[float, float, float]
    max_token_length: int
    device: str
    numeric_dtype: str
    normalization: str
    license_name: str

    @classmethod
    def from_json_file(cls, path: Path | str | None = None) -> "ModelRecipe":
        target = Path(path) if path is not None else _default_recipe_path()
        try:
            resolved = str(target.resolve())
            raw_bytes = target.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
        except Exception as exc:
            raise ModelRecipeError(f"Could not read model recipe JSON: {exc}") from exc

        cache_key = (resolved, digest)
        with _RECIPE_CACHE_LOCK:
            cached = _RECIPE_CACHE.get(cache_key)
            if cached is not None:
                return cached

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise ModelRecipeError(f"Could not read model recipe JSON: {exc}") from exc
        recipe = cls.from_dict(payload)
        with _RECIPE_CACHE_LOCK:
            if len(_RECIPE_CACHE) >= MAX_RECIPE_CACHE:
                _RECIPE_CACHE.pop(next(iter(_RECIPE_CACHE)))
            _RECIPE_CACHE[cache_key] = recipe
        return recipe

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelRecipe":
        required = {
            "recipe_version",
            "code",
            "model_name",
            "model_revision",
            "image_encoder_id",
            "text_encoder_id",
            "artifact_dir",
            "artifact_sha256",
            "embedding_dimension",
            "image_resolution",
            "normalization_mean",
            "normalization_std",
            "max_token_length",
            "device",
            "numeric_dtype",
            "normalization",
            "license_info",
        }
        missing = sorted(required - set(data.keys()))
        if missing:
            raise ModelRecipeError(f"Model recipe missing fields: {', '.join(missing)}")
        if data["device"] != "cpu":
            raise ModelRecipeError("Encoder recipe requires CPU-only device configuration.")
        if data["numeric_dtype"] != "float32":
            raise ModelRecipeError("Encoder recipe requires FP32 (float32) numeric precision.")
        if data["normalization"] != "l2":
            raise ModelRecipeError("Encoder recipe requires L2 embedding normalization.")
        if int(data["embedding_dimension"]) <= 0 or int(data["image_resolution"]) <= 0:
            raise ModelRecipeError("Embedding dimension and image resolution must be positive.")
        if not data["artifact_sha256"]:
            raise ModelRecipeError("Model recipe must pin artifact SHA-256 digests.")

        mean = tuple(float(x) for x in data["normalization_mean"])
        std = tuple(float(x) for x in data["normalization_std"])
        if len(mean) != 3 or len(std) != 3 or any(s <= 0.0 for s in std):
            raise ModelRecipeError("Normalization mean and positive std must have 3 channels.")

        return cls(
            recipe_version=str(data["recipe_version"]),
            code=str(data["code"]),
            model_name=str(data["model_name"]),
            model_revision=str(data["model_revision"]),
            image_encoder_id=str(data["image_encoder_id"]),
            text_encoder_id=str(data["text_encoder_id"]),
            artifact_dir=str(data["artifact_dir"]),
            artifact_sha256={str(k): str(v).lower() for k, v in data["artifact_sha256"].items()},
            embedding_dimension=int(data["embedding_dimension"]),
            image_resolution=int(data["image_resolution"]),
            normalization_mean=mean,
            normalization_std=std,
            max_token_length=int(data["max_token_length"]),
            device=str(data["device"]),
            numeric_dtype=str(data["numeric_dtype"]),
            normalization=str(data["normalization"]),
            license_name=str(data["license_info"].get("weights_license", "")),
        )

    def resolve_artifact_dir(self, project_root: Path | None = None) -> Path:
        root = project_root or _project_root()
        p = Path(self.artifact_dir)
        return p.resolve() if p.is_absolute() else (root / p).resolve()


@dataclass(frozen=True)
class EncodedImageEmbedding:
    vector: Any  # np.ndarray float32 (512,)
    metadata: PreprocessedImageMetadata
    recipe_version: str
    recipe_code: str
    model_name: str
    model_revision: str
    preprocessing_ms: float
    encoding_ms: float


@dataclass(frozen=True)
class EncodedTextEmbeddings:
    primary_vector: Any  # np.ndarray float32 (512,)
    variant_vectors: Any  # np.ndarray float32 (K, 512)
    variant_count: int
    was_truncated: tuple[bool, ...]
    recipe_version: str
    recipe_code: str
    model_name: str
    model_revision: str
    text_preprocessing_version: str
    encoding_ms: float
    encoded_variants: tuple[str, ...] = ()


def verify_recipe_artifacts(recipe: ModelRecipe, project_root: Path | None = None) -> Path:
    """Verify artifact directory existence and SHA-256 digests of every pinned file."""
    artifact_path = recipe.resolve_artifact_dir(project_root=project_root)
    if not artifact_path.is_dir():
        raise ArtifactVerificationError(f"Pinned model directory missing: {artifact_path}")
    for filename, expected_digest in recipe.artifact_sha256.items():
        candidate = artifact_path / filename
        if candidate.is_symlink() or not candidate.is_file():
            raise ArtifactVerificationError(f"Pinned model artifact missing or unsafe: {filename}")
        actual = compute_file_sha256(candidate)
        if actual != expected_digest:
            raise ArtifactVerificationError(
                f"Checksum mismatch for {filename}: expected {expected_digest}, got {actual}"
            )
    return artifact_path


def normalize_and_validate_batch(vectors: Any, expected_dim: int, *, np_module=None):
    """Validate `(N, D)` FP32 projection tensors, enforce nonzero finite norms, and L2-normalize."""
    np = np_module
    if np is None:
        np, _, _, _ = _require_encoder_libs()
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.ndim != 2 or arr.shape[1] != expected_dim or arr.shape[0] <= 0:
        raise EmbeddingValidationError(
            f"Expected projection matrix of shape (N, {expected_dim}), got {arr.shape}."
        )
    if not np.all(np.isfinite(arr)):
        raise EmbeddingValidationError("Nonfinite (NaN/Inf) entries detected in raw embedding output.")
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if not np.all(np.isfinite(norms)) or np.any(norms <= 1e-12):
        raise EmbeddingValidationError("Zero or near-zero embedding norm cannot be normalized.")
    unit = (arr / norms).astype(np.float32, copy=False)
    if not np.all(np.isfinite(unit)):
        raise EmbeddingValidationError("Nonfinite values detected after L2 normalization.")
    post_norms = np.linalg.norm(unit, axis=1)
    if float(np.max(np.abs(post_norms - 1.0))) > UNIT_NORM_TOLERANCE:
        raise EmbeddingValidationError("Post-normalization vectors failed unit norm tolerance.")
    return np.ascontiguousarray(unit, dtype=np.float32)


def validate_cosine_similarity(vec_a: Any, vec_b: Any, *, expected_dim: int | None = None) -> float:
    np, _, _, _ = _require_encoder_libs()
    a = np.asarray(vec_a, dtype=np.float32).reshape(-1)
    b = np.asarray(vec_b, dtype=np.float32).reshape(-1)
    if a.shape != b.shape or a.ndim != 1 or a.size == 0:
        raise EmbeddingValidationError("Incompatible vector dimensions for cosine similarity.")
    if expected_dim is not None and a.shape[0] != expected_dim:
        raise EmbeddingValidationError(f"Expected vector dimension {expected_dim}, got {a.shape[0]}.")
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        raise EmbeddingValidationError("Cosine similarity requires finite vectors.")
    if (
        abs(float(np.linalg.norm(a)) - 1.0) > UNIT_NORM_TOLERANCE * 10
        or abs(float(np.linalg.norm(b)) - 1.0) > UNIT_NORM_TOLERANCE * 10
    ):
        raise EmbeddingValidationError("Both vectors must be L2-normalized before cosine dot product.")
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


class DualEncoder:
    """Lazy-loading, offline CPU dual encoder pinned to the approved Phase 4.8 recipe."""

    def __init__(
        self,
        recipe: ModelRecipe | None = None,
        *,
        project_root: Path | None = None,
        verify_checksums: bool = True,
        num_threads: int = DEFAULT_MAX_THREADS,
    ) -> None:
        self.recipe = recipe or ModelRecipe.from_json_file()
        self.project_root = project_root or _project_root()
        self.verify_checksums = verify_checksums
        self.num_threads = min(DEFAULT_MAX_THREADS, max(1, int(num_threads)))

        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._np = None
        self._torch = None
        self._model = None
        self._tokenizer = None
        self.cold_load_ms: float | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    def ensure_loaded(self) -> None:
        if self.is_loaded:
            return
        with self._load_lock:
            if self.is_loaded:
                return
            t0 = time.perf_counter()
            np, torch, AutoModel, AutoTokenizer = _require_encoder_libs()
            artifact_path = (
                verify_recipe_artifacts(self.recipe, project_root=self.project_root)
                if self.verify_checksums
                else self.recipe.resolve_artifact_dir(project_root=self.project_root)
            )
            if not artifact_path.is_dir():
                raise ArtifactVerificationError(f"Model artifact directory missing: {artifact_path}")

            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            torch.set_num_threads(self.num_threads)

            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    str(artifact_path), local_files_only=True, trust_remote_code=False
                )
                model = AutoModel.from_pretrained(
                    str(artifact_path), local_files_only=True, trust_remote_code=False
                )
                model.to("cpu")
                model.eval()
            except Exception as exc:
                raise EncoderUnavailableError(f"Failed loading offline encoder model: {exc}") from exc

            self._np = np
            self._torch = torch
            self._tokenizer = tokenizer
            self._model = model
            self.cold_load_ms = (time.perf_counter() - t0) * 1000.0

    def _preprocess_source(
        self,
        source: bytes | BinaryIO | Path | str | PreprocessedImageResult,
        *,
        allowed_root: Path | str | None = None,
    ) -> PreprocessedImageResult:
        if isinstance(source, PreprocessedImageResult):
            return source
        if isinstance(source, (Path, str)):
            return preprocess_image_file(
                source,
                allowed_root=allowed_root,
                target_size=self.recipe.image_resolution,
                mean=self.recipe.normalization_mean,
                std=self.recipe.normalization_std,
            )
        if hasattr(source, "read"):
            from matching.image_preprocessing import read_bounded_stream

            data = read_bounded_stream(source)
            return preprocess_image_bytes(
                data,
                target_size=self.recipe.image_resolution,
                mean=self.recipe.normalization_mean,
                std=self.recipe.normalization_std,
            )
        if isinstance(source, (bytes, bytearray)):
            return preprocess_image_bytes(
                bytes(source),
                target_size=self.recipe.image_resolution,
                mean=self.recipe.normalization_mean,
                std=self.recipe.normalization_std,
            )
        raise ImagePreprocessingError("invalid_source", "Unsupported image input type.")

    def encode_image(
        self,
        source: bytes | BinaryIO | Path | str | PreprocessedImageResult,
        *,
        allowed_root: Path | str | None = None,
    ) -> EncodedImageEmbedding:
        """Validate, preprocess, and encode one image into a `(512,)` FP32 unit vector."""
        return self.encode_image_batch([source], batch_size=1, allowed_root=allowed_root)[0]

    def encode_image_batch(
        self,
        sources: Sequence[bytes | BinaryIO | Path | str | PreprocessedImageResult],
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        allowed_root: Path | str | None = None,
    ) -> list[EncodedImageEmbedding]:
        """Encode validated images in CPU-bounded mini-batches with identical normalization."""
        if not sources:
            raise ImagePreprocessingError("empty_batch", "At least one image source is required.")
        chunk_size = max(1, min(8, int(batch_size)))

        t_prep_start = time.perf_counter()
        preprocessed = [self._preprocess_source(src, allowed_root=allowed_root) for src in sources]
        total_prep_ms = (time.perf_counter() - t_prep_start) * 1000.0
        per_item_prep_ms = total_prep_ms / len(preprocessed)

        self.ensure_loaded()
        assert self._np is not None and self._torch is not None and self._model is not None

        results: list[EncodedImageEmbedding] = []
        for start in range(0, len(preprocessed), chunk_size):
            batch_items = preprocessed[start : start + chunk_size]
            batch_np = stack_image_tensors([item.tensor for item in batch_items])
            t_enc_start = time.perf_counter()
            with self._infer_lock:
                tensor_in = self._torch.from_numpy(batch_np).to("cpu")
                with self._torch.inference_mode():
                    feats = self._model.get_image_features(pixel_values=tensor_in)
                raw = feats.detach().cpu().numpy()
            enc_ms = ((time.perf_counter() - t_enc_start) * 1000.0) / len(batch_items)
            normalized_batch = normalize_and_validate_batch(
                raw, self.recipe.embedding_dimension, np_module=self._np
            )
            for idx, prep_item in enumerate(batch_items):
                results.append(
                    EncodedImageEmbedding(
                        vector=self._np.ascontiguousarray(normalized_batch[idx], dtype=self._np.float32),
                        metadata=prep_item.metadata,
                        recipe_version=self.recipe.recipe_version,
                        recipe_code=self.recipe.code,
                        model_name=self.recipe.model_name,
                        model_revision=self.recipe.model_revision,
                        preprocessing_ms=per_item_prep_ms,
                        encoding_ms=enc_ms,
                    )
                )
        return results

    def encode_text(self, text: str, *, use_alternatives: bool = True) -> EncodedTextEmbeddings:
        """Encode normalized query/description text and bounded Phase 4.5 alternatives."""
        if not isinstance(text, str):
            raise EmbeddingValidationError("Text input must be a string.")
        try:
            prep = preprocess_text(text)
        except PreprocessingError as exc:
            raise EmbeddingValidationError(str(exc)) from exc

        # Keep clean original NFC text paired with bounded Phase 4.5 variants (<= 3 total).
        candidates: list[str] = []
        for candidate in (
            (prep.normalized_text, *prep.alternatives) if use_alternatives else (prep.normalized_text,)
        ):
            c = candidate.strip()
            if c and c not in candidates:
                candidates.append(c)
            if len(candidates) >= 3:
                break
        if not candidates:
            raise EmbeddingValidationError("Processed text produced no encodable content.")

        self.ensure_loaded()
        assert self._np is not None and self._torch is not None
        assert self._tokenizer is not None and self._model is not None

        t_enc_start = time.perf_counter()
        # Guard both Rust fast-tokenizer calls and model forward pass because PreTrainedTokenizerFast
        # mutates truncation/padding state and raises `RuntimeError: Already borrowed` across threads.
        with self._infer_lock:
            raw_lengths = [
                len(self._tokenizer.encode(c, add_special_tokens=True, truncation=False))
                for c in candidates
            ]
            was_truncated = tuple(length > self.recipe.max_token_length for length in raw_lengths)

            encoded_inputs = self._tokenizer(
                candidates,
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=self.recipe.max_token_length,
            )
            encoded_inputs = {k: v.to("cpu") for k, v in encoded_inputs.items()}
            with self._torch.inference_mode():
                feats = self._model.get_text_features(**encoded_inputs)
            raw = feats.detach().cpu().numpy()
        enc_ms = (time.perf_counter() - t_enc_start) * 1000.0

        normalized_variants = normalize_and_validate_batch(
            raw, self.recipe.embedding_dimension, np_module=self._np
        )
        primary = self._np.ascontiguousarray(normalized_variants[0], dtype=self._np.float32)
        return EncodedTextEmbeddings(
            primary_vector=primary,
            variant_vectors=normalized_variants,
            variant_count=len(candidates),
            was_truncated=was_truncated,
            recipe_version=self.recipe.recipe_version,
            recipe_code=self.recipe.code,
            model_name=self.recipe.model_name,
            model_revision=self.recipe.model_revision,
            text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
            encoding_ms=enc_ms,
            encoded_variants=tuple(candidates),
        )

    def encode_ephemeral_query_image(
        self,
        source: bytes | BinaryIO,
        *,
        temp_root: Path | str | None = None,
    ) -> EncodedImageEmbedding:
        """Process a private query upload ephemerally, always cleaning temp storage."""
        with ephemeral_query_image_file(source, temp_root=temp_root) as tmp_path:
            return self.encode_image(tmp_path)

    def close(self) -> None:
        with self._load_lock:
            self._model = None
            self._tokenizer = None
            self._torch = None
            self._np = None
            self.cold_load_ms = None
            gc.collect()

    def __enter__(self) -> "DualEncoder":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


_SHARED_LOCK = threading.Lock()
_SHARED_ENCODERS: dict[tuple[str, str, int, bool], DualEncoder] = {}


def get_shared_encoder(
    recipe: ModelRecipe | None = None,
    *,
    project_root: Path | None = None,
    verify_checksums: bool = True,
    num_threads: int = DEFAULT_MAX_THREADS,
) -> DualEncoder:
    """Return a cached DualEncoder instance per pinned recipe so CPU RAM stays bounded."""
    resolved = recipe or ModelRecipe.from_json_file()
    effective_threads = min(DEFAULT_MAX_THREADS, max(1, int(num_threads)))
    key = (
        resolved.code,
        resolved.model_revision,
        str(resolved.resolve_artifact_dir(project_root=project_root)),
        effective_threads,
        bool(verify_checksums),
    )
    with _SHARED_LOCK:
        enc = _SHARED_ENCODERS.get(key)
        if enc is None:
            enc = DualEncoder(
                resolved,
                project_root=project_root,
                verify_checksums=verify_checksums,
                num_threads=effective_threads,
            )
            _SHARED_ENCODERS[key] = enc
        return enc


def clear_shared_encoders() -> None:
    with _SHARED_LOCK:
        for enc in _SHARED_ENCODERS.values():
            enc.close()
        _SHARED_ENCODERS.clear()


def prewarm_shared_encoder_if_enabled(
    recipe: ModelRecipe | None = None,
    *,
    num_threads: int = DEFAULT_MAX_THREADS,
) -> bool:
    """Optionally pre-load the shared CPU encoder when `MATCHING_PREWARM_ON_STARTUP=1`."""
    if os.environ.get("MATCHING_PREWARM_ON_STARTUP", "0") != "1":
        return False
    enc = get_shared_encoder(recipe=recipe, num_threads=num_threads)
    enc.ensure_loaded()
    return True
