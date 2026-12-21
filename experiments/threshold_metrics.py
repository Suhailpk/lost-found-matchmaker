"""Pure Python threshold-sweep & confusion-matrix calibration metrics (Phase 4.14).

Handles zero denominators explicitly (`None` instead of misleading 0.0/1.0), computes
Wilson binomial 95% CIs and physical-item-group cluster bootstrap CIs, and treats any
positive query returning ONLY wrong items as a failed retrieval (never a TP).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass(frozen=True)
class CalibrationQueryObservation:
    """Captured full-precision scores for one calibration query before thresholding."""

    query_id: str
    is_positive: bool
    expected_item_id: str | None
    expected_item_group: str
    language: str
    cohort: str
    candidate_scores: tuple[tuple[str, float, dict[str, float | None]], ...]
    # Tuple of (item_id, fused_score, raw_scores_dict) sorted descending deterministically.


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float | None, float | None]:
    """Return 95% Wilson binomial confidence interval, or `(None, None)` when `total == 0`."""
    if total <= 0:
        return None, None
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def safe_div(num: int | float, den: int | float) -> float | None:
    """Divide explicitly returning `None` when denominator is zero."""
    if den <= 0:
        return None
    return float(num) / float(den)


def evaluate_operating_point(
    observations: Sequence[CalibrationQueryObservation],
    *,
    accept_predicate: Callable[[float, dict[str, float | None]], bool],
    max_results: int = 3,
    bootstrap_iters: int = 500,
    bootstrap_seed: int = 20261220,
) -> dict:
    """Evaluate query-level confusion matrix, retrieval accuracy, and CIs at one gate."""
    pos_obs = [o for o in observations if o.is_positive]
    neg_obs = [o for o in observations if not o.is_positive]

    n_pos = len(pos_obs)
    n_neg = len(neg_obs)

    pre_top1 = 0
    pre_top3 = 0
    post_top1 = 0
    post_top3 = 0
    mrr3_vals: list[float] = []

    tp_correct = 0
    wrong_item_accepts = 0
    fn_rejects = 0
    fp_neg = 0
    tn_neg = 0
    pos_item_cluster_hits: dict[str, list[int]] = {}
    by_lang: dict[str, dict[str, int]] = {}

    for o in pos_obs:
        pre_ids = [iid for iid, _, _ in o.candidate_scores]
        if o.expected_item_id and pre_ids[:1] == [o.expected_item_id]:
            pre_top1 += 1
        if o.expected_item_id and o.expected_item_id in pre_ids[:max_results]:
            pre_top3 += 1

        accepted = [
            (iid, sc, raw)
            for iid, sc, raw in o.candidate_scores
            if accept_predicate(sc, raw)
        ][:max_results]
        acc_ids = [iid for iid, _, _ in accepted]

        hit3 = bool(o.expected_item_id and o.expected_item_id in acc_ids)
        hit1 = bool(o.expected_item_id and acc_ids[:1] == [o.expected_item_id])
        if hit1:
            post_top1 += 1
        if hit3:
            post_top3 += 1
            tp_correct += 1
            rank = acc_ids.index(o.expected_item_id) + 1
            mrr3_vals.append(1.0 / rank)
        else:
            mrr3_vals.append(0.0)
            if acc_ids:
                wrong_item_accepts += 1
            else:
                fn_rejects += 1

        pos_item_cluster_hits.setdefault(o.expected_item_group, []).append(1 if hit3 else 0)
        lrow = by_lang.setdefault(o.language, {"n": 0, "post_top1": 0, "post_top3": 0})
        lrow["n"] += 1
        if hit1:
            lrow["post_top1"] += 1
        if hit3:
            lrow["post_top3"] += 1

    for o in neg_obs:
        accepted = [
            (iid, sc, raw)
            for iid, sc, raw in o.candidate_scores
            if accept_predicate(sc, raw)
        ][:max_results]
        if accepted:
            fp_neg += 1
        else:
            tn_neg += 1

    # Query-level precision counts ANY false-positive OR wrong-item accepted query as FP:
    tp = tp_correct
    fp = fp_neg + wrong_item_accepts
    fn = fn_rejects + wrong_item_accepts
    # Note: strictly report both `wrong_item_accepts` and `fn_rejects` alongside derived P/R/F1.
    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, n_pos)
    f1 = (
        (2.0 * precision * recall / (precision + recall))
        if (precision is not None and recall is not None and (precision + recall) > 0.0)
        else None
    )
    nm_fpr = safe_div(fp_neg, n_neg)
    frr = safe_div(fn_rejects, n_pos)

    # Item-group cluster bootstrap for Top-3 to reflect repeated-item correlation.
    boot_ci: tuple[float | None, float | None] = (None, None)
    groups = list(pos_item_cluster_hits.values())
    if groups and bootstrap_iters > 0:
        rng = random.Random(bootstrap_seed)
        samples: list[float] = []
        k_groups = len(groups)
        for _ in range(bootstrap_iters):
            hits = 0
            total_g = 0
            for _g in range(k_groups):
                picked = groups[rng.randrange(k_groups)]
                hits += sum(picked)
                total_g += len(picked)
            if total_g > 0:
                samples.append(hits / total_g)
        samples.sort()
        lo_idx = max(0, min(len(samples) - 1, int(0.025 * len(samples))))
        hi_idx = max(0, min(len(samples) - 1, int(0.975 * len(samples))))
        boot_ci = (round(samples[lo_idx], 4), round(samples[hi_idx], 4))

    return {
        "n_pos": n_pos,
        "n_neg": n_neg,
        "n_pos_item_groups": len(pos_item_cluster_hits),
        "pre_top1_count": pre_top1,
        "pre_top1_rate": safe_div(pre_top1, n_pos),
        "pre_top3_count": pre_top3,
        "pre_top3_rate": safe_div(pre_top3, n_pos),
        "post_top1_count": post_top1,
        "post_top1_rate": safe_div(post_top1, n_pos),
        "post_top1_wilson_95": list(wilson_ci(post_top1, n_pos)),
        "post_top3_count": post_top3,
        "post_top3_rate": safe_div(post_top3, n_pos),
        "post_top3_wilson_95": list(wilson_ci(post_top3, n_pos)),
        "post_top3_cluster_bootstrap_95": list(boot_ci),
        "mrr_at_3": round(sum(mrr3_vals) / n_pos, 4) if n_pos else None,
        "confusion": {
            "tp_correct": tp_correct,
            "wrong_item_accepted": wrong_item_accepts,
            "fn_no_result": fn_rejects,
            "fp_negative_accepted": fp_neg,
            "tn_negative_rejected": tn_neg,
        },
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
        "no_match_fpr": round(nm_fpr, 4) if nm_fpr is not None else None,
        "no_match_fpr_wilson_95": list(wilson_ci(fp_neg, n_neg)),
        "false_rejection_rate": round(frr, 4) if frr is not None else None,
        "by_language": {
            lang: {
                **d,
                "post_top1_rate": safe_div(d["post_top1"], d["n"]),
                "post_top3_rate": safe_div(d["post_top3"], d["n"]),
            }
            for lang, d in sorted(by_lang.items())
        },
    }
