"""Automated unit and integration tests for Phase 4.16 evaluation, metrics, provenance, and policy freeze."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (PROJECT_ROOT, BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-p416-test-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client, TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from experiments.dataset_pipeline import DEFAULT_ROOT as DATASET_ROOT, audit_personal_dataset_permissions  # noqa: E402
from experiments.db_safety import assert_disposable_test_database  # noqa: E402
from experiments.evaluate_matching import (  # noqa: E402
    POLICY_V4_16_PATH,
    SUMMARY_JSON_PATH,
    check_heldout_readiness_gate,
    verify_provenance_and_inventory,
)
from experiments.evaluation_metrics import (  # noqa: E402
    CalibrationQueryObservation,
    EvaluationRecord,
    compare_against_targets,
    compute_average_precision_at_k,
    compute_comprehensive_metrics,
    summarize_latencies,
    wilson_ci,
)
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category, PublicationReason  # noqa: E402
from matching.admission import reset_admission_state  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe  # noqa: E402
from matching.image_image import EvaluationPhotoRecord, check_evaluation_pair_independence  # noqa: E402
from matching.ranking import InvalidThresholdConfigError, load_threshold_policy, search_ranked  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


class EvaluationMetricFormulaTests(unittest.TestCase):
    """Verify exact mathematical formulas, zero denominators, and wrong-item handling."""

    def test_hand_worked_metrics_wrong_item_and_zero_denominators(self):
        # 4 positive queries + 2 negative queries:
        # q1: correct at rank 1 (score 0.80 >= 0.50) -> TP, r=1 -> 1.0
        # q2: correct at rank 3 (score 0.60 >= 0.50) -> TP, r=3 -> 1/3
        # q3: ONLY wrong item above threshold (wrong_item_accepted=1, must NOT be TP!)
        # q4: correct item below threshold (0.20 < 0.50) -> FN reject
        # n1: negative above threshold -> FP
        # n2: negative below threshold -> TN
        records = [
            EvaluationRecord(
                CalibrationQueryObservation("q1", True, "i1", "g1", "en", "c", (("i1", 0.80, {}), ("i2", 0.40, {}))),
                "text", True, 2, 5, 100.0, 10,
            ),
            EvaluationRecord(
                CalibrationQueryObservation("q2", True, "i2", "g2", "ml", "c", (("i3", 0.70, {}), ("i4", 0.65, {}), ("i2", 0.60, {}))),
                "text", True, 3, 5, 200.0, 10,
            ),
            EvaluationRecord(
                CalibrationQueryObservation("q3", True, "i3", "g3", "en", "c", (("i9", 0.75, {}),)),
                "text", True, 1, 5, 300.0, 10,
            ),
            EvaluationRecord(
                CalibrationQueryObservation("q4", True, "i4", "g4", "manglish", "c", (("i4", 0.20, {}),)),
                "text", True, 1, 5, 400.0, 10,
            ),
            EvaluationRecord(
                CalibrationQueryObservation("n1", False, None, "ng1", "en", "neg", (("i1", 0.55, {}),)),
                "text", True, 1, 5, 50.0, 8,
            ),
            EvaluationRecord(
                CalibrationQueryObservation("n2", False, None, "ng2", "ml", "neg", (("i2", 0.30, {}),)),
                "text", True, 1, 5, 50.0, 8,
            ),
        ]
        m = compute_comprehensive_metrics(records, accept_predicate=lambda sc, _raw: sc >= 0.50, bootstrap_iters=0)
        self.assertEqual(m["n_pos"], 4)
        self.assertEqual(m["n_neg"], 2)
        self.assertEqual(m["post_top1_count"], 1)
        self.assertAlmostEqual(m["post_top1_rate"], 0.25)
        self.assertEqual(m["post_top3_count"], 2)
        self.assertAlmostEqual(m["post_top3_rate"], 0.50)
        self.assertAlmostEqual(m["mrr_at_3"], round((1.0 + 1.0 / 3.0) / 4.0, 4))
        self.assertAlmostEqual(m["map_at_3"], round((1.0 + 1.0 / 3.0) / 4.0, 4))
        self.assertEqual(m["confusion"]["tp_correct"], 2)
        self.assertEqual(m["confusion"]["wrong_item_accepted"], 1)
        self.assertEqual(m["confusion"]["fn_no_result"], 1)
        self.assertEqual(m["confusion"]["fp_negative_accepted"], 1)
        self.assertEqual(m["confusion"]["tn_negative_rejected"], 1)
        # TP=2, FP=fp_neg(1)+wrong(1)=2 -> P = 2/4 = 0.50; Recall = 2/4 = 0.50; F1 = 0.50
        self.assertAlmostEqual(m["precision"], 0.50)
        self.assertAlmostEqual(m["recall"], 0.50)
        self.assertAlmostEqual(m["f1"], 0.50)
        self.assertAlmostEqual(m["no_match_fpr"], 0.50)
        self.assertAlmostEqual(m["false_rejection_rate"], 0.25)

        # Zero denominators explicitly yield None (never 0.0 or 1.0)
        empty_m = compute_comprehensive_metrics([], accept_predicate=lambda sc, _raw: sc >= 0.50, bootstrap_iters=0)
        self.assertIsNone(empty_m["post_top1_rate"])
        self.assertIsNone(empty_m["precision"])
        self.assertIsNone(empty_m["recall"])
        self.assertIsNone(empty_m["f1"])
        self.assertIsNone(empty_m["no_match_fpr"])
        self.assertEqual(wilson_ci(0, 0), (None, None))
        self.assertAlmostEqual(compute_average_precision_at_k(["a", "b", "c"], "c", k=3), 1.0 / 3.0)

        lat = summarize_latencies([10.0, 20.0, 30.0])
        self.assertEqual(lat["median_ms"], 20.0)
        targets = compare_against_targets(m, warm_p95_ms=350.0, unauthorized_exposure_count=0)
        self.assertEqual({r["metric"]: r["status"] for r in targets}["Unauthorized Result Exposure"], "meets_requirement")


class DatasetProvenanceAndFrozenPolicyTests(unittest.TestCase):
    """Verify personal dataset provenance, quarantine/split isolation, and frozen v4.16 policy."""

    def test_real_dataset_provenance_isolation_and_quarantine(self):
        perm = audit_personal_dataset_permissions(DATASET_ROOT)
        self.assertEqual(perm["approved_count"], 24)
        self.assertEqual(perm["pending_count"], 0)
        self.assertEqual(perm["calibration_personal_photos"], 15)
        self.assertEqual(perm["heldout_personal_photos"], 9)

        prov = verify_provenance_and_inventory(DATASET_ROOT)
        self.assertEqual(prov["quarantined_count"], 7)
        self.assertEqual(len(prov["independent_pair_checks"]), 12)
        self.assertTrue(all(p["independent_ok"] for p in prov["independent_pair_checks"]))

        # Cross-split pair and duplicate SHA-256 must fail independence gate
        h1 = "a" * 64
        h2 = "b" * 64
        h3 = "c" * 64
        h4 = "d" * 64
        gal = EvaluationPhotoRecord("g1", "itm-1", "cap_1", "src_1", h1, h2, partition="calibration")
        bad_split = EvaluationPhotoRecord("q1", "itm-1", "cap_2", "src_2", h3, h4, partition="heldout")
        ok_split, reason_split = check_evaluation_pair_independence(bad_split, gal)
        self.assertFalse(ok_split)
        self.assertEqual(reason_split, "split_mismatch")

        bad_dup = EvaluationPhotoRecord("q2", "itm-1", "cap_2", "src_2", h1, h4, partition="calibration")
        ok_dup, reason_dup = check_evaluation_pair_independence(bad_dup, gal)
        self.assertFalse(ok_dup)
        self.assertEqual(reason_dup, "identical_source_sha256")

    def test_frozen_v4_16_policy_enforces_provisional_guard_and_gate(self):
        if not POLICY_V4_16_PATH.exists():
            self.skipTest("thresholds_v4_16.json not generated yet")
        policy = load_threshold_policy(config_path=POLICY_V4_16_PATH, require_final_frozen=False)
        self.assertEqual(policy.ranking_policy_version, "4.16.0")
        self.assertEqual(policy.schema_version, "4.16.0")
        self.assertTrue(policy.is_provisional)
        self.assertEqual(policy.calibration_readiness_status, "pilot_frozen_evaluation")
        self.assertFalse(policy.allow_degraded_acceptance)

        with self.assertRaises(InvalidThresholdConfigError) as ctx:
            load_threshold_policy(config_path=POLICY_V4_16_PATH, require_final_frozen=True)
        self.assertEqual(ctx.exception.failure_code, "provisional_config_not_final")

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            doc = json.loads(POLICY_V4_16_PATH.read_text(encoding="utf-8"))
            doc["global_rules"]["allow_degraded_acceptance"] = "invalid"
            bad.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(InvalidThresholdConfigError):
                load_threshold_policy(config_path=bad)

        gate = check_heldout_readiness_gate(DATASET_ROOT, POLICY_V4_16_PATH)
        self.assertTrue(gate["pilot_heldout_permitted"])
        self.assertFalse(gate["full_final_evaluation_ready"])
        self.assertTrue(gate["final_frozen_guard_verified"])


class APIOfflineParityPG16Tests(TransactionTestCase):
    """Verify PG16 + OpenCLIP API parity, cleanup, and zero unauthorized exposure on v4.16 policy."""

    @classmethod
    def setUpClass(cls):
        # This suite is also run directly with unittest. Verify the database
        # before enabling Django's fixture cleanup on TransactionTestCase.
        assert_disposable_test_database()
        super().setUpClass()

    def test_api_offline_parity_and_unauthorized_exclusion(self):
        if not POLICY_V4_16_PATH.exists():
            self.skipTest("thresholds_v4_16.json not generated yet")
        ident = assert_disposable_test_database()
        self.assertEqual(ident["database"], "matchmaker_test")

        recipe = ModelRecipe.from_json_file()
        mv, _ = register_model_version(recipe)
        pol = load_threshold_policy(config_path=POLICY_V4_16_PATH, require_final_frozen=False)

        tag = f"p416t_{uuid4().hex[:8]}"
        staff = User.objects.create_user(f"s_{tag}", f"s_{tag}@example.test", "pw1234")
        admin = User.objects.create_user(f"a_{tag}", f"a_{tag}@example.test", "pw1234")
        searcher = User.objects.create_user(f"u_{tag}", f"u_{tag}@example.test", "pw1234")
        org = Organization.objects.create(
            name=f"P416 {tag}", slug=f"p416-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        loc = org.locations.create(code="main", name="Main", public_label="Main Desk")
        m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org.staff_location_assignments.create(membership=m, location=loc, is_active=True)
        cat = Category.objects.create(code=f"cat_{tag}", name_en="Bottles", name_ml="കുപ്പി", is_active=True)

        gallery_bytes = (DATASET_ROOT / "sanitized/gallery/itm-0007_gallery_01.jpg").read_bytes()
        query_bytes = (DATASET_ROOT / "sanitized/queries/itm-0007_query_01.jpg").read_bytes()

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "matching-spool"
            spool.mkdir(mode=0o700, parents=True, exist_ok=True)
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "items",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "ev",
                MATCHING_API_ENABLED=True,
                MATCHING_ALLOW_PROVISIONAL_POLICY=True,
                MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
                MATCHING_THRESHOLD_CONFIG_PATH=str(POLICY_V4_16_PATH),
                MATCHING_QUERY_TEMP_ROOT=spool,
                MATCHING_RATE_LIMIT_PER_ACCOUNT=100,
                MATCHING_RATE_LIMIT_PER_IP=200,
                ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
            ):
                fi = inv_services.receive_found_item(
                    actor=staff, organization_id=org.pk, category_id=cat.pk, custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2), found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en="Transparent plastic water bottle with blue cap",
                    description_ml="നീല അടപ്പുള്ള പ്ലാസ്റ്റിക് കുപ്പി",
                )
                ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(gallery_bytes))
                pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)
                rev = publication.request_publication(
                    actor=staff, organization_id=org.pk, item_id=fi.public_id,
                    description_en="Transparent plastic water bottle with blue cap",
                    description_ml="നീല അടപ്പുള്ള പ്ലാസ്റ്റിക് കുപ്പി", sensitive=True, reviewed=True,
                )
                publication.publish(actor=admin, organization_id=org.pk, item_id=fi.public_id, revision=rev.revision, sensitive=True, reviewed=True)

                # Withdrawn item must NEVER be surfaced
                fi_w = inv_services.receive_found_item(
                    actor=staff, organization_id=org.pk, category_id=cat.pk, custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2), found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en="Withdrawn steel mug", description_ml="തിരികെ എടുത്ത കപ്പ്",
                )
                rev_w = publication.request_publication(
                    actor=staff, organization_id=org.pk, item_id=fi_w.public_id,
                    description_en="Withdrawn steel mug", description_ml="തിരികെ എടുത്ത കപ്പ്", sensitive=True, reviewed=True,
                )
                publication.approve_photo_exception(actor=admin, organization_id=org.pk, item_id=fi_w.public_id, revision=rev_w.revision, reason=PublicationReason.PRIVACY)
                pub_w = publication.publish(actor=admin, organization_id=org.pk, item_id=fi_w.public_id, revision=rev_w.revision, sensitive=True, reviewed=True)
                publication.unpublish(actor=admin, organization_id=org.pk, item_id=fi_w.public_id, revision=pub_w.revision, reason=PublicationReason.PRIVACY)

                refresh_embeddings_for_model(mv, num_threads=2)
                reset_admission_state()

                c = Client(enforce_csrf_checks=True)
                c.force_login(searcher)
                c.defaults["HTTP_X_CSRFTOKEN"] = c.get("/api/v1/csrf/").json()["csrf_token"]

                # Offline vs API parity across text, image, combined, and no_match
                for mode_name, qtext, qb in [
                    ("text", "blue cap plastic bottle", None),
                    ("image", None, query_bytes),
                    ("combined", "blue cap plastic bottle", query_bytes),
                    ("text", "gold diamond necklace", None),
                ]:
                    off = search_ranked(
                        searcher, CandidateFilter(location_ids=[loc.public_id]),
                        query_text=qtext, image_source=qb, mode=mode_name, policy=pol, temp_root=spool, num_threads=2,
                    )
                    if qb is None:
                        resp = c.post(
                            "/api/v1/matching/search/",
                            {"mode": mode_name, "query_text": qtext, "location_ids": [str(loc.public_id)]},
                            content_type="application/json",
                            HTTP_HOST="127.0.0.1",
                        )
                    else:
                        mp = {"mode": mode_name, "location_ids": str(loc.public_id), "query_image": SimpleUploadedFile("q.jpg", qb, content_type="image/jpeg")}
                        if qtext is not None:
                            mp["query_text"] = qtext
                        resp = c.post("/api/v1/matching/search/", mp, HTTP_HOST="127.0.0.1")
                    self.assertEqual(resp.status_code, 200)
                    body = resp.json()
                    self.assertEqual(body["status"], off.status)
                    self.assertEqual(body["policy_version"], "4.16.0")
                    self.assertTrue(body["requires_staff_verification"])
                    self.assertFalse(body["threshold_calibrated"])
                    self.assertEqual([r["item_id"] for r in body["results"]], [str(s.item_public_id) for s in off.suggestions])
                    for r in body["results"]:
                        self.assertNotEqual(r["item_id"], str(fi_w.public_id))

                self.assertEqual(len(list(spool.iterdir())), 0)

        # Verify privacy-safe aggregate summary exists without personal image file leakage
        if SUMMARY_JSON_PATH.exists():
            raw_sum = SUMMARY_JSON_PATH.read_text(encoding="utf-8")
            self.assertNotIn("sanitized/queries/", raw_sum)

    def test_notebook_12_structure_and_clean_outputs(self):
        import nbformat

        nb_path = PROJECT_ROOT / "experiments" / "notebooks" / "12_ai_evaluation_and_visualization.ipynb"
        self.assertTrue(nb_path.exists())
        nb = nbformat.read(nb_path, as_version=4)
        code_cells = [c for c in nb.cells if c.cell_type == "code"]
        self.assertGreaterEqual(len(code_cells), 5)
        for c in code_cells:
            self.assertEqual(c.get("outputs", []), [])
            self.assertIsNone(c.get("execution_count"))


if __name__ == "__main__":
    unittest.main()
