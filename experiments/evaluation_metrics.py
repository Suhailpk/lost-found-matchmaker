"""Phase 4.16 evaluation, metric, target-comparison, and parity utilities.

Reuses `experiments/threshold_metrics.py` (`CalibrationQueryObservation`,
`evaluate_operating_point`, `wilson_ci`, `safe_div`) while adding full Phase 4.16
retrieval/acceptance formulas (Recall@K, MAP@K, query/candidate coverage, confusion
matrices, stratified language/modality/cohort metrics, latency percentiles, and
target gap evaluation).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from experiments.threshold_metrics import (
    CalibrationQueryObservation,
    evaluate_operating_point,
    safe_div,
    wilson_ci,
)

PROJECT_TARGETS = {
    "top1_min": 0.70,
    "top3_min": 0.85,
    "no_match_fpr_max": 0.10,
    "warm_p95_ms_max": 3000.0,
    "unauthorized_exposure_exact": 0,
}


@dataclass(frozen=True)
class EvaluationRecord:
    """One query evaluation observation with optional modality, coverage, and API parity fields."""

    observation: CalibrationQueryObservation
    modality: str
    is_supported_by_method: bool = True
    scored_candidate_count: int = 0
    total_eligible_candidates: int = 0
    latency_ms: float | None = None
    db_queries: int | None = None


def compute_average_precision_at_k(
    returned_item_ids: Sequence[str],
    expected_item_id: str | None,
    *,
    k: int = 3,
) -> float:
    """Compute AP@K for single-target ground truth (1/rank if found within top K, else 0.0)."""
    if not expected_item_id:
        return 0.0
    top = list(returned_item_ids[:k])
    if expected_item_id not in top:
        return 0.0
    rank = top.index(expected_item_id) + 1
    return 1.0 / float(rank)


def summarize_latencies(values_ms: Sequence[float]) -> dict[str, Any]:
    """Compute exact sample latency distribution (median, mean, p95, max)."""
    vals = [float(v) for v in values_ms if v is not None]
    n = len(vals)
    if n == 0:
        return {"n": 0, "median_ms": None, "mean_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(vals)
    p95_idx = min(n - 1, int(0.95 * (n - 1)) if n > 1 else 0)
    if n >= 20:
        p95_val = statistics.quantiles(ordered, n=20)[18]
    else:
        p95_val = ordered[p95_idx]
    return {
        "n": n,
        "median_ms": round(statistics.median(ordered), 2),
        "mean_ms": round(statistics.mean(ordered), 2),
        "p95_ms": round(p95_val, 2),
        "max_ms": round(max(ordered), 2),
    }


def compute_comprehensive_metrics(
    records: Sequence[EvaluationRecord],
    *,
    accept_predicate: Callable[[float, dict[str, float | None]], bool],
    max_results: int = 3,
    bootstrap_iters: int = 500,
    bootstrap_seed: int = 20261220,
) -> dict[str, Any]:
    """Compute complete retrieval, acceptance, coverage, stratified, and latency metrics."""
    supported = [r for r in records if r.is_supported_by_method]
    unsupported_count = len(records) - len(supported)

    supported_obs = [r.observation for r in supported]
    base = evaluate_operating_point(
        supported_obs,
        accept_predicate=accept_predicate,
        max_results=max_results,
        bootstrap_iters=bootstrap_iters,
        bootstrap_seed=bootstrap_seed,
    )

    pos_records = [r for r in supported if r.observation.is_positive]
    neg_records = [r for r in supported if not r.observation.is_positive]
    n_pos = len(pos_records)

    map3_vals: list[float] = []
    pre_map3_vals: list[float] = []
    queries_returning_any = 0
    candidate_coverages: list[float] = []

    for r in pos_records:
        obs = r.observation
        pre_ids = [iid for iid, _, _ in obs.candidate_scores[:max_results]]
        pre_map3_vals.append(compute_average_precision_at_k(pre_ids, obs.expected_item_id, k=max_results))
        accepted_ids = [
            iid
            for iid, sc, raw in obs.candidate_scores
            if accept_predicate(sc, raw)
        ][:max_results]
        map3_vals.append(compute_average_precision_at_k(accepted_ids, obs.expected_item_id, k=max_results))

    for r in supported:
        obs = r.observation
        accepted_ids = [
            iid
            for iid, sc, raw in obs.candidate_scores
            if accept_predicate(sc, raw)
        ][:max_results]
        if accepted_ids:
            queries_returning_any += 1
        if r.total_eligible_candidates > 0:
            candidate_coverages.append(min(1.0, r.scored_candidate_count / r.total_eligible_candidates))

    query_cov = safe_div(len(supported), len(records))
    returned_cov = safe_div(queries_returning_any, len(supported))
    mean_cand_cov = round(sum(candidate_coverages) / len(candidate_coverages), 4) if candidate_coverages else None

    # Stratify by language (including negative queries cleanly) and cohort.
    def _stratify(key_fn: Callable[[EvaluationRecord], str]) -> dict[str, Any]:
        buckets: dict[str, list[CalibrationQueryObservation]] = {}
        for r in supported:
            buckets.setdefault(key_fn(r), []).append(r.observation)
        out: dict[str, Any] = {}
        for k, bucket_obs in sorted(buckets.items()):
            if not bucket_obs:
                out[k] = {"status": "not_evaluated", "n_pos": 0, "n_neg": 0}
                continue
            m = evaluate_operating_point(
                bucket_obs,
                accept_predicate=accept_predicate,
                max_results=max_results,
                bootstrap_iters=0,
            )
            out[k] = {
                "status": "evaluated",
                "n_pos": m["n_pos"],
                "n_neg": m["n_neg"],
                "pre_top1_count": m["pre_top1_count"],
                "pre_top1_rate": m["pre_top1_rate"],
                "pre_top3_count": m["pre_top3_count"],
                "pre_top3_rate": m["pre_top3_rate"],
                "post_top1_count": m["post_top1_count"],
                "post_top1_rate": m["post_top1_rate"],
                "post_top1_wilson_95": m["post_top1_wilson_95"],
                "post_top3_count": m["post_top3_count"],
                "post_top3_rate": m["post_top3_rate"],
                "post_top3_wilson_95": m["post_top3_wilson_95"],
                "mrr_at_3": m["mrr_at_3"],
                "precision": m["precision"],
                "recall": m["recall"],
                "f1": m["f1"],
                "no_match_fpr": m["no_match_fpr"],
                "false_rejection_rate": m["false_rejection_rate"],
                "confusion": m["confusion"],
            }
        return out

    lat_all = summarize_latencies([r.latency_ms for r in supported if r.latency_ms is not None])
    db_counts = [r.db_queries for r in supported if r.db_queries is not None]

    return {
        **base,
        "total_queries_submitted": len(records),
        "supported_queries": len(supported),
        "unsupported_queries": unsupported_count,
        "recall_at_1": base["post_top1_rate"],
        "recall_at_3": base["post_top3_rate"],
        "pre_map_at_3": round(sum(pre_map3_vals) / n_pos, 4) if n_pos else None,
        "map_at_3": round(sum(map3_vals) / n_pos, 4) if n_pos else None,
        "query_coverage": round(query_cov, 4) if query_cov is not None else None,
        "nonempty_return_rate": round(returned_cov, 4) if returned_cov is not None else None,
        "candidate_coverage": mean_cand_cov,
        "by_language_full": _stratify(lambda r: r.observation.language),
        "by_cohort": _stratify(lambda r: r.observation.cohort),
        "by_modality": _stratify(lambda r: r.modality),
        "latency_ms": lat_all,
        "mean_db_queries": round(sum(db_counts) / len(db_counts), 2) if db_counts else None,
    }


def compare_against_targets(
    metrics: Mapping[str, Any],
    *,
    warm_p95_ms: float | None = None,
    unauthorized_exposure_count: int = 0,
    targets: Mapping[str, float | int] = PROJECT_TARGETS,
) -> list[dict[str, Any]]:
    """Compare measured metrics against preliminary targets without hiding undefined denominators."""
    rows: list[dict[str, Any]] = []

    top1 = metrics.get("post_top1_rate")
    top1_num = metrics.get("post_top1_count", 0)
    n_pos = metrics.get("n_pos", 0)
    rows.append({
        "metric": "Top-1 Accuracy",
        "target": f">= {float(targets['top1_min']) * 100:.0f}%",
        "actual_raw": f"{top1_num}/{n_pos}",
        "actual_value": round(float(top1), 4) if top1 is not None else None,
        "delta": round(float(top1) - float(targets["top1_min"]), 4) if top1 is not None else None,
        "status": "not_evaluated" if top1 is None else ("meets_pilot_target" if top1 >= float(targets["top1_min"]) else "below_target"),
    })

    top3 = metrics.get("post_top3_rate")
    top3_num = metrics.get("post_top3_count", 0)
    rows.append({
        "metric": "Top-3 Accuracy",
        "target": f">= {float(targets['top3_min']) * 100:.0f}%",
        "actual_raw": f"{top3_num}/{n_pos}",
        "actual_value": round(float(top3), 4) if top3 is not None else None,
        "delta": round(float(top3) - float(targets["top3_min"]), 4) if top3 is not None else None,
        "status": "not_evaluated" if top3 is None else ("meets_pilot_target" if top3 >= float(targets["top3_min"]) else "below_target"),
    })

    fpr = metrics.get("no_match_fpr")
    fp_neg = metrics.get("confusion", {}).get("fp_negative_accepted", 0)
    n_neg = metrics.get("n_neg", 0)
    rows.append({
        "metric": "No-Match False-Positive Rate",
        "target": f"<= {float(targets['no_match_fpr_max']) * 100:.0f}%",
        "actual_raw": f"{fp_neg}/{n_neg}",
        "actual_value": round(float(fpr), 4) if fpr is not None else None,
        "delta": round(float(fpr) - float(targets["no_match_fpr_max"]), 4) if fpr is not None else None,
        "status": "not_evaluated" if fpr is None else ("meets_pilot_target" if fpr <= float(targets["no_match_fpr_max"]) else "above_limit"),
    })

    p95 = warm_p95_ms if warm_p95_ms is not None else metrics.get("latency_ms", {}).get("p95_ms")
    rows.append({
        "metric": "Warm p95 Latency",
        "target": f"<= {float(targets['warm_p95_ms_max']):.0f} ms",
        "actual_raw": f"{p95:.2f} ms" if p95 is not None else "n/a",
        "actual_value": round(float(p95), 2) if p95 is not None else None,
        "delta": round(float(p95) - float(targets["warm_p95_ms_max"]), 2) if p95 is not None else None,
        "status": "not_evaluated" if p95 is None else ("meets_pilot_target" if p95 <= float(targets["warm_p95_ms_max"]) else "above_limit"),
    })

    rows.append({
        "metric": "Unauthorized Result Exposure",
        "target": f"== {int(targets['unauthorized_exposure_exact'])}",
        "actual_raw": str(int(unauthorized_exposure_count)),
        "actual_value": int(unauthorized_exposure_count),
        "delta": int(unauthorized_exposure_count) - int(targets["unauthorized_exposure_exact"]),
        "status": "meets_requirement" if int(unauthorized_exposure_count) == int(targets["unauthorized_exposure_exact"]) else "security_failure",
    })
    return rows


__all__ = [
    "PROJECT_TARGETS",
    "CalibrationQueryObservation",
    "EvaluationRecord",
    "compare_against_targets",
    "compute_average_precision_at_k",
    "compute_comprehensive_metrics",
    "evaluate_operating_point",
    "safe_div",
    "summarize_latencies",
    "wilson_ci",
]
