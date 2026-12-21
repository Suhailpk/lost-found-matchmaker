"""Reusable, numerically validated cosine similarity utilities (Phase 4.11).

Pure scoring helpers separated from Django ORM models and API serialization.
Lazy-imports NumPy inside numerical operations so core `.venv` startup requires
no ML packages; recipe compatibility verification runs in pure Python stdlib.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

SIMILARITY_VERSION = "4.11.0"
UNIT_NORM_TOLERANCE = 1e-5
ZERO_NORM_EPSILON = 1e-12
COSINE_FLOAT_TOLERANCE = 1e-5


class MissingNumPyError(ImportError):
    """Raised when vectorized similarity operations execute without NumPy."""


class SimilarityError(ValueError):
    """Base error for similarity scoring validation failures."""


class RecipeCompatibilityError(SimilarityError):
    """Raised when comparing vectors from incompatible model recipes or spaces."""


class VectorValidationError(SimilarityError):
    """Raised when vectors fail dtype, shape, finiteness, zero-norm, or L2 checks."""


@dataclass(frozen=True)
class RecipeIdentity:
    """Canonical descriptor of an embedding vector space."""

    code: str
    model_name: str
    model_revision: str
    dimensions: int
    numeric_dtype: str = "float32"
    normalization: str = "l2"
    artifact_digest: str = ""
    preprocessing_version: str = ""

    @classmethod
    def from_object(cls, obj: Any) -> "RecipeIdentity":
        if isinstance(obj, cls):
            return obj
        dims = getattr(obj, "dimensions", None)
        if dims is None:
            dims = getattr(obj, "embedding_dimension", None)
        if dims is None:
            raise RecipeCompatibilityError("Recipe object is missing dimensions metadata.")
        return cls(
            code=str(getattr(obj, "code", "")),
            model_name=str(getattr(obj, "model_name", "")),
            model_revision=str(getattr(obj, "model_revision", "")),
            dimensions=int(dims),
            numeric_dtype=str(getattr(obj, "numeric_dtype", "float32")),
            normalization=str(getattr(obj, "normalization", "l2")),
            artifact_digest=str(getattr(obj, "artifact_digest", "")),
            preprocessing_version=str(getattr(obj, "preprocessing_version", "")),
        )


def assert_recipes_compatible(left: Any, right: Any) -> RecipeIdentity:
    """Verify two embedding recipes share the exact same vector space (never assume dims alone)."""
    a = RecipeIdentity.from_object(left)
    b = RecipeIdentity.from_object(right)

    if a.dimensions <= 0 or b.dimensions <= 0:
        raise RecipeCompatibilityError("Recipe dimensions must be positive.")

    mismatches: list[str] = []
    if a.code != b.code:
        mismatches.append(f"code ({a.code!r} != {b.code!r})")
    if a.model_name != b.model_name:
        mismatches.append(f"model_name ({a.model_name!r} != {b.model_name!r})")
    if a.model_revision != b.model_revision:
        mismatches.append(f"model_revision ({a.model_revision!r} != {b.model_revision!r})")
    if a.dimensions != b.dimensions:
        mismatches.append(f"dimensions ({a.dimensions} != {b.dimensions})")
    if a.numeric_dtype != b.numeric_dtype:
        mismatches.append(f"numeric_dtype ({a.numeric_dtype!r} != {b.numeric_dtype!r})")
    if a.normalization != b.normalization:
        mismatches.append(f"normalization ({a.normalization!r} != {b.normalization!r})")
    if a.artifact_digest and b.artifact_digest and a.artifact_digest != b.artifact_digest:
        mismatches.append("artifact_digest")
    if a.preprocessing_version and b.preprocessing_version and a.preprocessing_version != b.preprocessing_version:
        mismatches.append(f"preprocessing_version ({a.preprocessing_version!r} != {b.preprocessing_version!r})")

    if mismatches:
        raise RecipeCompatibilityError(
            "Incompatible embedding recipes cannot be compared: " + ", ".join(mismatches)
        )
    return a


def _require_numpy():
    try:
        import numpy as np
    except ImportError as exc:
        raise MissingNumPyError("NumPy is required for dense cosine similarity calculations.") from exc
    return np


def _to_real_float32_array(values: Any, *, name: str):
    np = _require_numpy()
    try:
        arr = np.asarray(values)
    except Exception as exc:
        raise VectorValidationError(f"{name} could not be converted to an array.") from exc

    if arr.dtype == np.bool_ or not np.issubdtype(arr.dtype, np.number) or np.issubdtype(arr.dtype, np.complexfloating):
        raise VectorValidationError(f"{name} must have a real numeric dtype, got {arr.dtype}.")
    arr = np.asarray(arr, dtype=np.float32)
    if not np.all(np.isfinite(arr)):
        raise VectorValidationError(f"{name} contains NaN or Infinity.")
    return np, arr


def validate_unit_vector(
    vector: Any,
    *,
    expected_dimensions: int | None = None,
    norm_tolerance: float = UNIT_NORM_TOLERANCE,
    name: str = "vector",
):
    """Validate a 1-D finite non-zero L2-normalized vector as contiguous `float32`."""
    np, arr = _to_real_float32_array(vector, name=name)
    if arr.ndim != 1:
        raise VectorValidationError(f"{name} must be 1-D (D,), got shape {arr.shape}.")
    if arr.shape[0] <= 0:
        raise VectorValidationError(f"{name} cannot be empty.")
    if expected_dimensions is not None:
        if expected_dimensions <= 0:
            raise VectorValidationError("Expected dimensions must be positive.")
        if arr.shape[0] != expected_dimensions:
            raise VectorValidationError(
                f"{name} expected dimension {expected_dimensions}, got {arr.shape[0]}."
            )

    norm = float(np.linalg.norm(arr.astype(np.float64)))
    if not math.isfinite(norm) or norm <= ZERO_NORM_EPSILON:
        raise VectorValidationError(f"{name} has zero or near-zero norm.")
    if abs(norm - 1.0) > norm_tolerance:
        raise VectorValidationError(f"{name} L2 norm {norm:.7f} exceeds tolerance {norm_tolerance}.")
    return np.ascontiguousarray(arr, dtype=np.float32)


def validate_unit_matrix(
    matrix: Any,
    *,
    expected_dimensions: int,
    allow_empty: bool = False,
    norm_tolerance: float = UNIT_NORM_TOLERANCE,
    name: str = "matrix",
):
    """Validate a 2-D `(N, D)` matrix of finite non-zero L2-normalized row vectors."""
    if expected_dimensions <= 0:
        raise VectorValidationError("Expected dimensions must be positive.")
    np, arr = _to_real_float32_array(matrix, name=name)
    if arr.ndim != 2:
        raise VectorValidationError(f"{name} must be 2-D (N, {expected_dimensions}), got shape {arr.shape}.")
    if arr.shape[1] != expected_dimensions:
        raise VectorValidationError(
            f"{name} expected width {expected_dimensions}, got shape {arr.shape}."
        )
    if arr.shape[0] == 0:
        if allow_empty:
            return np.zeros((0, expected_dimensions), dtype=np.float32)
        raise VectorValidationError(f"{name} cannot be empty.")

    norms = np.linalg.norm(arr.astype(np.float64), axis=1)
    if not np.all(np.isfinite(norms)) or np.any(norms <= ZERO_NORM_EPSILON):
        raise VectorValidationError(f"{name} contains a zero or near-zero vector.")
    max_norm_err = float(np.max(np.abs(norms - 1.0)))
    if max_norm_err > norm_tolerance:
        raise VectorValidationError(
            f"{name} row L2 norm deviation {max_norm_err:.7f} exceeds tolerance {norm_tolerance}."
        )
    return np.ascontiguousarray(arr, dtype=np.float32)


def _clip_cosine_array(np, raw_sims):
    if not np.all(np.isfinite(raw_sims)):
        raise VectorValidationError("Nonfinite cosine similarity values computed.")
    if raw_sims.size > 0:
        max_abs = float(np.max(np.abs(raw_sims)))
        if max_abs > 1.0 + COSINE_FLOAT_TOLERANCE:
            raise VectorValidationError(
                f"Cosine similarity {max_abs:.7f} exceeded [-1, 1] beyond floating-point tolerance."
            )
    return np.ascontiguousarray(np.clip(raw_sims, -1.0, 1.0), dtype=np.float32)


def cosine_similarity_pair(
    vec_a: Any,
    vec_b: Any,
    *,
    expected_dimensions: int | None = None,
) -> float:
    """Compute exact cosine similarity between two L2-normalized 1-D vectors (preserving negatives)."""
    a = validate_unit_vector(vec_a, expected_dimensions=expected_dimensions, name="vec_a")
    b = validate_unit_vector(vec_b, expected_dimensions=a.shape[0], name="vec_b")
    np = _require_numpy()
    raw = float(np.dot(a.astype(np.float64), b.astype(np.float64)))
    if not math.isfinite(raw) or abs(raw) > 1.0 + COSINE_FLOAT_TOLERANCE:
        raise VectorValidationError(f"Cosine value {raw} outside valid unit-vector bounds.")
    return float(max(-1.0, min(1.0, raw)))


def cosine_similarity_vector_vs_matrix(
    query_vec: Any,
    gallery_matrix: Any,
    *,
    expected_dimensions: int | None = None,
):
    """Score one `(D,)` query vector against a `(N, D)` gallery matrix -> `(N,)` float32."""
    q = validate_unit_vector(query_vec, expected_dimensions=expected_dimensions, name="query_vec")
    dims = q.shape[0]
    g = validate_unit_matrix(gallery_matrix, expected_dimensions=dims, allow_empty=True, name="gallery_matrix")
    np = _require_numpy()
    if g.shape[0] == 0:
        return np.zeros((0,), dtype=np.float32)
    raw = g.astype(np.float64) @ q.astype(np.float64)
    return _clip_cosine_array(np, raw)


def cosine_similarity_matrix(
    query_variants_matrix: Any,
    gallery_matrix: Any,
    *,
    expected_dimensions: int | None = None,
):
    """Score `(K, D)` query variants against `(N, D)` gallery matrix -> `(K, N)` float32."""
    np = _require_numpy()
    q_arr = np.asarray(query_variants_matrix)
    if q_arr.ndim != 2 or q_arr.shape[0] == 0:
        raise VectorValidationError(
            f"query_variants_matrix must have shape (K, D) with K >= 1, got {q_arr.shape}."
        )
    dims = expected_dimensions if expected_dimensions is not None else int(q_arr.shape[1])
    q = validate_unit_matrix(q_arr, expected_dimensions=dims, allow_empty=False, name="query_variants_matrix")
    g = validate_unit_matrix(gallery_matrix, expected_dimensions=dims, allow_empty=True, name="gallery_matrix")
    if g.shape[0] == 0:
        return np.zeros((q.shape[0], 0), dtype=np.float32)
    raw = q.astype(np.float64) @ g.astype(np.float64).T
    return _clip_cosine_array(np, raw)


def pool_query_variant_scores(
    similarity_matrix: Any,
    variant_labels: Sequence[str] | None = None,
) -> tuple[Any, tuple[int, ...], tuple[str, ...]]:
    """Aggregate `(K, N)` query-variant scores per image via elementwise maximum."""
    np = _require_numpy()
    mat = np.asarray(similarity_matrix, dtype=np.float32)
    if mat.ndim != 2 or mat.shape[0] == 0:
        raise VectorValidationError(f"Expected (K, N) similarity matrix with K >= 1, got {mat.shape}.")
    if variant_labels is not None and len(variant_labels) != mat.shape[0]:
        raise VectorValidationError("variant_labels length must match query variant count K.")
    if not np.all(np.isfinite(mat)):
        raise VectorValidationError("Similarity matrix contains nonfinite entries.")

    if mat.shape[1] == 0:
        return np.zeros((0,), dtype=np.float32), (), ()

    best_idx = np.argmax(mat, axis=0)
    pooled = np.ascontiguousarray(mat[best_idx, np.arange(mat.shape[1])], dtype=np.float32)
    indices = tuple(int(i) for i in best_idx.tolist())
    labels = tuple(variant_labels[i] for i in indices) if variant_labels is not None else tuple(str(i) for i in indices)
    return pooled, indices, labels
