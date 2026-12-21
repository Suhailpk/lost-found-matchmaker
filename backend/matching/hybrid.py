"""Authorization-safe hybrid multimodal retrieval and score fusion engine (Phase 4.13).

Combines three complementary retrieval signals inside a single authorized request:
  1. TF-IDF multilingual keyword matching (`keywords.py`, Phase 4.7)
  2. CLIP text-to-image cosine retrieval (`text_image.py` / `similarity.py`, Phase 4.11)
  3. CLIP image-to-image cosine retrieval (`image_image.py` / `ephemeral_query_image_file`, Phase 4.12)

Supported query modes:
  - `text`: combines `tfidf` + `clip_text_image` (no fabricated image-image signal)
  - `image`: uses `clip_image_image` only (no fabricated text descriptions or lexical scores)
  - `combined`: combines `tfidf` + `clip_text_image` + `clip_image_image`
  - `auto`: resolves deterministically to `combined`, `text`, or `image` from provided inputs

Reuses `candidates.select_candidates()` and `candidates.revalidate_candidates()` once per
search, performs one bounded PG16 `ItemEmbedding` lookup with mandatory live derivative
SHA-256 verification, shares one `DualEncoder` CPU instance, isolates query images in
`0700`/`0600` per-query directories with `try/finally` cleanup, and separates user-facing
`suggestions` (without uncalibrated raw scores) from internal `ranked` diagnostics.

Note: Neither weighted normalized cosine fusion nor Reciprocal Rank Fusion (RRF) produces
calibrated probabilities. Threshold calibration and held-out evaluation are deferred to
later phases; results are uncalibrated ranked suggestions requiring staff verification.
"""
from __future__ import annotations

import math
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Callable, Mapping, Sequence
from uuid import UUID

from inventory.models import ItemImage
from matching.candidates import (
    CandidateFilter,
    CandidateItem,
    CandidateSnapshot,
    EffectiveFilters,
    revalidate_candidates,
    select_candidates,
)
from matching.embeddings import (
    get_fresh_ready_embeddings,
    vectors_as_float32,
    verify_ready_embedding_source,
)
from matching.encoders import (
    DEFAULT_MAX_THREADS,
    ArtifactVerificationError,
    EncodedImageEmbedding,
    EncodedTextEmbeddings,
    EncoderUnavailableError,
    ModelRecipe,
    ModelRecipeError,
    get_shared_encoder,
)
from matching.encoders import (
    MissingMLDependencyError as MissingEncoderMLDependencyError,
)
from matching.image_image import InvalidQueryImageError, _read_and_validate_query_image
from matching.image_preprocessing import (
    IMAGE_PREPROCESSING_VERSION,
    ImagePreprocessingError,
    PreprocessedImageMetadata,
    PreprocessedImageResult,
    ephemeral_query_image_file,
    read_bounded_stream,
    transform_rgb_to_clip_tensor,
    validate_and_decode_rgb,
)
from matching.keywords import (
    KEYWORDS_VERSION,
    KeywordIndex,
    StaleKeywordIndexError,
    fit_keywords,
    get_or_fit_keywords,
    score_keywords,
    verify_index_freshness,
)
from matching.keywords import (
    MissingMLDependencyError as MissingKeywordMLDependencyError,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding
from matching.similarity import (
    COSINE_FLOAT_TOLERANCE,
    MissingNumPyError,
    RecipeIdentity,
    assert_recipes_compatible,
    cosine_similarity_matrix,
    cosine_similarity_vector_vs_matrix,
    pool_query_variant_scores,
    validate_unit_vector,
)
from matching.text_image import (
    DEFAULT_RECIPE_CODE,
    SUPPORTED_IMAGE_AGGREGATIONS,
    _aggregate_photo_scores,
    _query_count_snapshot,
    build_query_variants,
    verify_model_version_compatible,
)
from matching.text_preprocessing import (
    PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION,
    EmptyInputError,
    PreprocessingError,
    preprocess_text,
)

HYBRID_VERSION = "4.13.0"
NORMALIZATION_VERSION = "4.13.0"
DEFAULT_RRF_K = 60
DEFAULT_TOP_K = 3

SIGNAL_TFIDF = "tfidf"
SIGNAL_CLIP_TEXT_IMAGE = "clip_text_image"
SIGNAL_CLIP_IMAGE_IMAGE = "clip_image_image"
SUPPORTED_SIGNALS = (SIGNAL_TFIDF, SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE)

SUPPORTED_MODES = ("text", "image", "combined")
MODE_TO_SIGNALS: dict[str, tuple[str, ...]] = {
    "text": (SIGNAL_TFIDF, SIGNAL_CLIP_TEXT_IMAGE),
    "image": (SIGNAL_CLIP_IMAGE_IMAGE,),
    "combined": (SIGNAL_TFIDF, SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE),
}

SUPPORTED_FUSION_STRATEGIES = ("weighted", "rrf")
SUPPORTED_NORMALIZATION_METHODS = ("identity", "affine_cosine", "calibrated_piecewise")
SUPPORTED_MISSING_SIGNAL_POLICIES = (
    "fixed_mode_denominator",
    "renormalize_available",
    "require_all_active",
)
SUPPORTED_ENCODER_FAILURE_POLICIES = ("error", "degrade_to_lexical")

# Experimental starting weights documented in Phase 4.13 specification (NOT production-calibrated).
EXPERIMENTAL_WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "text": {SIGNAL_TFIDF: 0.40, SIGNAL_CLIP_TEXT_IMAGE: 0.60},
    "image": {SIGNAL_CLIP_IMAGE_IMAGE: 1.00},
    "combined": {SIGNAL_TFIDF: 0.25, SIGNAL_CLIP_TEXT_IMAGE: 0.30, SIGNAL_CLIP_IMAGE_IMAGE: 0.45},
    "equal_text": {SIGNAL_TFIDF: 0.50, SIGNAL_CLIP_TEXT_IMAGE: 0.50},
    "equal_combined": {SIGNAL_TFIDF: 1.0 / 3.0, SIGNAL_CLIP_TEXT_IMAGE: 1.0 / 3.0, SIGNAL_CLIP_IMAGE_IMAGE: 1.0 / 3.0},
    "text_focused_combined": {SIGNAL_TFIDF: 0.50, SIGNAL_CLIP_TEXT_IMAGE: 0.25, SIGNAL_CLIP_IMAGE_IMAGE: 0.25},
    "image_focused_combined": {SIGNAL_TFIDF: 0.15, SIGNAL_CLIP_TEXT_IMAGE: 0.25, SIGNAL_CLIP_IMAGE_IMAGE: 0.60},
}


class HybridMatchingError(ValueError):
    """Base error with safe machine-readable `failure_code` for hybrid matching."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code


class InvalidHybridQueryError(HybridMatchingError):
    """Raised on empty, malformed, oversized, unsupported-language, or conflicting query inputs."""


class HybridEncoderError(RuntimeError):
    """Raised when required ML encoder infrastructure fails and cannot fulfill the search."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code


@dataclass(frozen=True)
class NormalizationConfig:
    """Explicit score normalization parameters stored separately from model/fusion weights."""

    method: str = "calibrated_piecewise"
    version: str = NORMALIZATION_VERSION
    tfidf_bounds: tuple[float, float] = (0.0, 0.70)
    clip_text_image_bounds: tuple[float, float] = (0.15, 0.40)
    clip_image_image_bounds: tuple[float, float] = (0.35, 0.90)

    def __post_init__(self) -> None:
        if self.method not in SUPPORTED_NORMALIZATION_METHODS:
            raise ValueError(f"Unsupported normalization method: {self.method!r}")
        for attr in ("tfidf_bounds", "clip_text_image_bounds", "clip_image_image_bounds"):
            lo, hi = getattr(self, attr)
            if (
                isinstance(lo, bool)
                or isinstance(hi, bool)
                or not (math.isfinite(lo) and math.isfinite(hi))
                or lo >= hi
            ):
                raise ValueError(f"Invalid calibration bounds for {attr}: {(lo, hi)!r}")


@dataclass(frozen=True)
class FusionConfig:
    """Configuration for weighted score fusion or Reciprocal Rank Fusion (RRF)."""

    strategy: str = "weighted"
    weights: Mapping[str, float] | None = None
    rrf_k: int = DEFAULT_RRF_K
    rrf_weights: Mapping[str, float] | None = None
    rrf_top_n: int | None = None
    missing_signal_policy: str = "fixed_mode_denominator"
    encoder_failure_policy: str = "error"
    image_aggregation: str = "max"
    normalization: NormalizationConfig = NormalizationConfig()

    def __post_init__(self) -> None:
        if self.strategy not in SUPPORTED_FUSION_STRATEGIES:
            raise ValueError(f"Unsupported fusion strategy: {self.strategy!r}")
        if isinstance(self.rrf_k, bool) or not isinstance(self.rrf_k, int) or self.rrf_k < 1:
            raise ValueError("rrf_k must be a positive integer >= 1.")
        if self.rrf_top_n is not None and (
            isinstance(self.rrf_top_n, bool) or not isinstance(self.rrf_top_n, int) or self.rrf_top_n < 1
        ):
            raise ValueError("rrf_top_n must be None or a positive integer >= 1.")
        if self.missing_signal_policy not in SUPPORTED_MISSING_SIGNAL_POLICIES:
            raise ValueError(f"Unsupported missing_signal_policy: {self.missing_signal_policy!r}")
        if self.encoder_failure_policy not in SUPPORTED_ENCODER_FAILURE_POLICIES:
            raise ValueError(f"Unsupported encoder_failure_policy: {self.encoder_failure_policy!r}")
        if self.image_aggregation not in SUPPORTED_IMAGE_AGGREGATIONS:
            raise ValueError(f"Unsupported image_aggregation mode: {self.image_aggregation!r}")
        if self.weights is not None:
            validate_fusion_weights(self.weights)
        if self.rrf_weights is not None:
            validate_fusion_weights(self.rrf_weights)


@dataclass(frozen=True)
class HybridPublicSuggestion:
    """Safe project-facing ranked suggestion (no raw scores, paths, or internal diagnostics)."""

    rank: int
    item_public_id: UUID
    publication_revision: UUID
    category_public_id: UUID
    category_code: str
    category_name_en: str
    category_name_ml: str
    location_label: str
    found_on: Any
    has_photo_exception: bool
    winning_image_public_id: UUID | None
    winning_preview_token: UUID | None
    requires_staff_verification: bool = True
    threshold_calibrated: bool = False


@dataclass(frozen=True)
class HybridCandidateDiagnostic:
    """Internal diagnostic breakdown for one distinct eligible FoundItem."""

    item_public_id: UUID
    rank: int
    final_score: float
    fusion_strategy: str
    matching_mode: str
    publication_revision: UUID
    available_signals: tuple[str, ...]
    missing_signals: tuple[str, ...]
    raw_scores: dict[str, float | None]
    normalized_scores: dict[str, float | None]
    signal_ranks: dict[str, int | None]
    evidence_coverage: float
    winning_image_public_id: UUID | None
    winning_preview_token: UUID | None
    winning_input_digest: str | None
    contributing_image_count: int
    winning_variant_index: int | None
    winning_variant_label: str | None
    exact_copy_detected: bool
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class HybridDiagnostics:
    candidate_count: int
    scored_item_count: int
    suggestion_count: int
    candidates_with_ready_embeddings: int
    candidates_without_preview_count: int
    photo_exception_candidate_count: int
    ready_embedding_count: int
    missing_embedding_count: int
    failed_embedding_count: int
    stale_embedding_count: int
    stale_checksum_count: int
    missing_derivative_count: int
    invalid_vector_count: int
    excluded_during_revalidation_count: int
    tfidf_zero_signal: bool
    degraded_lexical_only: bool
    exact_copy_match_count: int
    active_signals: tuple[str, ...]
    unavailable_signals: tuple[str, ...]
    truncated_variants: tuple[bool, ...]
    query_image_format: str | None
    query_original_dimensions: tuple[int, int] | None
    query_oriented_dimensions: tuple[int, int] | None
    query_had_exif_stripped: bool | None
    query_had_alpha_flattened: bool | None
    cleanup_error_codes: tuple[str, ...] = ()
    temp_cleanup_verified: bool = True


@dataclass(frozen=True)
class HybridTimings:
    candidate_filter_ms: float
    input_validation_ms: float
    keyword_fit_ms: float
    keyword_score_ms: float
    text_encoding_ms: float
    image_preprocessing_ms: float
    image_encoding_ms: float
    db_retrieval_ms: float
    checksum_validation_ms: float
    similarity_scoring_ms: float
    fusion_ms: float
    revalidation_ms: float
    cleanup_ms: float
    total_ms: float
    db_queries: int


@dataclass(frozen=True)
class HybridSearchResult:
    status: str  # ok | empty_candidates | no_image_signals | no_matching_signals | degraded_lexical_only
    hybrid_version: str
    matching_mode: str
    fusion_strategy: str
    normalization_method: str
    normalization_version: str
    missing_signal_policy: str
    weights_used: dict[str, float]
    rrf_k: int | None
    image_aggregation: str
    threshold_status: str
    requires_staff_verification: bool
    recipe_code: str | None
    model_name: str | None
    model_revision: str | None
    artifact_digest: str | None
    preprocessing_version: str | None
    text_preprocessing_version: str
    image_preprocessing_version: str
    effective_filters: EffectiveFilters
    suggestions: tuple[HybridPublicSuggestion, ...]
    ranked: tuple[HybridCandidateDiagnostic, ...]
    candidate_count: int
    scored_item_count: int
    diagnostics: HybridDiagnostics
    timings: HybridTimings
    notices: tuple[str, ...] = ()


def validate_fusion_weights(
    weights: Mapping[str, float],
    *,
    allowed_signals: Sequence[str] = SUPPORTED_SIGNALS,
    require_signals: Sequence[str] | None = None,
) -> dict[str, float]:
    """Validate finite, non-negative fusion weights over recognized signals and normalize them."""
    if not isinstance(weights, Mapping) or not weights:
        raise ValueError("Fusion weights must be a non-empty mapping.")
    allowed_set = set(allowed_signals)
    cleaned: dict[str, float] = {}
    for key, val in weights.items():
        if key not in allowed_set:
            raise ValueError(f"Unrecognized fusion signal {key!r}; allowed: {sorted(allowed_set)}.")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"Fusion weight for {key!r} must be a real number, got {type(val).__name__}.")
        fval = float(val)
        if not math.isfinite(fval) or fval < 0.0:
            raise ValueError(f"Fusion weight for {key!r} must be finite and non-negative, got {val!r}.")
        cleaned[key] = fval

    target_keys = tuple(require_signals) if require_signals is not None else tuple(cleaned.keys())
    total = sum(cleaned.get(k, 0.0) for k in target_keys)
    if not math.isfinite(total) or total <= 0.0:
        raise ValueError("Sum of active fusion weights must be strictly positive and finite.")
    return {k: cleaned.get(k, 0.0) / total for k in target_keys if cleaned.get(k, 0.0) > 0.0}


def validate_raw_signal_score(signal: str, raw_score: float) -> float:
    """Validate finiteness and modality domain bounds for a raw similarity score."""
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        raise ValueError(f"Score for {signal!r} must be numeric, got {type(raw_score).__name__}.")
    val = float(raw_score)
    if not math.isfinite(val):
        raise ValueError(f"Nonfinite score encountered for {signal!r}: {raw_score!r}.")
    if signal == SIGNAL_TFIDF:
        if val < -1e-6 or val > 1.0 + COSINE_FLOAT_TOLERANCE:
            raise ValueError(f"TF-IDF score {val} outside expected [0.0, 1.0] range.")
        return max(0.0, min(1.0, val))
    if signal in (SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE):
        if abs(val) > 1.0 + COSINE_FLOAT_TOLERANCE:
            raise ValueError(f"CLIP cosine score {val} outside expected [-1.0, 1.0] range.")
        return max(-1.0, min(1.0, val))
    raise ValueError(f"Unknown signal {signal!r}.")


def normalize_signal_score(
    signal: str,
    raw_score: float,
    config: NormalizationConfig,
) -> float:
    """Deterministically normalize a validated raw score without per-query min-max scaling."""
    val = validate_raw_signal_score(signal, raw_score)
    if config.method == "identity":
        return val
    if config.method == "affine_cosine":
        if signal == SIGNAL_TFIDF:
            return val
        return (val + 1.0) * 0.5

    # calibrated_piecewise: pre-registered fixed affine stretch clipped to [0.0, 1.0].
    if signal == SIGNAL_TFIDF:
        lo, hi = config.tfidf_bounds
    elif signal == SIGNAL_CLIP_TEXT_IMAGE:
        lo, hi = config.clip_text_image_bounds
    else:
        lo, hi = config.clip_image_image_bounds
    scaled = (val - lo) / (hi - lo)
    return float(max(0.0, min(1.0, scaled)))


def resolve_query_mode(
    mode: str,
    *,
    query_text: str | None,
    image_source: bytes | bytearray | BinaryIO | None,
) -> str:
    """Resolve explicit or `auto` hybrid query mode and reject missing/conflicting combinations."""
    has_text = query_text is not None and bool(str(query_text).strip()) if isinstance(query_text, str) else (query_text is not None)
    has_image = image_source is not None

    if mode == "auto":
        if has_text and has_image:
            return "combined"
        if has_text:
            return "text"
        if has_image:
            return "image"
        raise InvalidHybridQueryError("empty_query", "Provide a search description, an image upload, or both.")

    if mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported matching mode {mode!r}; expected 'auto' or {SUPPORTED_MODES}.")
    if mode == "text":
        if has_image:
            raise InvalidHybridQueryError("unexpected_image", "Text-only mode does not accept an image upload.")
        if not has_text:
            raise InvalidHybridQueryError("empty_text", "Provide non-empty search text for text-only matching.")
    elif mode == "image":
        if has_text:
            raise InvalidHybridQueryError("unexpected_text", "Image-only mode does not accept query text.")
        if not has_image:
            raise InvalidHybridQueryError("empty_image", "Provide a query image upload for image-only matching.")
    else:  # combined
        if not has_text or not has_image:
            raise InvalidHybridQueryError(
                "missing_combined_modality",
                "Combined mode requires both valid search text and a valid query image.",
            )
    return mode


def _validate_and_preprocess_text_input(query_text: str, *, use_alternatives: bool) -> tuple[str, ...]:
    if not isinstance(query_text, str):
        raise InvalidHybridQueryError("invalid_text", "Query text must be a string.")
    if not query_text.strip():
        raise InvalidHybridQueryError("empty_text", "Query text cannot be empty or whitespace.")
    try:
        preprocess_text(query_text)
        return build_query_variants(query_text, use_alternatives=use_alternatives)
    except EmptyInputError as exc:
        # Distinguish unsupported non-Malayalam/non-Latin alphabetic scripts from pure punctuation.
        stripped = unicodedata.normalize("NFC", query_text).strip()
        if any(unicodedata.category(ch).startswith("L") for ch in stripped):
            raise InvalidHybridQueryError(
                "unsupported_language",
                "Query text contains characters outside supported English/Malayalam/Manglish scripts.",
            ) from exc
        raise InvalidHybridQueryError("empty_text", str(exc)) from exc
    except (PreprocessingError, ValueError) as exc:
        code = "oversized_input" if "maximum allowed" in str(exc).lower() else "invalid_text"
        raise InvalidHybridQueryError(code, str(exc)) from exc


def compute_weighted_fusion(
    candidate_raw_scores: Mapping[UUID, Mapping[str, float | None]],
    *,
    active_signals: Sequence[str],
    weights: Mapping[str, float],
    normalization: NormalizationConfig,
    missing_signal_policy: str = "fixed_mode_denominator",
    expected_mode_weights: Mapping[str, float] | None = None,
) -> dict[UUID, tuple[float, dict[str, float | None], float]]:
    """Compute item-level weighted normalized fusion scores.

    Returns `{item_id: (final_score, normalized_scores_dict, evidence_coverage)}`.
    """
    if missing_signal_policy not in SUPPORTED_MISSING_SIGNAL_POLICIES:
        raise ValueError(f"Unsupported missing_signal_policy: {missing_signal_policy!r}")
    if expected_mode_weights is not None:
        base_weights = validate_fusion_weights(expected_mode_weights, require_signals=tuple(expected_mode_weights.keys()))
        mode_weight_total = sum(base_weights.values())
        norm_weights = {s: base_weights.get(s, 0.0) for s in active_signals if base_weights.get(s, 0.0) > 0.0}
        expected_signal_count = len(base_weights)
    else:
        norm_weights = validate_fusion_weights(weights, require_signals=active_signals)
        mode_weight_total = sum(norm_weights.values())
        expected_signal_count = len(active_signals)
    out: dict[UUID, tuple[float, dict[str, float | None], float]] = {}

    for item_id, sig_map in candidate_raw_scores.items():
        norm_map: dict[str, float | None] = {s: None for s in SUPPORTED_SIGNALS}
        available_sigs: list[str] = []
        for s in active_signals:
            raw_val = sig_map.get(s)
            if raw_val is not None:
                norm_map[s] = normalize_signal_score(s, raw_val, normalization)
                available_sigs.append(s)

        if not available_sigs:
            continue

        if missing_signal_policy == "require_all_active" and len(available_sigs) != expected_signal_count:
            continue

        # Require at least one signal with >0 raw/normalized contribution or valid positive evidence
        # so candidates with only missing image signals and 0.0 TF-IDF do not surface as bogus hits.
        avail_weight_sum = sum(norm_weights.get(s, 0.0) for s in available_sigs)
        coverage = float(avail_weight_sum / mode_weight_total) if mode_weight_total > 0 else 0.0

        numerator = sum(norm_weights.get(s, 0.0) * float(norm_map[s]) for s in available_sigs)
        if missing_signal_policy == "renormalize_available":
            if avail_weight_sum <= 0.0:
                continue
            final_score = float(numerator / avail_weight_sum)
        else:  # fixed_mode_denominator or require_all_active (where avail == active)
            final_score = float(numerator / mode_weight_total)

        out[item_id] = (final_score, norm_map, coverage)
    return out


def compute_rrf_fusion(
    candidate_raw_scores: Mapping[UUID, Mapping[str, float | None]],
    *,
    active_signals: Sequence[str],
    normalization: NormalizationConfig,
    rrf_k: int = DEFAULT_RRF_K,
    rrf_weights: Mapping[str, float] | None = None,
    rrf_top_n: int | None = None,
    missing_signal_policy: str = "fixed_mode_denominator",
) -> dict[UUID, tuple[float, dict[str, float | None], dict[str, int | None], float]]:
    """Compute Reciprocal Rank Fusion: `sum(w_s / (rrf_k + rank_s))` with 1-based ranks."""
    if isinstance(rrf_k, bool) or not isinstance(rrf_k, int) or rrf_k < 1:
        raise ValueError("rrf_k must be a positive integer >= 1.")
    if rrf_top_n is not None and (isinstance(rrf_top_n, bool) or not isinstance(rrf_top_n, int) or rrf_top_n < 1):
        raise ValueError("rrf_top_n must be None or >= 1.")

    if rrf_weights is not None:
        raw_rrf_w = dict(rrf_weights)
        for s in raw_rrf_w:
            if s not in SUPPORTED_SIGNALS:
                raise ValueError(f"Unrecognized RRF signal: {s!r}")
            v = raw_rrf_w[s]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) or float(v) < 0.0:
                raise ValueError(f"Invalid RRF weight for {s!r}: {v!r}")
        sig_weights = {s: float(raw_rrf_w.get(s, 0.0)) for s in active_signals}
        if sum(sig_weights.values()) <= 0.0:
            raise ValueError("Sum of active RRF weights must be positive.")
    else:
        sig_weights = {s: 1.0 for s in active_signals}

    # Build deterministic 1-based rank lists per active signal.
    signal_ranks_map: dict[str, dict[UUID, int]] = {s: {} for s in active_signals}
    norm_cache: dict[UUID, dict[str, float | None]] = {
        iid: {s: None for s in SUPPORTED_SIGNALS} for iid in candidate_raw_scores
    }

    for iid, smap in candidate_raw_scores.items():
        for s in active_signals:
            raw_v = smap.get(s)
            if raw_v is not None:
                norm_cache[iid][s] = normalize_signal_score(s, raw_v, normalization)

    for s in active_signals:
        if sig_weights.get(s, 0.0) <= 0.0:
            continue
        scored_items: list[tuple[UUID, float]] = []
        for iid, smap in candidate_raw_scores.items():
            raw_v = smap.get(s)
            if raw_v is None:
                continue
            # Zero TF-IDF overlap does not claim a rank position in RRF.
            if s == SIGNAL_TFIDF and float(raw_v) <= 0.0:
                continue
            scored_items.append((iid, float(norm_cache[iid][s])))
        scored_items.sort(key=lambda pair: (-pair[1], str(pair[0])))
        if rrf_top_n is not None:
            scored_items = scored_items[:rrf_top_n]
        for rank_idx, (iid, _) in enumerate(scored_items, start=1):
            signal_ranks_map[s][iid] = rank_idx

    total_active_w = sum(sig_weights.values())
    out: dict[UUID, tuple[float, dict[str, float | None], dict[str, int | None], float]] = {}
    for iid, smap in candidate_raw_scores.items():
        avail_sigs = [s for s in active_signals if smap.get(s) is not None]
        if missing_signal_policy == "require_all_active" and len(avail_sigs) != len(active_signals):
            continue
        rank_map: dict[str, int | None] = {s: None for s in SUPPORTED_SIGNALS}
        rrf_score = 0.0
        in_union = False
        for s in active_signals:
            r = signal_ranks_map[s].get(iid)
            if r is not None:
                rank_map[s] = r
                rrf_score += sig_weights[s] / float(rrf_k + r)
                in_union = True
        if not in_union:
            continue
        avail_w = sum(sig_weights[s] for s in avail_sigs if sig_weights.get(s, 0.0) > 0.0)
        coverage = float(avail_w / total_active_w) if total_active_w > 0 else 0.0
        out[iid] = (float(rrf_score), norm_cache[iid], rank_map, coverage)
    return out


def _empty_result(
    *,
    status: str,
    resolved_mode: str,
    cfg: FusionConfig,
    weights_used: dict[str, float],
    model_version: EmbeddingModelVersion | None,
    effective_filters: EffectiveFilters,
    candidate_count: int,
    diagnostics: HybridDiagnostics,
    timings: HybridTimings,
    notices: tuple[str, ...] = (),
) -> HybridSearchResult:
    return HybridSearchResult(
        status=status,
        hybrid_version=HYBRID_VERSION,
        matching_mode=resolved_mode,
        fusion_strategy=cfg.strategy,
        normalization_method=cfg.normalization.method,
        normalization_version=cfg.normalization.version,
        missing_signal_policy=cfg.missing_signal_policy,
        weights_used=weights_used,
        rrf_k=cfg.rrf_k if cfg.strategy == "rrf" else None,
        image_aggregation=cfg.image_aggregation,
        threshold_status="uncalibrated_ranked_suggestions",
        requires_staff_verification=True,
        recipe_code=model_version.code if model_version else None,
        model_name=model_version.model_name if model_version else None,
        model_revision=model_version.model_revision if model_version else None,
        artifact_digest=model_version.artifact_digest if model_version else None,
        preprocessing_version=model_version.preprocessing_version if model_version else None,
        text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
        image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
        effective_filters=effective_filters,
        suggestions=(),
        ranked=(),
        candidate_count=candidate_count,
        scored_item_count=0,
        diagnostics=diagnostics,
        timings=timings,
        notices=notices,
    )


def _read_and_validate_query_image_with_rgb(
    source: bytes | bytearray | BinaryIO,
) -> tuple[bytes, PreprocessedImageMetadata, Any]:
    """Read bounded upload once and retain clean EXIF-stripped RGB Image until after encoding."""
    if isinstance(source, (str, Path)):
        raise InvalidQueryImageError(
            "invalid_source",
            "Query image must be provided as bounded bytes or binary stream, not a filesystem path.",
        )
    try:
        if hasattr(source, "read"):
            raw = read_bounded_stream(source)
        elif isinstance(source, (bytes, bytearray)):
            raw = bytes(source)
        else:
            raise InvalidQueryImageError(
                "invalid_source",
                "Query image source must be bytes or a readable binary stream.",
            )
        clean_rgb, meta = validate_and_decode_rgb(raw)
        return raw, meta, clean_rgb
    except InvalidQueryImageError:
        raise
    except ImagePreprocessingError as exc:
        raise InvalidQueryImageError(exc.failure_code, str(exc)) from exc


def search_hybrid(
    actor,
    filters: CandidateFilter | EffectiveFilters,
    *,
    query_text: str | None = None,
    image_source: bytes | bytearray | BinaryIO | None = None,
    report_id: UUID | str | None = None,
    mode: str = "auto",
    fusion_config: FusionConfig | None = None,
    keyword_method: str = "combined",
    keyword_index: KeywordIndex | None = None,
    use_alternatives: bool = True,
    recipe_code: str = DEFAULT_RECIPE_CODE,
    recipe: ModelRecipe | None = None,
    num_threads: int = DEFAULT_MAX_THREADS,
    temp_root: Path | str | None = None,
    text_encode_fn: Callable[[str, bool], EncodedTextEmbeddings] | None = None,
    image_encode_fn: Callable[[Path], EncodedImageEmbedding] | None = None,
    top_k: int | None = DEFAULT_TOP_K,
    suggestion_limit: int | None = DEFAULT_TOP_K,
    _prevalidated_image: tuple[bytes, PreprocessedImageMetadata, Any] | None = None,
) -> HybridSearchResult:
    """Execute authorization-safe hybrid lexical + multimodal retrieval in one pass."""
    if top_k is not None and top_k < 0:
        raise ValueError("top_k cannot be negative.")
    if suggestion_limit is not None and suggestion_limit < 0:
        raise ValueError("suggestion_limit cannot be negative.")
    if keyword_method not in {"literal_raw", "literal_nfc", "word", "char", "combined"}:
        raise ValueError(f"Unsupported keyword_method: {keyword_method!r}")

    cfg = fusion_config or FusionConfig()
    t_total_start = time.perf_counter()
    q_start = _query_count_snapshot()

    # Step 1: Authorize actor & scope BEFORE decoding uploads, fitting TF-IDF, or loading CLIP.
    t_cand_start = time.perf_counter()
    snapshot: CandidateSnapshot = select_candidates(actor, filters, report_id=report_id)
    candidate_filter_ms = (time.perf_counter() - t_cand_start) * 1000.0

    # Step 2: Validate mode & query inputs deterministically.
    t_val_start = time.perf_counter()
    resolved_mode = resolve_query_mode(mode, query_text=query_text, image_source=image_source)
    expected_signals = MODE_TO_SIGNALS[resolved_mode]

    # Resolve weights matching the active mode (custom weights must cover active signals or error cleanly).
    if cfg.weights is not None:
        relevant_weights = {s: cfg.weights[s] for s in expected_signals if s in cfg.weights}
        if not relevant_weights:
            raise ValueError(f"Configured weights {dict(cfg.weights)!r} do not cover mode {resolved_mode!r}.")
        weights_used = validate_fusion_weights(relevant_weights, require_signals=tuple(relevant_weights.keys()))
    else:
        weights_used = validate_fusion_weights(
            EXPERIMENTAL_WEIGHT_PRESETS[resolved_mode],
            require_signals=expected_signals,
        )

    variants: tuple[str, ...] = ()
    if SIGNAL_TFIDF in expected_signals or SIGNAL_CLIP_TEXT_IMAGE in expected_signals:
        assert query_text is not None
        variants = _validate_and_preprocess_text_input(query_text, use_alternatives=use_alternatives)

    raw_bytes = b""
    query_meta: PreprocessedImageMetadata | None = None
    query_clean_rgb: Any = None
    owns_clean_rgb = False
    if SIGNAL_CLIP_IMAGE_IMAGE in expected_signals:
        if _prevalidated_image is not None:
            raw_bytes, query_meta, query_clean_rgb = _prevalidated_image
        else:
            assert image_source is not None
            raw_bytes, query_meta, query_clean_rgb = _read_and_validate_query_image_with_rgb(image_source)
            owns_clean_rgb = True
    try:
        return _execute_search_hybrid_body(
            actor=actor,
            snapshot=snapshot,
            candidate_filter_ms=candidate_filter_ms,
            t_total_start=t_total_start,
            t_val_start=t_val_start,
            q_start=q_start,
            resolved_mode=resolved_mode,
            expected_signals=expected_signals,
            cfg=cfg,
            weights_used=weights_used,
            variants=variants,
            raw_bytes=raw_bytes,
            query_meta=query_meta,
            query_clean_rgb=query_clean_rgb,
            query_text=query_text,
            keyword_method=keyword_method,
            keyword_index=keyword_index,
            use_alternatives=use_alternatives,
            recipe_code=recipe_code,
            recipe=recipe,
            num_threads=num_threads,
            temp_root=temp_root,
            text_encode_fn=text_encode_fn,
            image_encode_fn=image_encode_fn,
            top_k=top_k,
            suggestion_limit=suggestion_limit,
        )
    finally:
        if owns_clean_rgb and query_clean_rgb is not None:
            try:
                query_clean_rgb.close()
            except Exception:
                pass


def _execute_search_hybrid_body(
    *,
    actor,
    snapshot: CandidateSnapshot,
    candidate_filter_ms: float,
    t_total_start: float,
    t_val_start: float,
    q_start: int,
    resolved_mode: str,
    expected_signals: tuple[str, ...],
    cfg: FusionConfig,
    weights_used: dict[str, float],
    variants: tuple[str, ...],
    raw_bytes: bytes,
    query_meta: PreprocessedImageMetadata | None,
    query_clean_rgb: Any,
    query_text: str | None,
    keyword_method: str,
    keyword_index: KeywordIndex | None,
    use_alternatives: bool,
    recipe_code: str,
    recipe: ModelRecipe | None,
    num_threads: int,
    temp_root: Path | str | None,
    text_encode_fn: Callable[[str, bool], EncodedTextEmbeddings] | None,
    image_encode_fn: Callable[[Path], EncodedImageEmbedding] | None,
    top_k: int | None,
    suggestion_limit: int | None,
) -> HybridSearchResult:
    input_validation_ms = (time.perf_counter() - t_val_start) * 1000.0

    # Step 3: Validate pinned model recipe & registered PostgreSQL EmbeddingModelVersion.
    active_recipe = recipe or ModelRecipe.from_json_file()
    if recipe_code and recipe_code != active_recipe.code:
        raise ModelRecipeError(
            f"Requested recipe_code {recipe_code!r} does not match pinned recipe {active_recipe.code!r}."
        )
    model_version = EmbeddingModelVersion.objects.filter(code=active_recipe.code).first()
    if model_version is None:
        raise ModelRecipeError(f"EmbeddingModelVersion {active_recipe.code!r} is not registered in PostgreSQL.")
    verify_model_version_compatible(model_version, active_recipe)

    # Step 4: Empty authorized candidates short-circuit cleanly.
    if not snapshot.candidates:
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return _empty_result(
            status="empty_candidates",
            resolved_mode=resolved_mode,
            cfg=cfg,
            weights_used=weights_used,
            model_version=model_version,
            effective_filters=snapshot.effective_filters,
            candidate_count=0,
            diagnostics=HybridDiagnostics(
                candidate_count=0,
                scored_item_count=0,
                suggestion_count=0,
                candidates_with_ready_embeddings=0,
                candidates_without_preview_count=0,
                photo_exception_candidate_count=0,
                ready_embedding_count=0,
                missing_embedding_count=0,
                failed_embedding_count=0,
                stale_embedding_count=0,
                stale_checksum_count=0,
                missing_derivative_count=0,
                invalid_vector_count=0,
                excluded_during_revalidation_count=0,
                tfidf_zero_signal=False,
                degraded_lexical_only=False,
                exact_copy_match_count=0,
                active_signals=(),
                unavailable_signals=(),
                truncated_variants=(),
                query_image_format=query_meta.image_format if query_meta else None,
                query_original_dimensions=(query_meta.original_width, query_meta.original_height) if query_meta else None,
                query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height) if query_meta else None,
                query_had_exif_stripped=query_meta.had_exif_or_metadata if query_meta else None,
                query_had_alpha_flattened=query_meta.had_alpha if query_meta else None,
            ),
            timings=HybridTimings(
                candidate_filter_ms=candidate_filter_ms,
                input_validation_ms=input_validation_ms,
                keyword_fit_ms=0.0,
                keyword_score_ms=0.0,
                text_encoding_ms=0.0,
                image_preprocessing_ms=0.0,
                image_encoding_ms=0.0,
                db_retrieval_ms=0.0,
                checksum_validation_ms=0.0,
                similarity_scoring_ms=0.0,
                fusion_ms=0.0,
                revalidation_ms=0.0,
                cleanup_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=snapshot.notices,
        )

    notices_list = list(snapshot.notices)

    # Step 5: Compute TF-IDF scores once (when text is part of mode).
    keyword_fit_ms = 0.0
    keyword_score_ms = 0.0
    tfidf_by_item: dict[UUID, float] = {}
    tfidf_zero_signal = False
    tfidf_available = False
    if SIGNAL_TFIDF in expected_signals:
        assert query_text is not None
        try:
            if keyword_index is not None:
                if not verify_index_freshness(snapshot, keyword_index):
                    raise StaleKeywordIndexError("Provided keyword_index is stale relative to snapshot.")
                kw_index = keyword_index
            else:
                t_fit_start = time.perf_counter()
                kw_index = get_or_fit_keywords(snapshot)
                keyword_fit_ms = (time.perf_counter() - t_fit_start) * 1000.0
            t_kw_start = time.perf_counter()
            kw_out = score_keywords(
                query_text,
                kw_index,
                snapshot=snapshot,
                method=keyword_method,
                use_alternatives=use_alternatives,
            )
            keyword_score_ms = (time.perf_counter() - t_kw_start) * 1000.0
            tfidf_zero_signal = bool(kw_out.zero_signal)
            tfidf_available = not kw_index.is_empty
            for ks in kw_out.scores:
                tfidf_by_item[ks.item_public_id] = float(ks.score)
        except MissingKeywordMLDependencyError as exc:
            raise HybridEncoderError(
                "keyword_dependency_missing",
                "TF-IDF matching dependencies are unavailable in the current environment.",
            ) from exc

    # Step 6: Single bounded PG16 lookup & mandatory SHA-256 verification for CLIP image embeddings.
    preview_public_ids: list[UUID] = []
    preview_meta_by_img_pub_id: dict[UUID, tuple[CandidateItem, UUID]] = {}
    no_preview_count = 0
    photo_exception_count = 0
    for cand in snapshot.candidates:
        if cand.has_photo_exception:
            photo_exception_count += 1
        if not cand.previews:
            no_preview_count += 1
            continue
        for p in cand.previews:
            preview_public_ids.append(p.image_public_id)
            preview_meta_by_img_pub_id[p.image_public_id] = (cand, p.preview_token)

    t_db_start = time.perf_counter()
    if preview_public_ids:
        img_rows = list(ItemImage.objects.filter(public_id__in=preview_public_ids).values("id", "public_id"))
        img_id_to_pub = {row["id"]: row["public_id"] for row in img_rows}
        bounded_db_image_ids = list(img_id_to_pub.keys())
    else:
        img_id_to_pub = {}
        bounded_db_image_ids = []
    db_retrieval_ms = (time.perf_counter() - t_db_start) * 1000.0

    t_chk_start = time.perf_counter()
    fresh_res = get_fresh_ready_embeddings(
        model_version,
        image_ids=bounded_db_image_ids,
        verify_checksums=True,
    )
    checksum_validation_ms = (time.perf_counter() - t_chk_start) * 1000.0

    matched_embeddings: list[ItemEmbedding] = []
    snapshot_mismatch_count = 0
    for emb in fresh_res.valid_embeddings:
        img_pub_id = img_id_to_pub.get(emb.image_id)
        if img_pub_id is None or img_pub_id not in preview_meta_by_img_pub_id:
            snapshot_mismatch_count += 1
            continue
        snap_cand, snap_token = preview_meta_by_img_pub_id[img_pub_id]
        if emb.publication_revision != snap_cand.publication_revision or emb.preview_token != snap_token:
            snapshot_mismatch_count += 1
            continue
        matched_embeddings.append(emb)

    accounted_fresh = (
        len(fresh_res.valid_embeddings)
        + len(fresh_res.stale_checksum_image_ids)
        + len(fresh_res.missing_derivative_image_ids)
        + len(fresh_res.invalid_vector_image_ids)
    )
    if bounded_db_image_ids and accounted_fresh < len(bounded_db_image_ids):
        status_by_img_id = {
            row["image_id"]: row["status"]
            for row in ItemEmbedding.objects.filter(
                model_version=model_version, image_id__in=bounded_db_image_ids
            ).values("image_id", "status")
        }
        missing_emb_count = sum(1 for img_id in bounded_db_image_ids if img_id not in status_by_img_id)
        failed_emb_count = sum(1 for st in status_by_img_id.values() if st == ItemEmbedding.Status.FAILED)
        stale_emb_count = (
            sum(1 for st in status_by_img_id.values() if st == ItemEmbedding.Status.STALE) + snapshot_mismatch_count
        )
    else:
        missing_emb_count = 0
        failed_emb_count = 0
        stale_emb_count = snapshot_mismatch_count

    if not matched_embeddings and resolved_mode == "image":
        raw_bytes = b""
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return _empty_result(
            status="no_image_signals",
            resolved_mode=resolved_mode,
            cfg=cfg,
            weights_used=weights_used,
            model_version=model_version,
            effective_filters=snapshot.effective_filters,
            candidate_count=len(snapshot.candidates),
            diagnostics=HybridDiagnostics(
                candidate_count=len(snapshot.candidates),
                scored_item_count=0,
                suggestion_count=0,
                candidates_with_ready_embeddings=0,
                candidates_without_preview_count=no_preview_count,
                photo_exception_candidate_count=photo_exception_count,
                ready_embedding_count=0,
                missing_embedding_count=missing_emb_count,
                failed_embedding_count=failed_emb_count,
                stale_embedding_count=stale_emb_count,
                stale_checksum_count=len(fresh_res.stale_checksum_image_ids),
                missing_derivative_count=len(fresh_res.missing_derivative_image_ids),
                invalid_vector_count=len(fresh_res.invalid_vector_image_ids),
                excluded_during_revalidation_count=0,
                tfidf_zero_signal=False,
                degraded_lexical_only=False,
                exact_copy_match_count=0,
                active_signals=(),
                unavailable_signals=(SIGNAL_CLIP_IMAGE_IMAGE,),
                truncated_variants=(),
                query_image_format=query_meta.image_format if query_meta else None,
                query_original_dimensions=(query_meta.original_width, query_meta.original_height) if query_meta else None,
                query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height) if query_meta else None,
                query_had_exif_stripped=query_meta.had_exif_or_metadata if query_meta else None,
                query_had_alpha_flattened=query_meta.had_alpha if query_meta else None,
            ),
            timings=HybridTimings(
                candidate_filter_ms=candidate_filter_ms,
                input_validation_ms=input_validation_ms,
                keyword_fit_ms=keyword_fit_ms,
                keyword_score_ms=keyword_score_ms,
                text_encoding_ms=0.0,
                image_preprocessing_ms=0.0,
                image_encoding_ms=0.0,
                db_retrieval_ms=db_retrieval_ms,
                checksum_validation_ms=checksum_validation_ms,
                similarity_scoring_ms=0.0,
                fusion_ms=0.0,
                revalidation_ms=0.0,
                cleanup_ms=0.0,
                total_ms=total_ms,
                db_queries=max(0, _query_count_snapshot() - q_start),
            ),
            notices=tuple(notices_list),
        )

    # Step 7: Single-pass CLIP encoding & cosine matrices (with guaranteed temp-file & tensor cleanup).
    text_encoding_ms = 0.0
    image_preprocessing_ms = 0.0
    image_encoding_ms = 0.0
    similarity_scoring_ms = 0.0
    cleanup_ms = 0.0
    cleanup_errors: list[str] = []
    truncated_variants: tuple[bool, ...] = ()
    degraded_lexical_only = False
    unavailable_signals: list[str] = []

    gallery_mat = None
    encoded_text: EncodedTextEmbeddings | None = None
    encoded_image: EncodedImageEmbedding | None = None
    q_img_vec = None
    ti_pooled = None
    ti_var_idxs: tuple[int, ...] = ()
    ti_var_strs: tuple[str, ...] = ()
    ii_scores = None

    try:
        if not matched_embeddings:
            for sig in (SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE):
                if sig in expected_signals:
                    unavailable_signals.append(sig)
            notices_list.append(
                "No valid gallery image embeddings were available; scoring available lexical evidence only."
            )
        else:
            try:
                gallery_mat = vectors_as_float32(
                    matched_embeddings,
                    expected_model_version=model_version,
                    already_validated=True,
                )
                shared_encoder = None
                if (SIGNAL_CLIP_TEXT_IMAGE in expected_signals and text_encode_fn is None) or (
                    SIGNAL_CLIP_IMAGE_IMAGE in expected_signals and image_encode_fn is None
                ):
                    shared_encoder = get_shared_encoder(
                        recipe=active_recipe,
                        num_threads=min(DEFAULT_MAX_THREADS, max(1, int(num_threads))),
                    )

                if SIGNAL_CLIP_TEXT_IMAGE in expected_signals:
                    assert query_text is not None
                    t_te_start = time.perf_counter()
                    if text_encode_fn is not None:
                        encoded_text = text_encode_fn(query_text, use_alternatives)
                    else:
                        assert shared_encoder is not None
                        encoded_text = shared_encoder.encode_text(query_text, use_alternatives=use_alternatives)
                    if encoded_text.text_preprocessing_version != TEXT_PREPROCESSING_VERSION:
                        raise ModelRecipeError(
                            f"Text preprocessing version mismatch: {encoded_text.text_preprocessing_version!r} "
                            f"!= {TEXT_PREPROCESSING_VERSION!r}."
                        )
                    assert_recipes_compatible(
                        model_version,
                        RecipeIdentity(
                            code=encoded_text.recipe_code,
                            model_name=encoded_text.model_name,
                            model_revision=encoded_text.model_revision,
                            dimensions=int(encoded_text.variant_vectors.shape[1]),
                            numeric_dtype=model_version.numeric_dtype,
                            normalization=model_version.normalization,
                        ),
                    )
                    text_encoding_ms = (time.perf_counter() - t_te_start) * 1000.0
                    truncated_variants = tuple(bool(x) for x in getattr(encoded_text, "was_truncated", ()))
                    variant_labels = encoded_text.encoded_variants or variants[: encoded_text.variant_vectors.shape[0]]

                    t_sc_start = time.perf_counter()
                    sim_ti_mat = cosine_similarity_matrix(
                        encoded_text.variant_vectors,
                        gallery_mat,
                        expected_dimensions=model_version.dimensions,
                    )
                    ti_pooled, ti_var_idxs, ti_var_strs = pool_query_variant_scores(
                        sim_ti_mat,
                        variant_labels=variant_labels,
                    )
                    similarity_scoring_ms += (time.perf_counter() - t_sc_start) * 1000.0

                if SIGNAL_CLIP_IMAGE_IMAGE in expected_signals:
                    t_exit_start = None
                    try:
                        with ephemeral_query_image_file(
                            raw_bytes,
                            temp_root=temp_root,
                            cleanup_diagnostics=cleanup_errors,
                        ) as tmp_path:
                            raw_bytes = b""
                            if image_encode_fn is not None:
                                encoded_image = image_encode_fn(tmp_path)
                            else:
                                assert shared_encoder is not None
                                if query_clean_rgb is not None and query_meta is not None:
                                    t_img_prep = time.perf_counter()
                                    tensor = transform_rgb_to_clip_tensor(
                                        query_clean_rgb,
                                        target_size=active_recipe.image_resolution,
                                        mean=active_recipe.normalization_mean,
                                        std=active_recipe.normalization_std,
                                    )
                                    prep_elapsed = (time.perf_counter() - t_img_prep) * 1000.0
                                    encoded_image = shared_encoder.encode_image(
                                        PreprocessedImageResult(tensor=tensor, metadata=query_meta)
                                    )
                                    encoded_image = EncodedImageEmbedding(
                                        vector=encoded_image.vector,
                                        metadata=encoded_image.metadata,
                                        recipe_version=encoded_image.recipe_version,
                                        recipe_code=encoded_image.recipe_code,
                                        model_name=encoded_image.model_name,
                                        model_revision=encoded_image.model_revision,
                                        preprocessing_ms=prep_elapsed,
                                        encoding_ms=encoded_image.encoding_ms,
                                    )
                                else:
                                    encoded_image = shared_encoder.encode_image(tmp_path, allowed_root=tmp_path.parent)
                            t_exit_start = time.perf_counter()
                    except ImagePreprocessingError as exc:
                        raise InvalidQueryImageError(exc.failure_code, str(exc)) from exc
                    finally:
                        raw_bytes = b""
                        if t_exit_start is not None:
                            cleanup_ms = (time.perf_counter() - t_exit_start) * 1000.0

                    assert encoded_image is not None
                    image_preprocessing_ms = float(encoded_image.preprocessing_ms)
                    image_encoding_ms = float(encoded_image.encoding_ms)
                    if encoded_image.metadata.preprocessing_version != IMAGE_PREPROCESSING_VERSION:
                        raise ModelRecipeError(
                            f"Image preprocessing version mismatch: {encoded_image.metadata.preprocessing_version!r} "
                            f"!= {IMAGE_PREPROCESSING_VERSION!r}."
                        )
                    assert_recipes_compatible(
                        model_version,
                        RecipeIdentity(
                            code=encoded_image.recipe_code,
                            model_name=encoded_image.model_name,
                            model_revision=encoded_image.model_revision,
                            dimensions=int(len(encoded_image.vector)),
                            numeric_dtype=model_version.numeric_dtype,
                            normalization=model_version.normalization,
                        ),
                    )
                    q_img_vec = validate_unit_vector(
                        encoded_image.vector,
                        expected_dimensions=model_version.dimensions,
                        name="query_image_vector",
                    )
                    t_sc_start = time.perf_counter()
                    ii_scores = cosine_similarity_vector_vs_matrix(
                        q_img_vec,
                        gallery_mat,
                        expected_dimensions=model_version.dimensions,
                    )
                    similarity_scoring_ms += (time.perf_counter() - t_sc_start) * 1000.0

            except (
                MissingEncoderMLDependencyError,
                MissingNumPyError,
                ArtifactVerificationError,
                EncoderUnavailableError,
                RuntimeError,
            ) as exc:
                if (
                    cfg.encoder_failure_policy == "degrade_to_lexical"
                    and tfidf_available
                    and SIGNAL_TFIDF in expected_signals
                    and resolved_mode in ("text", "combined")
                ):
                    degraded_lexical_only = True
                    ti_pooled = None
                    ii_scores = None
                    for sig in (SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE):
                        if sig in expected_signals and sig not in unavailable_signals:
                            unavailable_signals.append(sig)
                    notices_list.append(
                        "CLIP visual-semantic encoder is unavailable; returning degraded lexical-only suggestions."
                    )
                else:
                    raise HybridEncoderError(
                        "encoder_unavailable",
                        "CLIP encoder inference failed or required ML dependencies are unavailable.",
                    ) from exc

        # Group per-photo CLIP scores by FoundItem public UUID.
        per_item_photos: dict[UUID, list[tuple[ItemEmbedding, UUID, float | None, float | None, int | None, str | None]]] = {}
        if ti_pooled is not None or ii_scores is not None:
            for idx, emb in enumerate(matched_embeddings):
                img_pub_id = img_id_to_pub[emb.image_id]
                snap_cand, _ = preview_meta_by_img_pub_id[img_pub_id]
                ti_s = float(ti_pooled[idx]) if ti_pooled is not None else None
                ii_s = float(ii_scores[idx]) if ii_scores is not None else None
                var_i = ti_var_idxs[idx] if ti_pooled is not None else None
                var_l = ti_var_strs[idx] if ti_pooled is not None else None
                per_item_photos.setdefault(snap_cand.item_public_id, []).append(
                    (emb, img_pub_id, ti_s, ii_s, var_i, var_l)
                )

        # Step 8: Final authorization, scope, revision, preview-token & live SHA-256 revalidation.
        t_reval_start = time.perf_counter()
        revalidated = revalidate_candidates(actor, snapshot)
        valid_reval_by_id = {c.item_public_id: c for c in revalidated.candidates}
        excluded_reval = len(snapshot.candidates) - len(valid_reval_by_id)

        active_signals = tuple(s for s in expected_signals if s not in unavailable_signals)
        if cfg.missing_signal_policy == "renormalize_available" and active_signals:
            sub_weights = {s: weights_used[s] for s in active_signals if s in weights_used}
            effective_weights = (
                validate_fusion_weights(sub_weights, require_signals=active_signals)
                if sub_weights
                else dict(weights_used)
            )
        else:
            # Preserve exact mode-denominator weights so query-level signal outages never inflate partial scores.
            effective_weights = (
                {s: weights_used[s] for s in active_signals if s in weights_used}
                if active_signals
                else dict(weights_used)
            )

        raw_scores_by_item: dict[UUID, dict[str, float | None]] = {}
        item_photo_meta: dict[UUID, dict[str, Any]] = {}
        exact_copy_match_count = 0

        for item_pub_id, rev_cand in valid_reval_by_id.items():
            sig_entry: dict[str, float | None] = {
                SIGNAL_TFIDF: tfidf_by_item.get(item_pub_id) if SIGNAL_TFIDF in active_signals else None,
                SIGNAL_CLIP_TEXT_IMAGE: None,
                SIGNAL_CLIP_IMAGE_IMAGE: None,
            }
            p_meta: dict[str, Any] = {
                "winning_image_public_id": None,
                "winning_preview_token": None,
                "winning_input_digest": None,
                "contributing_image_count": 0,
                "winning_variant_index": None,
                "winning_variant_label": None,
                "exact_copy_detected": False,
                "stale_reval_excluded": False,
            }

            photo_rows = per_item_photos.get(item_pub_id, [])
            if photo_rows and (SIGNAL_CLIP_TEXT_IMAGE in active_signals or SIGNAL_CLIP_IMAGE_IMAGE in active_signals):
                verified_rows = [row for row in photo_rows if verify_ready_embedding_source(row[0])[0]]
                if not verified_rows:
                    p_meta["stale_reval_excluded"] = True
                else:
                    p_meta["contributing_image_count"] = len(verified_rows)
                    if query_meta is not None and any(r[0].input_digest == query_meta.input_digest for r in verified_rows):
                        p_meta["exact_copy_detected"] = True
                        exact_copy_match_count += 1

                    # Choose representative winning photo deterministically: prefer CLIP image-image if present, else text-image.
                    if SIGNAL_CLIP_IMAGE_IMAGE in active_signals:
                        ii_sorted = sorted(verified_rows, key=lambda r: (-float(r[3]), str(r[1])))
                        sig_entry[SIGNAL_CLIP_IMAGE_IMAGE] = _aggregate_photo_scores(
                            [(r[1], float(r[3])) for r in ii_sorted],
                            mode=cfg.image_aggregation,
                        )
                        win_row = ii_sorted[0]
                    if SIGNAL_CLIP_TEXT_IMAGE in active_signals:
                        ti_sorted = sorted(verified_rows, key=lambda r: (-float(r[2]), str(r[1])))
                        sig_entry[SIGNAL_CLIP_TEXT_IMAGE] = _aggregate_photo_scores(
                            [(r[1], float(r[2])) for r in ti_sorted],
                            mode=cfg.image_aggregation,
                        )
                        if SIGNAL_CLIP_IMAGE_IMAGE not in active_signals:
                            win_row = ti_sorted[0]
                        p_meta["winning_variant_index"] = ti_sorted[0][4]
                        p_meta["winning_variant_label"] = ti_sorted[0][5]

                    p_meta["winning_image_public_id"] = win_row[1]
                    p_meta["winning_preview_token"] = win_row[0].preview_token
                    p_meta["winning_input_digest"] = win_row[0].input_digest

            # If item only has 0.0 TF-IDF and zero other signals, do not include as a bogus scored match.
            has_nonzero_or_dense = (
                sig_entry[SIGNAL_CLIP_TEXT_IMAGE] is not None
                or sig_entry[SIGNAL_CLIP_IMAGE_IMAGE] is not None
                or (sig_entry[SIGNAL_TFIDF] is not None and float(sig_entry[SIGNAL_TFIDF]) > 0.0)
            )
            if has_nonzero_or_dense:
                raw_scores_by_item[item_pub_id] = sig_entry
                item_photo_meta[item_pub_id] = p_meta
            elif p_meta["stale_reval_excluded"]:
                excluded_reval += 1

        revalidation_ms = (time.perf_counter() - t_reval_start) * 1000.0

        # Step 9: Score normalization & fusion (Weighted or RRF).
        t_fus_start = time.perf_counter()
        diag_list: list[HybridCandidateDiagnostic] = []
        blocked_by_require_all = (
            cfg.missing_signal_policy == "require_all_active" and len(active_signals) != len(expected_signals)
        )
        if active_signals and raw_scores_by_item and not blocked_by_require_all:
            if cfg.strategy == "weighted":
                fused = compute_weighted_fusion(
                    raw_scores_by_item,
                    active_signals=active_signals,
                    weights=effective_weights,
                    normalization=cfg.normalization,
                    missing_signal_policy=cfg.missing_signal_policy,
                    expected_mode_weights=(
                        None if cfg.missing_signal_policy == "renormalize_available" else weights_used
                    ),
                )
                for iid, (fscore, norm_map, coverage) in fused.items():
                    raw_map = raw_scores_by_item[iid]
                    avail = tuple(s for s in active_signals if raw_map.get(s) is not None)
                    miss = tuple(s for s in expected_signals if raw_map.get(s) is None)
                    pm = item_photo_meta[iid]
                    reasons = list(avail)
                    if miss:
                        reasons.append("partial_modality_evidence")
                    if pm["exact_copy_detected"]:
                        reasons.append("exact_copy_derivative_detected")
                    if degraded_lexical_only:
                        reasons.append("degraded_lexical_fallback")
                    diag_list.append(
                        HybridCandidateDiagnostic(
                            item_public_id=iid,
                            rank=0,
                            final_score=fscore,
                            fusion_strategy="weighted",
                            matching_mode=resolved_mode,
                            publication_revision=valid_reval_by_id[iid].publication_revision,
                            available_signals=avail,
                            missing_signals=miss,
                            raw_scores=raw_map,
                            normalized_scores=norm_map,
                            signal_ranks={s: None for s in SUPPORTED_SIGNALS},
                            evidence_coverage=coverage,
                            winning_image_public_id=pm["winning_image_public_id"],
                            winning_preview_token=pm["winning_preview_token"],
                            winning_input_digest=pm["winning_input_digest"],
                            contributing_image_count=pm["contributing_image_count"],
                            winning_variant_index=pm["winning_variant_index"],
                            winning_variant_label=pm["winning_variant_label"],
                            exact_copy_detected=pm["exact_copy_detected"],
                            reason_codes=tuple(reasons),
                        )
                    )
            else:
                fused_rrf = compute_rrf_fusion(
                    raw_scores_by_item,
                    active_signals=active_signals,
                    normalization=cfg.normalization,
                    rrf_k=cfg.rrf_k,
                    rrf_weights=cfg.rrf_weights,
                    rrf_top_n=cfg.rrf_top_n,
                    missing_signal_policy=cfg.missing_signal_policy,
                )
                for iid, (fscore, norm_map, rank_map, coverage) in fused_rrf.items():
                    raw_map = raw_scores_by_item[iid]
                    avail = tuple(s for s in active_signals if raw_map.get(s) is not None)
                    miss = tuple(s for s in expected_signals if raw_map.get(s) is None)
                    pm = item_photo_meta[iid]
                    reasons = list(avail) + ["rrf_rank_fusion"]
                    if miss:
                        reasons.append("partial_modality_evidence")
                    if pm["exact_copy_detected"]:
                        reasons.append("exact_copy_derivative_detected")
                    if degraded_lexical_only:
                        reasons.append("degraded_lexical_fallback")
                    diag_list.append(
                        HybridCandidateDiagnostic(
                            item_public_id=iid,
                            rank=0,
                            final_score=fscore,
                            fusion_strategy="rrf",
                            matching_mode=resolved_mode,
                            publication_revision=valid_reval_by_id[iid].publication_revision,
                            available_signals=avail,
                            missing_signals=miss,
                            raw_scores=raw_map,
                            normalized_scores=norm_map,
                            signal_ranks=rank_map,
                            evidence_coverage=coverage,
                            winning_image_public_id=pm["winning_image_public_id"],
                            winning_preview_token=pm["winning_preview_token"],
                            winning_input_digest=pm["winning_input_digest"],
                            contributing_image_count=pm["contributing_image_count"],
                            winning_variant_index=pm["winning_variant_index"],
                            winning_variant_label=pm["winning_variant_label"],
                            exact_copy_detected=pm["exact_copy_detected"],
                            reason_codes=tuple(reasons),
                        )
                    )

        diag_list.sort(
            key=lambda r: (
                -r.final_score,
                str(r.item_public_id),
                str(r.winning_image_public_id or ""),
            )
        )
        if top_k is not None:
            diag_list = diag_list[:top_k]

        final_ranked: list[HybridCandidateDiagnostic] = []
        suggestions_list: list[HybridPublicSuggestion] = []
        for idx_rank, entry in enumerate(diag_list, start=1):
            updated = HybridCandidateDiagnostic(
                item_public_id=entry.item_public_id,
                rank=idx_rank,
                final_score=entry.final_score,
                fusion_strategy=entry.fusion_strategy,
                matching_mode=entry.matching_mode,
                publication_revision=entry.publication_revision,
                available_signals=entry.available_signals,
                missing_signals=entry.missing_signals,
                raw_scores=entry.raw_scores,
                normalized_scores=entry.normalized_scores,
                signal_ranks=entry.signal_ranks,
                evidence_coverage=entry.evidence_coverage,
                winning_image_public_id=entry.winning_image_public_id,
                winning_preview_token=entry.winning_preview_token,
                winning_input_digest=entry.winning_input_digest,
                contributing_image_count=entry.contributing_image_count,
                winning_variant_index=entry.winning_variant_index,
                winning_variant_label=entry.winning_variant_label,
                exact_copy_detected=entry.exact_copy_detected,
                reason_codes=entry.reason_codes,
            )
            final_ranked.append(updated)
            if suggestion_limit is None or len(suggestions_list) < suggestion_limit:
                c = valid_reval_by_id[entry.item_public_id]
                suggestions_list.append(
                    HybridPublicSuggestion(
                        rank=idx_rank,
                        item_public_id=c.item_public_id,
                        publication_revision=c.publication_revision,
                        category_public_id=c.category_public_id,
                        category_code=c.category_code,
                        category_name_en=c.category_name_en,
                        category_name_ml=c.category_name_ml,
                        location_label=c.location_label,
                        found_on=c.found_on,
                        has_photo_exception=c.has_photo_exception,
                        winning_image_public_id=entry.winning_image_public_id,
                        winning_preview_token=entry.winning_preview_token,
                        requires_staff_verification=True,
                        threshold_calibrated=False,
                    )
                )
        fusion_ms = (time.perf_counter() - t_fus_start) * 1000.0
    finally:
        # Release ephemeral arrays/buffers unconditionally.
        gallery_mat = None
        encoded_text = None
        encoded_image = None
        q_img_vec = None
        ti_pooled = None
        ii_scores = None
        raw_bytes = b""

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    if degraded_lexical_only and final_ranked:
        final_status = "degraded_lexical_only"
    elif final_ranked:
        final_status = "ok"
    elif resolved_mode == "image":
        final_status = "no_image_signals"
    else:
        final_status = "no_matching_signals"

    # Merge any revalidation notices without duplicates.
    for note in revalidated.notices:
        if note not in notices_list:
            notices_list.append(note)

    return HybridSearchResult(
        status=final_status,
        hybrid_version=HYBRID_VERSION,
        matching_mode=resolved_mode,
        fusion_strategy=cfg.strategy,
        normalization_method=cfg.normalization.method,
        normalization_version=cfg.normalization.version,
        missing_signal_policy=cfg.missing_signal_policy,
        weights_used=effective_weights,
        rrf_k=cfg.rrf_k if cfg.strategy == "rrf" else None,
        image_aggregation=cfg.image_aggregation,
        threshold_status="uncalibrated_ranked_suggestions",
        requires_staff_verification=True,
        recipe_code=model_version.code,
        model_name=model_version.model_name,
        model_revision=model_version.model_revision,
        artifact_digest=model_version.artifact_digest,
        preprocessing_version=model_version.preprocessing_version,
        text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
        image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
        effective_filters=revalidated.effective_filters,
        suggestions=tuple(suggestions_list),
        ranked=tuple(final_ranked),
        candidate_count=len(snapshot.candidates),
        scored_item_count=len(final_ranked),
        diagnostics=HybridDiagnostics(
            candidate_count=len(snapshot.candidates),
            scored_item_count=len(final_ranked),
            suggestion_count=len(suggestions_list),
            candidates_with_ready_embeddings=len(per_item_photos),
            candidates_without_preview_count=no_preview_count,
            photo_exception_candidate_count=photo_exception_count,
            ready_embedding_count=len(matched_embeddings),
            missing_embedding_count=missing_emb_count,
            failed_embedding_count=failed_emb_count,
            stale_embedding_count=stale_emb_count,
            stale_checksum_count=len(fresh_res.stale_checksum_image_ids),
            missing_derivative_count=len(fresh_res.missing_derivative_image_ids),
            invalid_vector_count=len(fresh_res.invalid_vector_image_ids),
            excluded_during_revalidation_count=excluded_reval,
            tfidf_zero_signal=tfidf_zero_signal,
            degraded_lexical_only=degraded_lexical_only,
            exact_copy_match_count=exact_copy_match_count,
            active_signals=active_signals,
            unavailable_signals=tuple(dict.fromkeys(unavailable_signals)),
            truncated_variants=truncated_variants,
            query_image_format=query_meta.image_format if query_meta else None,
            query_original_dimensions=(query_meta.original_width, query_meta.original_height) if query_meta else None,
            query_oriented_dimensions=(query_meta.oriented_width, query_meta.oriented_height) if query_meta else None,
            query_had_exif_stripped=query_meta.had_exif_or_metadata if query_meta else None,
            query_had_alpha_flattened=query_meta.had_alpha if query_meta else None,
            cleanup_error_codes=tuple(dict.fromkeys(cleanup_errors)),
            temp_cleanup_verified=not bool(cleanup_errors),
        ),
        timings=HybridTimings(
            candidate_filter_ms=candidate_filter_ms,
            input_validation_ms=input_validation_ms,
            keyword_fit_ms=keyword_fit_ms,
            keyword_score_ms=keyword_score_ms,
            text_encoding_ms=text_encoding_ms,
            image_preprocessing_ms=image_preprocessing_ms,
            image_encoding_ms=image_encoding_ms,
            db_retrieval_ms=db_retrieval_ms,
            checksum_validation_ms=checksum_validation_ms,
            similarity_scoring_ms=similarity_scoring_ms,
            fusion_ms=fusion_ms,
            revalidation_ms=revalidation_ms,
            cleanup_ms=cleanup_ms,
            total_ms=total_ms,
            db_queries=max(0, _query_count_snapshot() - q_start),
        ),
        notices=tuple(notices_list),
    )
