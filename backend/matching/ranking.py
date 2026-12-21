"""Versioned candidate ranking, relevance gating, and rejection service (Phase 4.14).

Reuses `hybrid.search_hybrid()` and enforces:
  1. Validated, version-checked threshold policy loaded from `thresholds_v4_14.json`
     (never silently substituting arbitrary thresholds on corrupted config).
  2. Per-mode acceptance thresholds applied uniformly to EVERY candidate (not only rank #1).
  3. Independent underlying-evidence gating when Reciprocal Rank Fusion (RRF) is configured,
     preventing pure rank consensus on weak/absent queries from passing.
  4. Strict cap of at most 3 distinct public suggestions (`No close match.` when empty).
  5. Explicit separation of user-facing `HybridPublicSuggestion` objects (no raw similarity
     scores or fake probability percentages) from internal ranking diagnostics.
  6. Safe Mode D handling: `degraded_lexical_only` acceptance disabled unless explicitly
     calibrated/permitted; operational errors always surface cleanly.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Callable, Mapping
from uuid import UUID

from matching.candidates import CandidateFilter, EffectiveFilters
from matching.encoders import DEFAULT_MAX_THREADS, EncodedImageEmbedding, EncodedTextEmbeddings, ModelRecipe
from matching.hybrid import (
    DEFAULT_RRF_K,
    DEFAULT_TOP_K,
    HYBRID_VERSION,
    NORMALIZATION_VERSION,
    SIGNAL_CLIP_IMAGE_IMAGE,
    SIGNAL_CLIP_TEXT_IMAGE,
    SIGNAL_TFIDF,
    SUPPORTED_FUSION_STRATEGIES,
    SUPPORTED_MISSING_SIGNAL_POLICIES,
    SUPPORTED_MODES,
    SUPPORTED_SIGNALS,
    FusionConfig,
    HybridCandidateDiagnostic,
    HybridDiagnostics,
    HybridPublicSuggestion,
    HybridSearchResult,
    HybridTimings,
    NormalizationConfig,
    compute_weighted_fusion,
    resolve_query_mode,
    search_hybrid,
    validate_fusion_weights,
)
from matching.image_preprocessing import IMAGE_PREPROCESSING_VERSION
from matching.keywords import KEYWORDS_VERSION, KeywordIndex
from matching.text_image import DEFAULT_RECIPE_CODE, SUPPORTED_IMAGE_AGGREGATIONS
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION

RANKING_VERSION = "4.14.0"
THRESHOLD_SCHEMA_VERSION = "4.14.0"
SUPPORTED_THRESHOLD_SCHEMA_VERSIONS = frozenset({"4.14.0", "4.16.0"})
NO_CLOSE_MATCH_MESSAGE = "No close match."
DEFAULT_THRESHOLD_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "thresholds_v4_14.json"
MAX_POLICY_CACHE = 8

_POLICY_CACHE_LOCK = threading.RLock()
_POLICY_CACHE: OrderedDict[tuple[str, str, bool], "ThresholdPolicy"] = OrderedDict()


def clear_threshold_policy_cache() -> None:
    """Clear the bounded validated ThresholdPolicy cache."""
    with _POLICY_CACHE_LOCK:
        _POLICY_CACHE.clear()


class InvalidThresholdConfigError(ValueError):
    """Raised when ranking/threshold configuration fails schema, bound, or version validation."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code


@dataclass(frozen=True)
class RelevanceGatePolicy:
    """Absolute underlying similarity floor enforced on top of ranking (critical for RRF)."""

    min_underlying_weighted_score: float
    weights: dict[str, float]
    min_raw_scores: dict[str, float]
    require_any_nonzero_evidence: bool = True


@dataclass(frozen=True)
class ModeThresholdPolicy:
    """Validated per-mode ranking and rejection contract."""

    mode: str
    fusion_strategy: str
    weights: dict[str, float]
    acceptance_threshold: float
    relevance_gate: RelevanceGatePolicy
    calibration_status: str
    calibration_method: str


@dataclass(frozen=True)
class ThresholdPolicy:
    """Immutable validated versioned threshold policy artifact."""

    schema_version: str
    ranking_policy_version: str
    calibration_readiness_status: str
    is_provisional: bool
    no_match_message: str
    max_results: int
    threshold_comparison: str
    normalization: NormalizationConfig
    image_aggregation: str
    missing_signal_policy: str
    rrf_k: int
    allow_degraded_acceptance: bool
    degraded_lexical_min_score: float
    model_code: str
    model_name: str
    model_revision: str
    text_preprocessing_version: str
    image_preprocessing_version: str
    keywords_version: str
    hybrid_version: str
    normalization_version: str
    dataset_version: str
    split_seed: int
    split_sha256: str
    modes: dict[str, ModeThresholdPolicy]


@dataclass(frozen=True)
class CandidateDecisionDiagnostic:
    """Internal per-candidate acceptance/rejection record."""

    item_public_id: UUID
    pre_threshold_rank: int
    post_threshold_rank: int | None
    accepted: bool
    fused_score: float
    underlying_weighted_score: float
    raw_scores: dict[str, float | None]
    normalized_scores: dict[str, float | None]
    available_signals: tuple[str, ...]
    missing_signals: tuple[str, ...]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class RankedSearchResult:
    """Result envelope separating safe public suggestions (`<= 3` or `No close match.`) from diagnostics."""

    status: str  # matched | no_match
    message: str | None  # "No close match." when status == "no_match", else None
    ranking_policy_version: str
    calibration_readiness_status: str
    is_provisional_policy: bool
    matching_mode: str
    fusion_strategy: str
    acceptance_threshold: float
    relevance_gate_min_score: float
    threshold_comparison: str
    max_results: int
    requires_staff_verification: bool
    threshold_calibrated: bool
    effective_filters: EffectiveFilters
    suggestions: tuple[HybridPublicSuggestion, ...]
    accepted_count: int
    pre_threshold_count: int
    decision_diagnostics: tuple[CandidateDecisionDiagnostic, ...]
    hybrid_diagnostics: HybridDiagnostics
    timings: HybridTimings
    notices: tuple[str, ...] = ()


def _require_finite_float(val: Any, *, name: str, lo: float, hi: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise InvalidThresholdConfigError("invalid_threshold_type", f"{name} must be a real number.")
    fval = float(val)
    if not math.isfinite(fval) or fval < lo or fval > hi:
        raise InvalidThresholdConfigError(
            "invalid_threshold_range",
            f"{name}={fval!r} is non-finite or outside valid range [{lo}, {hi}].",
        )
    return fval


def load_threshold_policy(
    config_path: Path | str | None = None,
    *,
    require_final_frozen: bool = False,
) -> ThresholdPolicy:
    """Load and strictly validate a versioned ranking/threshold JSON artifact."""
    target = Path(config_path) if config_path is not None else DEFAULT_THRESHOLD_CONFIG_PATH
    try:
        resolved = str(target.resolve())
        raw_bytes = target.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
    except OSError as exc:
        raise InvalidThresholdConfigError(
            "corrupt_or_missing_config",
            f"Unable to load valid threshold configuration artifact: {exc}",
        ) from exc

    cache_key = (resolved, digest, bool(require_final_frozen))
    with _POLICY_CACHE_LOCK:
        cached = _POLICY_CACHE.get(cache_key)
        if cached is not None:
            _POLICY_CACHE.move_to_end(cache_key)
            return cached

    try:
        raw_text = raw_bytes.decode("utf-8")
        data = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidThresholdConfigError(
            "corrupt_or_missing_config",
            f"Unable to load valid threshold configuration artifact: {exc}",
        ) from exc

    if not isinstance(data, Mapping):
        raise InvalidThresholdConfigError("invalid_schema", "Threshold configuration root must be a JSON object.")

    schema_ver = str(data.get("schema_version", ""))
    if schema_ver not in SUPPORTED_THRESHOLD_SCHEMA_VERSIONS:
        raise InvalidThresholdConfigError(
            "unknown_schema_version",
            f"Unsupported threshold schema_version {schema_ver!r}; expected one of {sorted(SUPPORTED_THRESHOLD_SCHEMA_VERSIONS)}.",
        )

    policy_ver = str(data.get("ranking_policy_version", ""))
    readiness = str(data.get("calibration_readiness_status", ""))
    is_prov = data.get("is_provisional")
    if not policy_ver or not readiness or type(is_prov) is not bool:
        raise InvalidThresholdConfigError("missing_policy_metadata", "Missing ranking policy metadata fields.")
    if require_final_frozen and (is_prov or readiness != "final_frozen"):
        raise InvalidThresholdConfigError(
            "provisional_config_not_final",
            "Provisional calibration artifact cannot be promoted when final frozen config is required.",
        )

    versions = data.get("versions")
    if not isinstance(versions, Mapping):
        raise InvalidThresholdConfigError("missing_versions", "Missing 'versions' compatibility block.")
    expected_versions = {
        "text_preprocessing_version": TEXT_PREPROCESSING_VERSION,
        "image_preprocessing_version": IMAGE_PREPROCESSING_VERSION,
        "keywords_version": KEYWORDS_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "hybrid_version": HYBRID_VERSION,
    }
    for k, exp_v in expected_versions.items():
        actual_v = str(versions.get(k, ""))
        if actual_v != exp_v:
            raise InvalidThresholdConfigError(
                "incompatible_component_version",
                f"Config version mismatch for {k}: {actual_v!r} != {exp_v!r}.",
            )

    model_code = str(versions.get("model_code", "")).strip()
    model_name = str(versions.get("model_name", "")).strip()
    model_revision = str(versions.get("model_revision", "")).strip()
    if not (model_code and model_name and model_revision):
        raise InvalidThresholdConfigError("missing_model_version", "Config is missing pinned model identity fields.")

    rules = data.get("global_rules")
    if not isinstance(rules, Mapping):
        raise InvalidThresholdConfigError("missing_global_rules", "Missing 'global_rules' configuration block.")
    no_match_msg = str(rules.get("no_match_message", ""))
    if no_match_msg != NO_CLOSE_MATCH_MESSAGE:
        raise InvalidThresholdConfigError("invalid_no_match_message", "no_match_message must match canonical copy.")
    max_results = rules.get("max_results")
    if isinstance(max_results, bool) or not isinstance(max_results, int) or max_results < 1 or max_results > 3:
        raise InvalidThresholdConfigError("invalid_max_results", "max_results must be an integer in [1, 3].")
    cmp_rule = str(rules.get("threshold_comparison", ""))
    if cmp_rule not in {"gte", "gt"}:
        raise InvalidThresholdConfigError("invalid_threshold_comparison", f"Unsupported threshold_comparison {cmp_rule!r}.")

    norm_method = str(rules.get("normalization_method", ""))
    bounds = rules.get("normalization_bounds")
    if not isinstance(bounds, Mapping):
        raise InvalidThresholdConfigError("missing_normalization_bounds", "Missing normalization_bounds.")
    try:
        norm_cfg = NormalizationConfig(
            method=norm_method,
            version=str(versions["normalization_version"]),
            tfidf_bounds=(float(bounds["tfidf"][0]), float(bounds["tfidf"][1])),
            clip_text_image_bounds=(float(bounds["clip_text_image"][0]), float(bounds["clip_text_image"][1])),
            clip_image_image_bounds=(float(bounds["clip_image_image"][0]), float(bounds["clip_image_image"][1])),
        )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise InvalidThresholdConfigError("invalid_normalization_config", f"Invalid normalization bounds: {exc}") from exc

    img_agg = str(rules.get("image_aggregation", ""))
    if img_agg not in SUPPORTED_IMAGE_AGGREGATIONS:
        raise InvalidThresholdConfigError("invalid_image_aggregation", f"Unsupported image_aggregation {img_agg!r}.")
    miss_pol = str(rules.get("missing_signal_policy", ""))
    if miss_pol not in SUPPORTED_MISSING_SIGNAL_POLICIES:
        raise InvalidThresholdConfigError("invalid_missing_signal_policy", f"Unsupported missing_signal_policy {miss_pol!r}.")
    rrf_k = rules.get("rrf_k", DEFAULT_RRF_K)
    if isinstance(rrf_k, bool) or not isinstance(rrf_k, int) or rrf_k < 1:
        raise InvalidThresholdConfigError("invalid_rrf_k", "rrf_k must be a positive integer >= 1.")
    allow_deg = rules.get("allow_degraded_acceptance")
    if type(allow_deg) is not bool:
        raise InvalidThresholdConfigError("invalid_degraded_flag", "allow_degraded_acceptance must be a boolean.")
    deg_min = _require_finite_float(rules.get("degraded_lexical_min_score", 0.30), name="degraded_lexical_min_score", lo=0.0, hi=1.0)

    cal_ds = data.get("calibration_dataset")
    if not isinstance(cal_ds, Mapping) or not cal_ds.get("dataset_version") or not cal_ds.get("split_sha256"):
        raise InvalidThresholdConfigError("missing_calibration_dataset", "Missing calibration dataset provenance metadata.")

    raw_modes = data.get("modes")
    if not isinstance(raw_modes, Mapping) or set(raw_modes.keys()) != set(SUPPORTED_MODES):
        raise InvalidThresholdConfigError(
            "invalid_modes",
            f"Config must define exact supported modes {SUPPORTED_MODES}, got {list(raw_modes) if isinstance(raw_modes, Mapping) else None}.",
        )

    parsed_modes: dict[str, ModeThresholdPolicy] = {}
    for mode_name in SUPPORTED_MODES:
        mdata = raw_modes[mode_name]
        if not isinstance(mdata, Mapping):
            raise InvalidThresholdConfigError("invalid_mode_entry", f"Mode {mode_name!r} entry must be an object.")
        fstrat = str(mdata.get("fusion_strategy", ""))
        if fstrat not in SUPPORTED_FUSION_STRATEGIES:
            raise InvalidThresholdConfigError("invalid_fusion_strategy", f"Unsupported strategy {fstrat!r} for mode {mode_name!r}.")
        try:
            weights = validate_fusion_weights(mdata.get("weights", {}))
        except ValueError as exc:
            raise InvalidThresholdConfigError("invalid_weights", f"Invalid weights for mode {mode_name!r}: {exc}") from exc

        if fstrat == "weighted":
            # Weighted thresholds live in [0, 1] for calibrated_piecewise/affine_cosine, [-1, 1] for identity
            lo_bound = -1.0 if norm_cfg.method == "identity" else 0.0
            acc_thr = _require_finite_float(
                mdata.get("acceptance_threshold"), name=f"{mode_name}.acceptance_threshold", lo=lo_bound, hi=1.0
            )
        else:
            acc_thr = _require_finite_float(
                mdata.get("acceptance_threshold"), name=f"{mode_name}.acceptance_threshold", lo=0.0, hi=float(len(SUPPORTED_SIGNALS))
            )

        rg = mdata.get("relevance_gate")
        if not isinstance(rg, Mapping):
            raise InvalidThresholdConfigError("missing_relevance_gate", f"Missing relevance_gate for mode {mode_name!r}.")
        min_under = _require_finite_float(
            rg.get("min_underlying_weighted_score"),
            name=f"{mode_name}.relevance_gate.min_underlying_weighted_score",
            lo=0.0,
            hi=1.0,
        )
        try:
            rg_weights = validate_fusion_weights(rg.get("weights", weights))
        except ValueError as exc:
            raise InvalidThresholdConfigError("invalid_gate_weights", f"Invalid relevance gate weights for {mode_name!r}: {exc}") from exc
        raw_floors = rg.get("min_raw_scores", {})
        if not isinstance(raw_floors, Mapping):
            raise InvalidThresholdConfigError("invalid_raw_floors", f"min_raw_scores must be a mapping in {mode_name!r}.")
        parsed_floors: dict[str, float] = {}
        for sk, sv in raw_floors.items():
            if sk not in SUPPORTED_SIGNALS:
                raise InvalidThresholdConfigError("invalid_floor_signal", f"Unknown signal {sk!r} in min_raw_scores.")
            parsed_floors[sk] = _require_finite_float(sv, name=f"{mode_name}.min_raw_scores.{sk}", lo=-1.0, hi=1.0)

        cal_status = str(mdata.get("calibration_status", "")).strip()
        cal_method = str(mdata.get("calibration_method", "")).strip()
        if not cal_status or not cal_method:
            raise InvalidThresholdConfigError("missing_mode_calibration_meta", f"Missing calibration metadata for {mode_name!r}.")

        parsed_modes[mode_name] = ModeThresholdPolicy(
            mode=mode_name,
            fusion_strategy=fstrat,
            weights=weights,
            acceptance_threshold=acc_thr,
            relevance_gate=RelevanceGatePolicy(
                min_underlying_weighted_score=min_under,
                weights=rg_weights,
                min_raw_scores=parsed_floors,
                require_any_nonzero_evidence=bool(rg.get("require_any_nonzero_evidence", True)),
            ),
            calibration_status=cal_status,
            calibration_method=cal_method,
        )

    policy = ThresholdPolicy(
        schema_version=schema_ver,
        ranking_policy_version=policy_ver,
        calibration_readiness_status=readiness,
        is_provisional=is_prov,
        no_match_message=no_match_msg,
        max_results=max_results,
        threshold_comparison=cmp_rule,
        normalization=norm_cfg,
        image_aggregation=img_agg,
        missing_signal_policy=miss_pol,
        rrf_k=rrf_k,
        allow_degraded_acceptance=allow_deg,
        degraded_lexical_min_score=deg_min,
        model_code=model_code,
        model_name=model_name,
        model_revision=model_revision,
        text_preprocessing_version=str(versions["text_preprocessing_version"]),
        image_preprocessing_version=str(versions["image_preprocessing_version"]),
        keywords_version=str(versions["keywords_version"]),
        hybrid_version=str(versions["hybrid_version"]),
        normalization_version=str(versions["normalization_version"]),
        dataset_version=str(cal_ds["dataset_version"]),
        split_seed=int(cal_ds.get("split_seed", 0)),
        split_sha256=str(cal_ds["split_sha256"]),
        modes=parsed_modes,
    )
    with _POLICY_CACHE_LOCK:
        _POLICY_CACHE[cache_key] = policy
        _POLICY_CACHE.move_to_end(cache_key)
        while len(_POLICY_CACHE) > MAX_POLICY_CACHE:
            _POLICY_CACHE.popitem(last=False)
    return policy


def _passes_threshold(score: float, threshold: float, comparison: str) -> bool:
    if not math.isfinite(score) or not math.isfinite(threshold):
        return False
    return (score >= threshold) if comparison == "gte" else (score > threshold)


def _has_nonzero_evidence(raw_scores: Mapping[str, float | None], available_signals: tuple[str, ...]) -> bool:
    has_dense = any(
        sig in available_signals and raw_scores.get(sig) is not None and math.isfinite(float(raw_scores[sig]))
        for sig in (SIGNAL_CLIP_TEXT_IMAGE, SIGNAL_CLIP_IMAGE_IMAGE)
    )
    has_lex = (
        SIGNAL_TFIDF in available_signals
        and raw_scores.get(SIGNAL_TFIDF) is not None
        and math.isfinite(float(raw_scores[SIGNAL_TFIDF]))
        and float(raw_scores[SIGNAL_TFIDF]) > 0.0
    )
    return has_dense or has_lex


def evaluate_candidate_acceptance(
    candidate: HybridCandidateDiagnostic,
    *,
    mode_policy: ModeThresholdPolicy,
    policy: ThresholdPolicy,
    is_degraded_lexical: bool = False,
) -> tuple[bool, float, tuple[str, ...]]:
    """Apply threshold, relevance gate, missing-signal, and finiteness rules to one candidate."""
    reasons: list[str] = []

    if is_degraded_lexical:
        if not policy.allow_degraded_acceptance:
            return False, 0.0, ("degraded_mode_acceptance_disabled",)
        tf_raw = candidate.raw_scores.get(SIGNAL_TFIDF)
        if tf_raw is None or not math.isfinite(float(tf_raw)):
            return False, 0.0, ("missing_degraded_lexical_score",)
        passed_deg = _passes_threshold(float(tf_raw), policy.degraded_lexical_min_score, policy.threshold_comparison)
        if passed_deg:
            return True, float(tf_raw), ("degraded_lexical_accepted",)
        return False, float(tf_raw), ("below_degraded_lexical_threshold",)

    if not math.isfinite(candidate.final_score):
        return False, 0.0, ("nonfinite_final_score",)

    if not candidate.available_signals:
        return False, 0.0, ("no_available_signals",)

    if mode_policy.relevance_gate.require_any_nonzero_evidence and not _has_nonzero_evidence(
        candidate.raw_scores, candidate.available_signals
    ):
        return False, 0.0, ("zero_underlying_evidence",)

    # Always compute underlying calibrated weighted score using the relevance gate's fixed weights/bounds.
    # For RRF, this ensures high rank alone NEVER bypasses insufficient absolute similarity.
    expected_w = validate_fusion_weights(mode_policy.relevance_gate.weights)
    active_for_gate = tuple(s for s in expected_w if candidate.raw_scores.get(s) is not None)
    if not active_for_gate:
        return False, 0.0, ("missing_gate_signals",)

    try:
        underlying_map = compute_weighted_fusion(
            {candidate.item_public_id: candidate.raw_scores},
            active_signals=active_for_gate,
            weights={s: expected_w[s] for s in active_for_gate},
            normalization=policy.normalization,
            missing_signal_policy=policy.missing_signal_policy,
            expected_mode_weights=(None if policy.missing_signal_policy == "renormalize_available" else expected_w),
        )
    except ValueError:
        return False, 0.0, ("invalid_signal_score",)

    if candidate.item_public_id not in underlying_map:
        return False, 0.0, ("excluded_by_missing_signal_policy",)
    underlying_score = float(underlying_map[candidate.item_public_id][0])

    for sig, floor_val in mode_policy.relevance_gate.min_raw_scores.items():
        if sig in candidate.available_signals:
            raw_v = candidate.raw_scores.get(sig)
            if raw_v is None or not _passes_threshold(float(raw_v), floor_val, policy.threshold_comparison):
                reasons.append(f"below_raw_floor:{sig}")

    if not _passes_threshold(candidate.final_score, mode_policy.acceptance_threshold, policy.threshold_comparison):
        reasons.append("below_acceptance_threshold")

    if not _passes_threshold(
        underlying_score, mode_policy.relevance_gate.min_underlying_weighted_score, policy.threshold_comparison
    ):
        reasons.append("below_relevance_gate")

    if reasons:
        return False, underlying_score, tuple(reasons)
    return True, underlying_score, ("accepted",)


def _verify_hybrid_matches_policy(hybrid_result: HybridSearchResult, policy: ThresholdPolicy) -> None:
    if hybrid_result.hybrid_version != policy.hybrid_version:
        raise InvalidThresholdConfigError(
            "hybrid_version_mismatch",
            f"Hybrid result version {hybrid_result.hybrid_version!r} != policy {policy.hybrid_version!r}.",
        )
    if hybrid_result.normalization_version != policy.normalization_version:
        raise InvalidThresholdConfigError(
            "normalization_version_mismatch",
            f"Normalization version {hybrid_result.normalization_version!r} != policy {policy.normalization_version!r}.",
        )
    if hybrid_result.recipe_code is not None and hybrid_result.recipe_code != policy.model_code:
        raise InvalidThresholdConfigError(
            "model_recipe_mismatch",
            f"Result recipe {hybrid_result.recipe_code!r} != policy model {policy.model_code!r}.",
        )
    if hybrid_result.model_revision is not None and hybrid_result.model_revision != policy.model_revision:
        raise InvalidThresholdConfigError(
            "model_revision_mismatch",
            f"Result model revision {hybrid_result.model_revision!r} != policy {policy.model_revision!r}.",
        )


def apply_ranking_policy(
    hybrid_result: HybridSearchResult,
    *,
    policy: ThresholdPolicy,
    public_candidates_by_id: Mapping[UUID, Any] | None = None,
    max_results: int | None = None,
) -> RankedSearchResult:
    """Apply threshold rejection, deduplication, `<= 3` cap, and safe response construction."""
    _verify_hybrid_matches_policy(hybrid_result, policy)
    if hybrid_result.matching_mode not in policy.modes:
        raise InvalidThresholdConfigError(
            "unsupported_mode",
            f"Mode {hybrid_result.matching_mode!r} is missing from threshold policy.",
        )

    mode_pol = policy.modes[hybrid_result.matching_mode]
    if max_results is not None:
        if isinstance(max_results, bool) or max_results < 1 or max_results > policy.max_results:
            raise ValueError(f"max_results must be between 1 and {policy.max_results}.")
        cap = max_results
    else:
        cap = policy.max_results

    notices = list(hybrid_result.notices)
    is_degraded = bool(hybrid_result.diagnostics.degraded_lexical_only or hybrid_result.status == "degraded_lexical_only")

    if hybrid_result.status in {"empty_candidates", "no_image_signals", "no_matching_signals"} or not hybrid_result.ranked:
        return RankedSearchResult(
            status="no_match",
            message=policy.no_match_message,
            ranking_policy_version=policy.ranking_policy_version,
            calibration_readiness_status=policy.calibration_readiness_status,
            is_provisional_policy=policy.is_provisional,
            matching_mode=hybrid_result.matching_mode,
            fusion_strategy=hybrid_result.fusion_strategy,
            acceptance_threshold=mode_pol.acceptance_threshold,
            relevance_gate_min_score=mode_pol.relevance_gate.min_underlying_weighted_score,
            threshold_comparison=policy.threshold_comparison,
            max_results=cap,
            requires_staff_verification=True,
            threshold_calibrated=not policy.is_provisional,
            effective_filters=hybrid_result.effective_filters,
            suggestions=(),
            accepted_count=0,
            pre_threshold_count=0,
            decision_diagnostics=(),
            hybrid_diagnostics=hybrid_result.diagnostics,
            timings=hybrid_result.timings,
            notices=tuple(notices),
        )

    # Sort deterministically by (-final_score, item_public_id, winning_image_public_id) & deduplicate distinct items.
    ordered = sorted(
        hybrid_result.ranked,
        key=lambda r: (
            -float(r.final_score) if math.isfinite(r.final_score) else float("inf"),
            str(r.item_public_id),
            str(r.winning_image_public_id or ""),
        ),
    )

    seen_items: set[UUID] = set()
    diag_rows: list[CandidateDecisionDiagnostic] = []
    accepted_suggestions: list[HybridPublicSuggestion] = []
    sugg_by_id = {s.item_public_id: s for s in hybrid_result.suggestions}

    for pre_rank, cand in enumerate(ordered, start=1):
        if cand.item_public_id in seen_items:
            continue
        seen_items.add(cand.item_public_id)

        ok, underlying_s, reason_codes = evaluate_candidate_acceptance(
            cand,
            mode_policy=mode_pol,
            policy=policy,
            is_degraded_lexical=is_degraded,
        )
        post_rank: int | None = None
        if ok and len(accepted_suggestions) < cap:
            post_rank = len(accepted_suggestions) + 1
            base_s = sugg_by_id.get(cand.item_public_id)
            if base_s is not None:
                accepted_suggestions.append(
                    HybridPublicSuggestion(
                        rank=post_rank,
                        item_public_id=base_s.item_public_id,
                        publication_revision=base_s.publication_revision,
                        category_public_id=base_s.category_public_id,
                        category_code=base_s.category_code,
                        category_name_en=base_s.category_name_en,
                        category_name_ml=base_s.category_name_ml,
                        location_label=base_s.location_label,
                        found_on=base_s.found_on,
                        has_photo_exception=base_s.has_photo_exception,
                        winning_image_public_id=cand.winning_image_public_id,
                        winning_preview_token=cand.winning_preview_token,
                        requires_staff_verification=True,
                        threshold_calibrated=not policy.is_provisional,
                    )
                )
            elif public_candidates_by_id is not None and cand.item_public_id in public_candidates_by_id:
                c_obj = public_candidates_by_id[cand.item_public_id]
                accepted_suggestions.append(
                    HybridPublicSuggestion(
                        rank=post_rank,
                        item_public_id=c_obj.item_public_id,
                        publication_revision=c_obj.publication_revision,
                        category_public_id=c_obj.category_public_id,
                        category_code=c_obj.category_code,
                        category_name_en=c_obj.category_name_en,
                        category_name_ml=c_obj.category_name_ml,
                        location_label=c_obj.location_label,
                        found_on=c_obj.found_on,
                        has_photo_exception=c_obj.has_photo_exception,
                        winning_image_public_id=cand.winning_image_public_id,
                        winning_preview_token=cand.winning_preview_token,
                        requires_staff_verification=True,
                        threshold_calibrated=not policy.is_provisional,
                    )
                )
            else:
                raise InvalidThresholdConfigError(
                    "missing_public_projection",
                    "Accepted candidate lacked an authorized public projection.",
                )
        elif ok:
            reason_codes = (*reason_codes, "truncated_by_top_k_cap")

        diag_rows.append(
            CandidateDecisionDiagnostic(
                item_public_id=cand.item_public_id,
                pre_threshold_rank=pre_rank,
                post_threshold_rank=post_rank,
                accepted=post_rank is not None,
                fused_score=float(cand.final_score) if math.isfinite(cand.final_score) else 0.0,
                underlying_weighted_score=underlying_s,
                raw_scores=dict(cand.raw_scores),
                normalized_scores=dict(cand.normalized_scores),
                available_signals=cand.available_signals,
                missing_signals=cand.missing_signals,
                reason_codes=reason_codes,
            )
        )

    if accepted_suggestions:
        return RankedSearchResult(
            status="matched",
            message=None,
            ranking_policy_version=policy.ranking_policy_version,
            calibration_readiness_status=policy.calibration_readiness_status,
            is_provisional_policy=policy.is_provisional,
            matching_mode=hybrid_result.matching_mode,
            fusion_strategy=hybrid_result.fusion_strategy,
            acceptance_threshold=mode_pol.acceptance_threshold,
            relevance_gate_min_score=mode_pol.relevance_gate.min_underlying_weighted_score,
            threshold_comparison=policy.threshold_comparison,
            max_results=cap,
            requires_staff_verification=True,
            threshold_calibrated=not policy.is_provisional,
            effective_filters=hybrid_result.effective_filters,
            suggestions=tuple(accepted_suggestions),
            accepted_count=len(accepted_suggestions),
            pre_threshold_count=len(diag_rows),
            decision_diagnostics=tuple(diag_rows),
            hybrid_diagnostics=hybrid_result.diagnostics,
            timings=hybrid_result.timings,
            notices=tuple(notices),
        )

    return RankedSearchResult(
        status="no_match",
        message=policy.no_match_message,
        ranking_policy_version=policy.ranking_policy_version,
        calibration_readiness_status=policy.calibration_readiness_status,
        is_provisional_policy=policy.is_provisional,
        matching_mode=hybrid_result.matching_mode,
        fusion_strategy=hybrid_result.fusion_strategy,
        acceptance_threshold=mode_pol.acceptance_threshold,
        relevance_gate_min_score=mode_pol.relevance_gate.min_underlying_weighted_score,
        threshold_comparison=policy.threshold_comparison,
        max_results=cap,
        requires_staff_verification=True,
        threshold_calibrated=False,
        effective_filters=hybrid_result.effective_filters,
        suggestions=(),
        accepted_count=0,
        pre_threshold_count=len(diag_rows),
        decision_diagnostics=tuple(diag_rows),
        hybrid_diagnostics=hybrid_result.diagnostics,
        timings=hybrid_result.timings,
        notices=tuple(notices),
    )


def search_ranked(
    actor,
    filters: CandidateFilter | EffectiveFilters,
    *,
    query_text: str | None = None,
    image_source: bytes | bytearray | BinaryIO | None = None,
    report_id: UUID | str | None = None,
    mode: str = "auto",
    policy: ThresholdPolicy | None = None,
    config_path: Path | str | None = None,
    require_final_frozen: bool = False,
    max_results: int | None = None,
    encoder_failure_policy: str = "error",
    keyword_index: KeywordIndex | None = None,
    use_alternatives: bool = True,
    recipe_code: str = DEFAULT_RECIPE_CODE,
    recipe: ModelRecipe | None = None,
    num_threads: int = DEFAULT_MAX_THREADS,
    temp_root: Path | str | None = None,
    text_encode_fn: Callable[[str, bool], EncodedTextEmbeddings] | None = None,
    image_encode_fn: Callable[[Path], EncodedImageEmbedding] | None = None,
    _prevalidated_image: tuple[bytes, Any, Any] | None = None,
) -> RankedSearchResult:
    """Execute end-to-end authorized hybrid retrieval followed by calibrated rejection & top-3 capping."""
    active_policy = policy or load_threshold_policy(config_path, require_final_frozen=require_final_frozen)
    resolved_mode = resolve_query_mode(mode, query_text=query_text, image_source=image_source)
    mode_pol = active_policy.modes[resolved_mode]

    fusion_cfg = FusionConfig(
        strategy=mode_pol.fusion_strategy,
        weights=mode_pol.weights,
        rrf_k=active_policy.rrf_k,
        missing_signal_policy=active_policy.missing_signal_policy,
        encoder_failure_policy=encoder_failure_policy,
        image_aggregation=active_policy.image_aggregation,
        normalization=active_policy.normalization,
    )

    cap = active_policy.max_results if max_results is None else max_results
    if isinstance(cap, bool) or cap < 1 or cap > active_policy.max_results:
        raise ValueError(f"max_results must be between 1 and {active_policy.max_results}.")

    # Request full authorized revalidated ranking (`top_k=None`) so post-threshold evaluation
    # has complete public projections and applies threshold rules uniformly across candidates.
    hybrid_res = search_hybrid(
        actor,
        filters,
        query_text=query_text,
        image_source=image_source,
        report_id=report_id,
        mode=resolved_mode,
        fusion_config=fusion_cfg,
        keyword_index=keyword_index,
        use_alternatives=use_alternatives,
        recipe_code=recipe_code,
        recipe=recipe,
        num_threads=num_threads,
        temp_root=temp_root,
        text_encode_fn=text_encode_fn,
        image_encode_fn=image_encode_fn,
        top_k=None,
        suggestion_limit=None,
        _prevalidated_image=_prevalidated_image,
    )
    return apply_ranking_policy(hybrid_res, policy=active_policy, max_results=cap)
