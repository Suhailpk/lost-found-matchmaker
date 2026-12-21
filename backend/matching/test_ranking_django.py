"""Core Django, threshold-config, metric & PG16 boundary tests for Phase 4.14 (`ranking.py`).

Runs inside the core `.venv` (no PyTorch/Transformers/NumPy required) against PG16.
"""
from __future__ import annotations

import builtins
import json
import sys
import tempfile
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
from inventory import image_services, publication, services as inv_services
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import CandidateFilter, EffectiveFilters, InvalidCandidateScopeError
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.hybrid import (
    HYBRID_VERSION,
    NORMALIZATION_VERSION,
    HybridCandidateDiagnostic,
    HybridDiagnostics,
    HybridEncoderError,
    HybridPublicSuggestion,
    HybridSearchResult,
    HybridTimings,
    NormalizationConfig,
    compute_weighted_fusion,
    search_hybrid,
)
from matching.image_image import InvalidQueryImageError
from matching.image_preprocessing import IMAGE_PREPROCESSING_VERSION
from matching.keywords import KEYWORDS_VERSION
from matching.models import ItemEmbedding
from matching.ranking import (
    DEFAULT_THRESHOLD_CONFIG_PATH,
    NO_CLOSE_MATCH_MESSAGE,
    RANKING_VERSION,
    THRESHOLD_SCHEMA_VERSION,
    InvalidThresholdConfigError,
    ModeThresholdPolicy,
    RelevanceGatePolicy,
    ThresholdPolicy,
    apply_ranking_policy,
    evaluate_candidate_acceptance,
    load_threshold_policy,
    search_ranked,
)
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION

EXPERIMENTS_DIR = Path(__file__).resolve().parents[2] / "experiments"
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))
from threshold_metrics import CalibrationQueryObservation, evaluate_operating_point, wilson_ci  # noqa: E402

User = get_user_model()


def _dummy_timings() -> HybridTimings:
    return HybridTimings(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)


def _dummy_diagnostics(*, degraded: bool = False) -> HybridDiagnostics:
    return HybridDiagnostics(
        candidate_count=3,
        scored_item_count=3,
        suggestion_count=3,
        candidates_with_ready_embeddings=3,
        candidates_without_preview_count=0,
        photo_exception_candidate_count=0,
        ready_embedding_count=3,
        missing_embedding_count=0,
        failed_embedding_count=0,
        stale_embedding_count=0,
        stale_checksum_count=0,
        missing_derivative_count=0,
        invalid_vector_count=0,
        excluded_during_revalidation_count=0,
        tfidf_zero_signal=False,
        degraded_lexical_only=degraded,
        exact_copy_match_count=0,
        active_signals=("tfidf",) if degraded else ("tfidf", "clip_text_image"),
        unavailable_signals=("clip_text_image",) if degraded else (),
        truncated_variants=(False,),
        query_image_format=None,
        query_original_dimensions=None,
        query_oriented_dimensions=None,
        query_had_exif_stripped=None,
        query_had_alpha_flattened=None,
    )


def _dummy_filters() -> EffectiveFilters:
    return EffectiveFilters(
        location_ids=(UUID("00000000-0000-0000-0000-000000000101"),),
        category_id=None,
        found_from=None,
        found_until=None,
        include_unknown_dates=True,
        expanded=False,
        report_id=None,
    )


def _make_cand(
    item_id: UUID,
    *,
    rank: int,
    final_score: float,
    raw_scores: dict[str, float | None],
    strategy: str = "weighted",
    mode: str = "text",
    available: tuple[str, ...] | None = None,
    img_id: UUID | None = None,
) -> HybridCandidateDiagnostic:
    avail = available if available is not None else tuple(k for k, v in raw_scores.items() if v is not None)
    miss = tuple(k for k in ("tfidf", "clip_text_image", "clip_image_image") if k not in avail)
    return HybridCandidateDiagnostic(
        item_public_id=item_id,
        rank=rank,
        final_score=final_score,
        fusion_strategy=strategy,
        matching_mode=mode,
        publication_revision=uuid4(),
        available_signals=avail,
        missing_signals=miss,
        raw_scores=raw_scores,
        normalized_scores={k: None for k in ("tfidf", "clip_text_image", "clip_image_image")},
        signal_ranks={k: 1 for k in avail},
        evidence_coverage=1.0,
        winning_image_public_id=img_id,
        winning_preview_token=uuid4() if img_id else None,
        winning_input_digest="a" * 64 if img_id else None,
        contributing_image_count=1 if img_id else 0,
        winning_variant_index=0,
        winning_variant_label="primary",
        exact_copy_detected=False,
        reason_codes=("scored",),
    )


def _make_suggestion(item_id: UUID, rank: int, img_id: UUID | None = None) -> HybridPublicSuggestion:
    return HybridPublicSuggestion(
        rank=rank,
        item_public_id=item_id,
        publication_revision=uuid4(),
        category_public_id=UUID("00000000-0000-0000-0000-000000000201"),
        category_code="wallets",
        category_name_en="Wallets",
        category_name_ml="വാലറ്റ്",
        location_label="Main Desk",
        found_on=None,
        has_photo_exception=(img_id is None),
        winning_image_public_id=img_id,
        winning_preview_token=uuid4() if img_id else None,
    )


class RankingThresholdConfigTests(SimpleTestCase):
    def test_default_policy_loads_and_enforces_final_frozen_gate(self):
        policy = load_threshold_policy()
        self.assertEqual(policy.schema_version, THRESHOLD_SCHEMA_VERSION)
        self.assertEqual(policy.ranking_policy_version, RANKING_VERSION)
        self.assertTrue(policy.is_provisional)
        self.assertEqual(policy.calibration_readiness_status, "provisional_pilot_calibration")
        self.assertEqual(policy.no_match_message, NO_CLOSE_MATCH_MESSAGE)
        self.assertEqual(policy.max_results, 3)
        self.assertFalse(policy.allow_degraded_acceptance)
        self.assertEqual(set(policy.modes.keys()), {"text", "image", "combined"})

        with self.assertRaises(InvalidThresholdConfigError) as ctx:
            load_threshold_policy(require_final_frozen=True)
        self.assertEqual(ctx.exception.failure_code, "provisional_config_not_final")

    def test_corrupt_missing_or_invalid_threshold_artifacts_fail_cleanly(self):
        base_data = json.loads(DEFAULT_THRESHOLD_CONFIG_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            missing_path = tdir / "does_not_exist.json"
            with self.assertRaises(InvalidThresholdConfigError) as ctx:
                load_threshold_policy(missing_path)
            self.assertEqual(ctx.exception.failure_code, "corrupt_or_missing_config")

            corrupt_path = tdir / "corrupt.json"
            corrupt_path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(InvalidThresholdConfigError) as ctx:
                load_threshold_policy(corrupt_path)
            self.assertEqual(ctx.exception.failure_code, "corrupt_or_missing_config")

            def _check_mutation(mutator, expected_code: str):
                mutated = json.loads(json.dumps(base_data))
                mutator(mutated)
                p = tdir / f"{expected_code}.json"
                p.write_text(json.dumps(mutated), encoding="utf-8")
                with self.assertRaises(InvalidThresholdConfigError) as exc_ctx:
                    load_threshold_policy(p)
                self.assertEqual(exc_ctx.exception.failure_code, expected_code)

            _check_mutation(lambda d: d.__setitem__("schema_version", "9.9.9"), "unknown_schema_version")
            _check_mutation(
                lambda d: d["versions"].__setitem__("hybrid_version", "9.9.9"),
                "incompatible_component_version",
            )
            _check_mutation(lambda d: d["versions"].__setitem__("model_revision", ""), "missing_model_version")
            _check_mutation(lambda d: d["global_rules"].__setitem__("max_results", 4), "invalid_max_results")
            _check_mutation(lambda d: d["global_rules"].__setitem__("max_results", True), "invalid_max_results")
            _check_mutation(lambda d: d["global_rules"].__setitem__("no_match_message", "Nope"), "invalid_no_match_message")
            _check_mutation(
                lambda d: d["modes"]["text"].__setitem__("acceptance_threshold", -0.1),
                "invalid_threshold_range",
            )
            _check_mutation(
                lambda d: d["modes"]["text"].__setitem__("acceptance_threshold", 1.5),
                "invalid_threshold_range",
            )
            _check_mutation(
                lambda d: d["modes"]["text"].__setitem__("acceptance_threshold", True),
                "invalid_threshold_type",
            )
            _check_mutation(lambda d: d["modes"]["text"].__setitem__("weights", {}), "invalid_weights")
            _check_mutation(lambda d: d["modes"].pop("image"), "invalid_modes")

            # NaN via direct float token in JSON is also rejected cleanly.
            nan_raw = DEFAULT_THRESHOLD_CONFIG_PATH.read_text(encoding="utf-8").replace(
                '"acceptance_threshold": 0.20', '"acceptance_threshold": NaN', 1
            )
            nan_p = tdir / "nan.json"
            nan_p.write_text(nan_raw, encoding="utf-8")
            with self.assertRaises(InvalidThresholdConfigError) as ctx_nan:
                load_threshold_policy(nan_p)
            self.assertEqual(ctx_nan.exception.failure_code, "invalid_threshold_range")


class RankingDecisionAndHybridDenominatorTests(SimpleTestCase):
    def test_fixed_mode_denominator_missing_query_signal_fix_in_hybrid(self):
        # Regression check for Phase 4.13 weighted fusion denominator fix when active_signals is subset.
        item_id = uuid4()
        norm = NormalizationConfig(method="calibrated_piecewise")
        expected_w = {"tfidf": 0.50, "clip_text_image": 0.50}
        res_fixed = compute_weighted_fusion(
            {item_id: {"tfidf": 0.70, "clip_text_image": None}},
            active_signals=("tfidf",),
            weights={"tfidf": 1.0},  # simulate subset normalized weights before fix
            normalization=norm,
            missing_signal_policy="fixed_mode_denominator",
            expected_mode_weights=expected_w,
        )
        # Must remain 0.50 * 1.0 = 0.50 (NOT renormalized to 1.0!)
        self.assertAlmostEqual(res_fixed[item_id][0], 0.50, places=6)
        self.assertAlmostEqual(res_fixed[item_id][2], 0.50, places=6)

        res_req = compute_weighted_fusion(
            {item_id: {"tfidf": 0.70, "clip_text_image": None}},
            active_signals=("tfidf",),
            weights={"tfidf": 1.0},
            normalization=norm,
            missing_signal_policy="require_all_active",
            expected_mode_weights=expected_w,
        )
        self.assertEqual(res_req, {})

    def test_acceptance_boundaries_rrf_relevance_gate_and_degraded_mode(self):
        policy = load_threshold_policy()
        mode_text = policy.modes["text"]

        # Weighted cutoff 0.20 (raw_tfidf=0.0 -> norm 0.0, raw_ti=0.25 -> norm 0.40 => fused = 0.20).
        cand_exact = _make_cand(
            uuid4(), rank=1, final_score=0.20, raw_scores={"tfidf": 0.0, "clip_text_image": 0.25, "clip_image_image": None}
        )
        ok_gte, under_gte, r_gte = evaluate_candidate_acceptance(cand_exact, mode_policy=mode_text, policy=policy)
        self.assertTrue(ok_gte)
        self.assertAlmostEqual(under_gte, 0.20, places=6)
        self.assertEqual(r_gte, ("accepted",))

        policy_gt = ThresholdPolicy(**{**policy.__dict__, "threshold_comparison": "gt"})
        ok_gt, _, r_gt = evaluate_candidate_acceptance(cand_exact, mode_policy=mode_text, policy=policy_gt)
        self.assertFalse(ok_gt)
        self.assertIn("below_acceptance_threshold", r_gt)

        # Zero underlying evidence & nonfinite score rejected cleanly.
        cand_zero = _make_cand(
            uuid4(), rank=1, final_score=0.25, raw_scores={"tfidf": 0.0, "clip_text_image": None, "clip_image_image": None}
        )
        ok_z, _, r_z = evaluate_candidate_acceptance(cand_zero, mode_policy=mode_text, policy=policy)
        self.assertFalse(ok_z)
        self.assertEqual(r_z, ("zero_underlying_evidence",))

        cand_nan = _make_cand(
            uuid4(),
            rank=1,
            final_score=float("nan"),
            raw_scores={"tfidf": 0.5, "clip_text_image": 0.3, "clip_image_image": None},
        )
        ok_n, _, r_n = evaluate_candidate_acceptance(cand_nan, mode_policy=mode_text, policy=policy)
        self.assertFalse(ok_n)
        self.assertEqual(r_n, ("nonfinite_final_score",))

        # RRF high rank #1 with weak underlying relevance MUST be blocked by relevance_gate.
        rrf_policy = ModeThresholdPolicy(
            mode="text",
            fusion_strategy="rrf",
            weights={"tfidf": 0.5, "clip_text_image": 0.5},
            acceptance_threshold=0.02,
            relevance_gate=RelevanceGatePolicy(
                min_underlying_weighted_score=0.20,
                weights={"tfidf": 0.5, "clip_text_image": 0.5},
                min_raw_scores={},
                require_any_nonzero_evidence=True,
            ),
            calibration_status="test",
            calibration_method="test",
        )
        rrf_weak = _make_cand(
            uuid4(),
            rank=1,
            final_score=0.03279,
            raw_scores={"tfidf": 0.02, "clip_text_image": 0.17, "clip_image_image": None},
            strategy="rrf",
        )
        ok_rrf_w, under_rrf_w, r_rrf_w = evaluate_candidate_acceptance(rrf_weak, mode_policy=rrf_policy, policy=policy)
        self.assertFalse(ok_rrf_w)
        self.assertLess(under_rrf_w, 0.20)
        self.assertEqual(r_rrf_w, ("below_relevance_gate",))

        rrf_strong = _make_cand(
            uuid4(),
            rank=1,
            final_score=0.03279,
            raw_scores={"tfidf": 0.35, "clip_text_image": 0.30, "clip_image_image": None},
            strategy="rrf",
        )
        ok_rrf_s, _, _ = evaluate_candidate_acceptance(rrf_strong, mode_policy=rrf_policy, policy=policy)
        self.assertTrue(ok_rrf_s)

        # Degraded Mode D disabled by default, respects threshold only when explicitly opted-in.
        deg_cand = _make_cand(
            uuid4(),
            rank=1,
            final_score=0.70,
            raw_scores={"tfidf": 0.50, "clip_text_image": None, "clip_image_image": None},
            available=("tfidf",),
        )
        ok_deg, _, r_deg = evaluate_candidate_acceptance(
            deg_cand, mode_policy=mode_text, policy=policy, is_degraded_lexical=True
        )
        self.assertFalse(ok_deg)
        self.assertEqual(r_deg, ("degraded_mode_acceptance_disabled",))

        policy_deg_on = ThresholdPolicy(
            **{**policy.__dict__, "allow_degraded_acceptance": True, "degraded_lexical_min_score": 0.30}
        )
        ok_deg_on, _, _ = evaluate_candidate_acceptance(
            deg_cand, mode_policy=mode_text, policy=policy_deg_on, is_degraded_lexical=True
        )
        self.assertTrue(ok_deg_on)

    def test_apply_ranking_policy_dedup_ties_cap_and_no_close_match(self):
        policy = load_threshold_policy()
        id_b = UUID("00000000-0000-0000-0000-000000000002")
        id_a = UUID("00000000-0000-0000-0000-000000000001")
        id_c = UUID("00000000-0000-0000-0000-000000000003")
        id_d = UUID("00000000-0000-0000-0000-000000000004")
        img_a = uuid4()

        # Construct 4 passing distinct items + 1 duplicate of id_a (id_b and id_a tied at 0.55 -> id_a sorts first).
        raw_pass = {"tfidf": 0.50, "clip_text_image": 0.35, "clip_image_image": None}
        ranked = (
            _make_cand(id_b, rank=1, final_score=0.55, raw_scores=raw_pass),
            _make_cand(id_a, rank=2, final_score=0.55, raw_scores=raw_pass, img_id=img_a),
            _make_cand(id_a, rank=3, final_score=0.55, raw_scores=raw_pass, img_id=img_a),
            _make_cand(id_c, rank=4, final_score=0.45, raw_scores=raw_pass),
            _make_cand(id_d, rank=5, final_score=0.35, raw_scores=raw_pass),
        )
        suggestions = (
            _make_suggestion(id_b, 1),
            _make_suggestion(id_a, 2, img_a),
            _make_suggestion(id_c, 3),
            _make_suggestion(id_d, 4),
        )
        hyb_ok = HybridSearchResult(
            status="ok",
            hybrid_version=HYBRID_VERSION,
            matching_mode="text",
            fusion_strategy="weighted",
            normalization_method="calibrated_piecewise",
            normalization_version=NORMALIZATION_VERSION,
            missing_signal_policy="fixed_mode_denominator",
            weights_used={"tfidf": 0.5, "clip_text_image": 0.5},
            rrf_k=None,
            image_aggregation="max",
            threshold_status="uncalibrated_ranked_suggestions",
            requires_staff_verification=True,
            recipe_code=policy.model_code,
            model_name=policy.model_name,
            model_revision=policy.model_revision,
            artifact_digest="0" * 64,
            preprocessing_version="4.9.0",
            text_preprocessing_version=TEXT_PREPROCESSING_VERSION,
            image_preprocessing_version=IMAGE_PREPROCESSING_VERSION,
            effective_filters=_dummy_filters(),
            suggestions=suggestions,
            ranked=ranked,
            candidate_count=4,
            scored_item_count=4,
            diagnostics=_dummy_diagnostics(),
            timings=_dummy_timings(),
        )
        res = apply_ranking_policy(hyb_ok, policy=policy)
        self.assertEqual(res.status, "matched")
        self.assertIsNone(res.message)
        self.assertEqual(res.accepted_count, 3)
        self.assertEqual([s.item_public_id for s in res.suggestions], [id_a, id_b, id_c])
        self.assertEqual([s.rank for s in res.suggestions], [1, 2, 3])
        self.assertTrue(all(s.requires_staff_verification for s in res.suggestions))
        self.assertTrue(all(not hasattr(s, "final_score") and not hasattr(s, "raw_scores") for s in res.suggestions))
        self.assertIn("truncated_by_top_k_cap", res.decision_diagnostics[-1].reason_codes)

        # Single accepted result must not pad up to 3; below-threshold yields exact No close match.
        hyb_one = HybridSearchResult(
            **{
                **hyb_ok.__dict__,
                "ranked": (
                    _make_cand(id_a, rank=1, final_score=0.55, raw_scores=raw_pass, img_id=img_a),
                    _make_cand(
                        id_b, rank=2, final_score=0.05, raw_scores={"tfidf": 0.01, "clip_text_image": 0.16, "clip_image_image": None}
                    ),
                ),
                "suggestions": (_make_suggestion(id_a, 1, img_a), _make_suggestion(id_b, 2)),
            }
        )
        res_one = apply_ranking_policy(hyb_one, policy=policy)
        self.assertEqual(res_one.accepted_count, 1)
        self.assertEqual(len(res_one.suggestions), 1)

        hyb_none = HybridSearchResult(
            **{
                **hyb_ok.__dict__,
                "ranked": (
                    _make_cand(
                        id_b, rank=1, final_score=0.05, raw_scores={"tfidf": 0.01, "clip_text_image": 0.16, "clip_image_image": None}
                    ),
                ),
                "suggestions": (_make_suggestion(id_b, 1),),
            }
        )
        res_none = apply_ranking_policy(hyb_none, policy=policy)
        self.assertEqual(res_none.status, "no_match")
        self.assertEqual(res_none.message, "No close match.")
        self.assertEqual(res_none.suggestions, ())

        # Version mismatch guard:
        hyb_stale = HybridSearchResult(**{**hyb_ok.__dict__, "model_revision": "stale-rev"})
        with self.assertRaises(InvalidThresholdConfigError) as ctx_rev:
            apply_ranking_policy(hyb_stale, policy=policy)
        self.assertEqual(ctx_rev.exception.failure_code, "model_revision_mismatch")

    def test_threshold_metrics_confusion_and_zero_denominators(self):
        self.assertEqual(wilson_ci(0, 0), (None, None))
        obs = [
            CalibrationQueryObservation("p1", True, "A", "g1", "en", "c", (("A", 0.5, {}),)),
            CalibrationQueryObservation("p2", True, "B", "g2", "ml", "c", (("X", 0.4, {}), ("B", 0.3, {}))),
            CalibrationQueryObservation("p3", True, "C", "g3", "en", "c", (("X", 0.4, {}),)),
            CalibrationQueryObservation("p4", True, "D", "g4", "en", "c", (("D", 0.1, {}),)),
            CalibrationQueryObservation("n1", False, None, "n1", "en", "c", (("A", 0.3, {}),)),
            CalibrationQueryObservation("n2", False, None, "n2", "en", "c", ()),
        ]
        m = evaluate_operating_point(obs, accept_predicate=lambda s, _r: s >= 0.25, bootstrap_iters=50)
        # TP=2 (p1 rank 1, p2 rank 2), wrong_item_accepted=1 (p3!), fn=1 (p4), fp_neg=1 (n1), tn=1 (n2)
        self.assertEqual(m["confusion"], {
            "tp_correct": 2,
            "wrong_item_accepted": 1,
            "fn_no_result": 1,
            "fp_negative_accepted": 1,
            "tn_negative_rejected": 1,
        })
        self.assertAlmostEqual(m["precision"], 2 / 4, places=4)
        self.assertAlmostEqual(m["recall"], 2 / 4, places=4)
        self.assertAlmostEqual(m["no_match_fpr"], 0.5, places=4)
        self.assertAlmostEqual(m["false_rejection_rate"], 0.25, places=4)
        self.assertAlmostEqual(m["mrr_at_3"], (1.0 + 0.5 + 0.0 + 0.0) / 4.0, places=4)

        # Reject-all zero-denominator must return precision=None, f1=None explicitly (not 0.0/1.0):
        m_rej = evaluate_operating_point(obs, accept_predicate=lambda _s, _r: False, bootstrap_iters=20)
        self.assertIsNone(m_rej["precision"])
        self.assertIsNone(m_rej["f1"])
        self.assertEqual(m_rej["recall"], 0.0)
        self.assertEqual(m_rej["no_match_fpr"], 0.0)
        self.assertEqual(m_rej["false_rejection_rate"], 1.0)


class RankedSearchAuthorizationAndBoundaryTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.owner = User.objects.create_user("rnk_owner", "rnk_owner@example.test", "pass-1234")
        cls.inactive_user = User.objects.create_user("rnk_inactive", "rnk_inact@example.test", "pass-1234", is_active=False)
        cls.model_version, _ = register_model_version()

    def test_auth_empty_corrupt_config_and_missing_ml_never_mask_errors_as_no_match(self):
        with self.assertRaises(PermissionDenied):
            search_ranked(
                self.inactive_user,
                CandidateFilter(location_ids=[self.location.public_id]),
                query_text="black wallet",
            )

        with self.assertRaises(InvalidCandidateScopeError):
            search_ranked(
                self.owner,
                CandidateFilter(location_ids=[uuid4()]),
                query_text="black wallet",
            )

        with self.assertRaises(InvalidQueryImageError):
            search_ranked(
                self.owner,
                CandidateFilter(location_ids=[self.location.public_id]),
                image_source="/etc/passwd",  # type: ignore[arg-type]
                mode="image",
            )

        with self.assertRaises(InvalidThresholdConfigError):
            search_ranked(
                self.owner,
                CandidateFilter(location_ids=[self.location.public_id]),
                query_text="black wallet",
                config_path="/nonexistent/thresholds.json",
            )

        # Empty eligible catalog cleanly yields "No close match."
        empty_res = search_ranked(
            self.owner,
            CandidateFilter(location_ids=[self.location.public_id]),
            query_text="black wallet",
        )
        self.assertEqual(empty_res.status, "no_match")
        self.assertEqual(empty_res.message, "No close match.")
        self.assertEqual(empty_res.suggestions, ())
        self.assertTrue(empty_res.requires_staff_verification)

        # Published eligible candidate + simulated missing ML libs raises HybridEncoderError (NOT No close match.):
        item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.item.category.pk,
            custody_location_id=self.location.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=self.location.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en="Black leather wallet",
            description_ml="കറുത്ത വാലറ്റ്",
        )
        r = image_services.add_found_image(actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture()))
        p = image_services.prepare_found_image_preview(actor=self.staff, organization_id=self.org.pk, image_id=r.pk)
        img = image_services.approve_found_image(actor=self.staff, organization_id=self.org.pk, image_id=p.pk, preview_token=p.preview_token)
        rev = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=item.public_id,
            description_en="Black leather wallet",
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

        def block_ml(name, *args, **kwargs):
            if name in {"numpy", "torch", "transformers", "sklearn", "scipy"} or name.startswith(
                ("numpy.", "torch.", "transformers.", "sklearn.", "scipy.")
            ):
                raise ImportError(f"Blocked {name} in .venv")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=block_ml):
            with self.assertRaises(HybridEncoderError):
                search_ranked(
                    self.owner,
                    CandidateFilter(location_ids=[self.location.public_id]),
                    query_text="black leather wallet",
                    mode="text",
                )

        self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
