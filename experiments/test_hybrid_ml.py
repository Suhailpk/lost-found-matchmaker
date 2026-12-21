"""Automated Phase 4.13 unit, PG16 OpenCLIP integration, privacy & audit tests.

Run via `.venv-ai` against disposable PostgreSQL 16 (`55444`):
    POSTGRES_PORT=55444 ... .venv-ai/bin/python -m unittest experiments/test_hybrid_ml.py -v
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-hybrid-ml-test-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from dataset_pipeline import CHECKLIST_FIELDS, IMAGE_FIELDS, audit_personal_dataset_permissions  # noqa: E402
from db_safety import assert_disposable_test_database  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.test import TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from audit.models import AuditLog  # noqa: E402
from inventory import image_services, lost_reports, publication, services as inv_services  # noqa: E402
from inventory.models import Category, ItemImage  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import EncodedImageEmbedding, ModelRecipe, ModelRecipeError, get_shared_encoder  # noqa: E402
from matching.hybrid import (  # noqa: E402
    FusionConfig,
    HybridEncoderError,
    NormalizationConfig,
    search_hybrid,
)
from matching.image_preprocessing import (  # noqa: E402
    IMAGE_PREPROCESSING_VERSION,
    PreprocessedImageMetadata,
    compute_bytes_sha256,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding  # noqa: E402
from matching.similarity import RecipeCompatibilityError  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _render_pattern(kind: str, fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", (224, 224), (242, 242, 242))
    draw = ImageDraw.Draw(img)
    if kind == "backpack":
        draw.rectangle((48, 36, 176, 188), fill=(30, 30, 35))
        draw.rectangle((70, 76, 154, 156), fill=(180, 40, 40))
    elif kind == "powerbank":
        draw.rectangle((64, 48, 160, 176), fill=(250, 250, 252), outline=(140, 140, 150), width=4)
        for y in (72, 90, 108):
            draw.ellipse((106, y, 118, y + 8), fill=(40, 150, 240))
    else:
        draw.ellipse((44, 44, 180, 180), fill=(30, 120, 200))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class HybridFusionPG16IntegrationTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert_disposable_test_database()
        cls.recipe = ModelRecipe.from_json_file()
        cls.encoder = get_shared_encoder(recipe=cls.recipe, num_threads=2)
        cls.encoder.ensure_loaded()

    def _setup_catalog(self, root: Path):
        mv, _ = register_model_version(self.recipe)
        staff = User.objects.create_user("hml_s", "hmls@example.test", "pw1234")
        admin = User.objects.create_user("hml_a", "hmla@example.test", "pw1234")
        searcher = User.objects.create_user("hml_u", "hmlu@example.test", "pw1234")

        org = Organization.objects.create(
            name="Hybrid ML Org",
            slug=f"hybrid-ml-{os.getpid()}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        loc = org.locations.create(code="ml_desk", name="ML Desk", public_label="Main Desk")
        m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

        staff_b = User.objects.create_user("hml_sb", "hmlsb@example.test", "pw1234")
        admin_b = User.objects.create_user("hml_ab", "hmlab@example.test", "pw1234")
        # Restricted org B must never appear in loc search.
        org_b = Organization.objects.create(
            name="Restricted Org B",
            slug=f"restricted-b-{os.getpid()}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        loc_b = org_b.locations.create(code="b_desk", name="B Desk", public_label="Secret B Desk")
        mb = org_b.memberships.create(user=staff_b, role=OrganizationMembership.Role.STAFF, is_active=True)
        org_b.memberships.create(user=admin_b, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org_b.staff_location_assignments.create(membership=mb, location=loc_b, is_active=True)

        cat_bag = Category.objects.create(code="h_bag", name_en="Bags", name_ml="ബാഗ്", is_active=True)
        cat_elec = Category.objects.create(code="h_elec", name_en="Power Banks", name_ml="പവർ ബാങ്ക്", is_active=True)

        bag_bytes = _render_pattern("backpack", "PNG")
        bag_alt_bytes = _render_pattern("backpack", "JPEG")
        pb_bytes = _render_pattern("powerbank", "PNG")

        # Item 1: 2 approved photos (backpack)
        fi_bag = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=cat_bag.pk,
            custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en="Black backpack with red pocket",
            description_ml="കറുത്ത ലെതർ ബാഗ് ചുവന്ന പോക്കറ്റ്",
        )
        bag_imgs = []
        for b in (bag_bytes, bag_alt_bytes):
            r = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi_bag.pk, source=BytesIO(b))
            p = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=r.pk)
            bag_imgs.append(image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=p.pk, preview_token=p.preview_token))
        rev1 = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=fi_bag.public_id,
            description_en="Black backpack with red pocket",
            description_ml="കറുത്ത ലെതർ ബാഗ് ചുവന്ന പോക്കറ്റ്",
            sensitive=True, reviewed=True,
        )
        publication.publish(actor=admin, organization_id=org.pk, item_id=fi_bag.public_id, revision=rev1.revision, sensitive=True, reviewed=True)

        # Item 2: 1 approved photo (power bank)
        fi_pb = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=cat_elec.pk,
            custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en="White rectangular power bank with blue LED",
            description_ml="വെള്ള പവർ ബാങ്ക്",
        )
        r2 = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi_pb.pk, source=BytesIO(pb_bytes))
        p2 = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=r2.pk)
        img_pb = image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=p2.pk, preview_token=p2.preview_token)
        rev2 = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=fi_pb.public_id,
            description_en="White rectangular power bank with blue LED",
            description_ml="വെള്ള പവർ ബാങ്ക്",
            sensitive=True, reviewed=True,
        )
        publication.publish(actor=admin, organization_id=org.pk, item_id=fi_pb.public_id, revision=rev2.revision, sensitive=True, reviewed=True)

        # Item 3: Photo-exception text-only eligible item (no ItemImage!)
        fi_txt = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=cat_elec.pk,
            custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=1),
            found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=1)).date(),
            description_en="Sensitive metal keyholder special token",
            description_ml="താക്കോൽ",
        )
        rev3 = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=fi_txt.public_id,
            description_en="Sensitive metal keyholder special token",
            description_ml="താക്കോൽ",
            sensitive=True, reviewed=True,
        )
        publication.approve_photo_exception(
            actor=admin, organization_id=org.pk, item_id=fi_txt.public_id,
            revision=rev3.revision, reason="privacy",
        )
        publication.publish(
            actor=admin, organization_id=org.pk, item_id=fi_txt.public_id,
            revision=rev3.revision, sensitive=True, reviewed=True,
        )

        # Item 4 in restricted org B (never eligible from loc search)
        fi_b = inv_services.receive_found_item(
            actor=staff_b, organization_id=org_b.pk, category_id=cat_bag.pk,
            custody_location_id=loc_b.pk, received_at=timezone.now() - timedelta(days=1),
            found_location_id=loc_b.pk, found_on=(timezone.now() - timedelta(days=1)).date(),
            description_en="Black backpack restricted", description_ml="രഹസ്യ ബാഗ്",
        )
        rb = image_services.add_found_image(actor=staff_b, organization_id=org_b.pk, item_id=fi_b.pk, source=BytesIO(bag_bytes))
        pb = image_services.prepare_found_image_preview(actor=staff_b, organization_id=org_b.pk, image_id=rb.pk)
        image_services.approve_found_image(actor=staff_b, organization_id=org_b.pk, image_id=pb.pk, preview_token=pb.preview_token)
        rev_b = publication.request_publication(
            actor=staff_b, organization_id=org_b.pk, item_id=fi_b.public_id,
            description_en="Black backpack restricted", description_ml="രഹസ്യ ബാഗ്",
            sensitive=True, reviewed=True,
        )
        publication.publish(
            actor=admin_b, organization_id=org_b.pk, item_id=fi_b.public_id,
            revision=rev_b.revision, sensitive=True, reviewed=True,
        )

        refresh_embeddings_for_model(mv, num_threads=2)
        return {
            "mv": mv, "staff": staff, "admin": admin, "searcher": searcher,
            "org": org, "loc": loc, "loc_b": loc_b,
            "fi_bag": fi_bag, "bag_imgs": bag_imgs, "fi_pb": fi_pb, "img_pb": img_pb,
            "fi_txt": fi_txt, "fi_b": fi_b, "bag_bytes": bag_bytes, "pb_bytes": pb_bytes,
        }

    def test_real_openclip_multimodal_modes_rrf_missing_signals_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "spool"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-evidence",
            ):
                ctx = self._setup_catalog(troot)
                filt = CandidateFilter(location_ids=[ctx["loc"].public_id])
                searcher = ctx["searcher"]

                # Mode A: Multilingual text queries (en, ml, manglish, mixed) via weighted & RRF
                for qtext in [
                    "black backpack red pocket",
                    "കറുത്ത ലെതർ ബാഗ്",
                    "karutha backpack",
                    "കറുത്ത leather pocket backpack",
                ]:
                    res_w = search_hybrid(
                        searcher, filt, query_text=qtext, mode="text",
                        fusion_config=FusionConfig(strategy="weighted"),
                        temp_root=spool,
                    )
                    self.assertEqual(res_w.status, "ok")
                    self.assertEqual(res_w.matching_mode, "text")
                    self.assertEqual(res_w.ranked[0].item_public_id, ctx["fi_bag"].public_id)
                    self.assertEqual(res_w.suggestions[0].item_public_id, ctx["fi_bag"].public_id)
                    self.assertIsNone(res_w.ranked[0].raw_scores["clip_image_image"])
                    # Ensure distinct item deduplication (2 photos -> 1 entry) & restricted org B excluded
                    pub_ids = [r.item_public_id for r in res_w.ranked]
                    self.assertEqual(len(pub_ids), len(set(pub_ids)))
                    self.assertNotIn(ctx["fi_b"].public_id, pub_ids)
                    self.assertLessEqual(len(res_w.suggestions), 3)
                    self.assertTrue(res_w.suggestions[0].requires_staff_verification)
                    self.assertFalse(res_w.suggestions[0].threshold_calibrated)

                # RRF text mode check
                res_rrf = search_hybrid(
                    searcher, filt, query_text="white rectangular power bank", mode="text",
                    fusion_config=FusionConfig(strategy="rrf", rrf_k=60),
                    temp_root=spool,
                )
                self.assertEqual(res_rrf.fusion_strategy, "rrf")
                self.assertEqual(res_rrf.ranked[0].item_public_id, ctx["fi_pb"].public_id)

                # Photo-exception candidate matches via TF-IDF without unfair promotion under fixed_mode_denominator
                res_exc = search_hybrid(
                    searcher, filt, query_text="Sensitive metal keyholder special token", mode="text",
                    fusion_config=FusionConfig(strategy="weighted", missing_signal_policy="fixed_mode_denominator"),
                    temp_root=spool,
                )
                exc_entry = next(r for r in res_exc.ranked if r.item_public_id == ctx["fi_txt"].public_id)
                self.assertEqual(exc_entry.available_signals, ("tfidf",))
                self.assertEqual(exc_entry.missing_signals, ("clip_text_image",))
                self.assertIsNone(exc_entry.raw_scores["clip_text_image"])

                # Under require_all_active, photo-exception item lacking CLIP is omitted
                res_req = search_hybrid(
                    searcher, filt, query_text="Sensitive metal keyholder special token", mode="text",
                    fusion_config=FusionConfig(strategy="weighted", missing_signal_policy="require_all_active"),
                    temp_root=spool,
                )
                self.assertNotIn(ctx["fi_txt"].public_id, [r.item_public_id for r in res_req.ranked])

                # Mode B: Image-only search (uses pattern JPEG query, excludes photo-exception item, no fabricated text score)
                res_img = search_hybrid(
                    searcher, filt, image_source=ctx["pb_bytes"], mode="image",
                    fusion_config=FusionConfig(strategy="weighted"),
                    temp_root=spool,
                )
                self.assertEqual(res_img.status, "ok")
                self.assertEqual(res_img.ranked[0].item_public_id, ctx["fi_pb"].public_id)
                self.assertIsNone(res_img.ranked[0].raw_scores["tfidf"])
                self.assertIsNone(res_img.ranked[0].raw_scores["clip_text_image"])
                self.assertNotIn(ctx["fi_txt"].public_id, [r.item_public_id for r in res_img.ranked])

                # Mode C: Combined weighted & RRF + exact derivative copy diagnostic + contradictory input check
                ctx["img_pb"].refresh_from_db()
                with ctx["img_pb"].public_derivative.open("rb") as fh:
                    deriv_bytes = fh.read()
                res_comb = search_hybrid(
                    searcher, filt, query_text="white power bank", image_source=deriv_bytes,
                    mode="combined", fusion_config=FusionConfig(strategy="weighted"), temp_root=spool,
                )
                self.assertEqual(res_comb.ranked[0].item_public_id, ctx["fi_pb"].public_id)
                self.assertTrue(res_comb.ranked[0].exact_copy_detected)

                res_conflict = search_hybrid(
                    searcher, filt, query_text="white rectangular power bank", image_source=ctx["bag_bytes"],
                    mode="combined", fusion_config=FusionConfig(strategy="rrf", rrf_k=60), temp_root=spool,
                )
                self.assertEqual(res_conflict.status, "ok")
                self.assertEqual(len(res_conflict.diagnostics.active_signals), 3)

                # Date-range filtering + top_k=1 + deterministic tie-breaking + multi-image aggregation modes
                res_date = search_hybrid(
                    searcher,
                    CandidateFilter(
                        location_ids=[ctx["loc"].public_id],
                        found_from=(timezone.now() - timedelta(days=2)).date(),
                    ),
                    query_text="backpack",
                    mode="text",
                    temp_root=spool,
                )
                # fi_bag and fi_pb were found 3 days ago; only fi_txt (1 day ago) fits found_from >= 2 days ago
                self.assertEqual([r.item_public_id for r in res_date.ranked], [ctx["fi_txt"].public_id])

                res_top1 = search_hybrid(
                    searcher, filt, query_text="black", mode="text", top_k=1, suggestion_limit=1, temp_root=spool
                )
                self.assertEqual(len(res_top1.ranked), 1)
                self.assertEqual(len(res_top1.suggestions), 1)

                res_max_agg = search_hybrid(
                    searcher, filt, image_source=ctx["bag_bytes"], mode="image",
                    fusion_config=FusionConfig(image_aggregation="max"), temp_root=spool,
                )
                res_mean_agg = search_hybrid(
                    searcher, filt, image_source=ctx["bag_bytes"], mode="image",
                    fusion_config=FusionConfig(image_aggregation="mean"), temp_root=spool,
                )
                self.assertGreaterEqual(res_max_agg.ranked[0].final_score, res_mean_agg.ranked[0].final_score)

                # Explicit STALE ItemEmbedding exclusion in image mode
                ItemEmbedding.objects.filter(image=ctx["img_pb"]).update(status=ItemEmbedding.Status.STALE)
                res_stale = search_hybrid(
                    searcher, filt, image_source=ctx["pb_bytes"], mode="image", temp_root=spool,
                )
                self.assertEqual(res_stale.diagnostics.stale_embedding_count, 1)
                self.assertNotIn(ctx["fi_pb"].public_id, [r.item_public_id for r in res_stale.ranked])
                ItemEmbedding.objects.filter(image=ctx["img_pb"]).update(status=ItemEmbedding.Status.READY)

                # Deterministic UUID tie-breaking on identical fused items
                tied_a = inv_services.receive_found_item(
                    actor=ctx["staff"], organization_id=ctx["org"].pk, category_id=ctx["fi_bag"].category_id,
                    custody_location_id=ctx["loc"].pk, received_at=timezone.now() - timedelta(days=1),
                    found_location_id=ctx["loc"].pk, found_on=(timezone.now() - timedelta(days=1)).date(),
                    description_en="Tied identical ceramic mug", description_ml="കപ്പ്",
                )
                tied_b = inv_services.receive_found_item(
                    actor=ctx["staff"], organization_id=ctx["org"].pk, category_id=ctx["fi_bag"].category_id,
                    custody_location_id=ctx["loc"].pk, received_at=timezone.now() - timedelta(days=1),
                    found_location_id=ctx["loc"].pk, found_on=(timezone.now() - timedelta(days=1)).date(),
                    description_en="Tied identical ceramic mug", description_ml="കപ്പ്",
                )
                for tied_fi in (tied_a, tied_b):
                    rt = image_services.add_found_image(actor=ctx["staff"], organization_id=ctx["org"].pk, item_id=tied_fi.pk, source=BytesIO(ctx["bag_bytes"]))
                    pt = image_services.prepare_found_image_preview(actor=ctx["staff"], organization_id=ctx["org"].pk, image_id=rt.pk)
                    image_services.approve_found_image(actor=ctx["staff"], organization_id=ctx["org"].pk, image_id=pt.pk, preview_token=pt.preview_token)
                    rvt = publication.request_publication(actor=ctx["staff"], organization_id=ctx["org"].pk, item_id=tied_fi.public_id, description_en="Tied identical ceramic mug", description_ml="കപ്പ്", sensitive=True, reviewed=True)
                    publication.publish(actor=ctx["admin"], organization_id=ctx["org"].pk, item_id=tied_fi.public_id, revision=rvt.revision, sensitive=True, reviewed=True)
                refresh_embeddings_for_model(ctx["mv"], num_threads=2)
                res_tie = search_hybrid(
                    searcher, filt, query_text="Tied identical ceramic mug", image_source=ctx["bag_bytes"],
                    mode="combined", top_k=2, temp_root=spool,
                )
                expected_tie_order = sorted([str(tied_a.public_id), str(tied_b.public_id)])
                self.assertEqual([str(r.item_public_id) for r in res_tie.ranked], expected_tie_order)

                # Zero query persistence & clean temp spool
                self.assertEqual(ItemImage.objects.count(), 6)
                self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
                self.assertTrue(res_comb.diagnostics.temp_cleanup_verified)
                self.assertEqual(list(spool.iterdir()), [])

    def test_tamper_recomputation_concurrent_revocation_graceful_degradation_and_concurrency(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "spool"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-evidence",
            ):
                ctx = self._setup_catalog(troot)
                filt = CandidateFilter(location_ids=[ctx["loc"].public_id])
                searcher = ctx["searcher"]

                # Partial photo tamper mid-search: drop 1st bag photo during encode -> survive with 1 remaining valid photo!
                bag_img_0 = ctx["bag_imgs"][0]
                bag_img_0.refresh_from_db()
                real_encode_img = self.encoder.encode_image

                tampered = False

                def tamper_one_bag_photo_then_encode(tmp_path: Path):
                    nonlocal tampered
                    out = real_encode_img(tmp_path, allowed_root=tmp_path.parent)
                    if not tampered:
                        tampered = True
                        bag_img_0.public_derivative.storage.delete(bag_img_0.public_derivative.name)
                        bag_img_0.public_derivative.storage.save(
                            bag_img_0.public_derivative.name, ContentFile(b"tampered-bytes")
                        )
                    return out

                res_partial = search_hybrid(
                    searcher,
                    filt,
                    query_text="black backpack",
                    image_source=ctx["bag_bytes"],
                    mode="combined",
                    fusion_config=FusionConfig(image_aggregation="mean"),
                    image_encode_fn=tamper_one_bag_photo_then_encode,
                    temp_root=spool,
                )
                bag_entry = next(r for r in res_partial.ranked if r.item_public_id == ctx["fi_bag"].public_id)
                self.assertEqual(bag_entry.contributing_image_count, 1)

                # Concurrent preview revocation during inference excludes affected candidate via revalidate_candidates()
                def revoke_pb_during_encode(tmp_path: Path):
                    image_services.revoke_found_image(actor=ctx["staff"], organization_id=ctx["org"].pk, image_id=ctx["img_pb"].pk)
                    return real_encode_img(tmp_path, allowed_root=tmp_path.parent)

                res_revoked = search_hybrid(
                    searcher,
                    filt,
                    query_text="white power bank",
                    image_source=ctx["pb_bytes"],
                    mode="combined",
                    image_encode_fn=revoke_pb_during_encode,
                    temp_root=spool,
                )
                self.assertNotIn(ctx["fi_pb"].public_id, [r.item_public_id for r in res_revoked.ranked])

                # Negative cosine -0.8 & wrong-recipe rejection
                bad_vec = np.zeros((512,), dtype=np.float32)
                bad_vec[0] = 1.0
                wrong_enc = EncodedImageEmbedding(
                    vector=bad_vec,
                    metadata=PreprocessedImageMetadata(
                        input_digest=compute_bytes_sha256(ctx["bag_bytes"]),
                        image_format="PNG", original_width=224, original_height=224,
                        oriented_width=224, oriented_height=224, source_mode="RGB",
                        had_alpha=False, had_exif_or_metadata=False,
                        preprocessing_version=IMAGE_PREPROCESSING_VERSION,
                    ),
                    recipe_version="4.8.0",
                    recipe_code="wrong-recipe",
                    model_name="other",
                    model_revision="0",
                    preprocessing_ms=1.0, encoding_ms=1.0,
                )
                with self.assertRaises((RecipeCompatibilityError, ModelRecipeError)):
                    search_hybrid(
                        searcher, filt, image_source=ctx["bag_bytes"], mode="image",
                        image_encode_fn=lambda _p: wrong_enc, temp_root=spool,
                    )
                with self.assertRaises(ModelRecipeError):
                    search_hybrid(
                        searcher, filt, image_source=ctx["bag_bytes"], mode="image",
                        recipe_code="wrong-code", temp_root=spool,
                    )
                self.assertEqual(list(spool.iterdir()), [])

                # Graceful encoder failure in text mode with degrade_to_lexical vs error
                def explode_text(_q, _alt):
                    raise RuntimeError("Simulated CLIP OOM")

                res_deg = search_hybrid(
                    searcher, filt, query_text="black backpack", mode="text",
                    fusion_config=FusionConfig(encoder_failure_policy="degrade_to_lexical"),
                    text_encode_fn=explode_text, temp_root=spool,
                )
                self.assertEqual(res_deg.status, "degraded_lexical_only")
                self.assertTrue(res_deg.diagnostics.degraded_lexical_only)
                self.assertEqual(res_deg.ranked[0].item_public_id, ctx["fi_bag"].public_id)

                with self.assertRaises(HybridEncoderError):
                    search_hybrid(
                        searcher, filt, query_text="black backpack", mode="text",
                        fusion_config=FusionConfig(encoder_failure_policy="error"),
                        text_encode_fn=explode_text, temp_root=spool,
                    )

                # Concurrent image/combined queries leave zero leaked temp dirs
                def _worker(_idx: int):
                    return search_hybrid(
                        searcher, filt, query_text="black backpack",
                        image_source=ctx["bag_bytes"], mode="combined", temp_root=spool,
                    )

                with ThreadPoolExecutor(max_workers=3) as pool:
                    outs = list(pool.map(_worker, range(3)))
                self.assertTrue(all(o.status == "ok" and o.diagnostics.temp_cleanup_verified for o in outs))
                self.assertEqual(list(spool.iterdir()), [])


class Phase412AuditAndBenchmarkSafetyTests(unittest.TestCase):
    def test_permission_audit_never_treats_denied_quarantined_or_unreviewed_as_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifests = root / "manifests"
            manifests.mkdir(parents=True)
            img_rows = [
                ("img-app", "itm-1", "gallery", "staged", "approved", "yes", "active"),
                ("img-pend", "itm-1", "independent_query", "staged", "pending", "pending", "active"),
                ("img-deny", "itm-1", "gallery", "staged", "denied", "yes", "active"),
                ("img-quar", "itm-1", "gallery", "staged", "approved", "no", "quarantined"),
                ("img-unrev", "itm-1", "gallery", "staged", "approved", "yes", "active"),
                ("img-bad", "itm-1", "gallery", "staged", "rejected", "yes", "active"),
            ]
            with (manifests / "images.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=IMAGE_FIELDS)
                w.writeheader()
                for iid, itm, role, stype, lstat, prev, qstat in img_rows:
                    row = {k: "" for k in IMAGE_FIELDS}
                    row.update({
                        "image_id": iid, "item_id": itm, "role": role,
                        "source_type": stype, "license_status": lstat,
                        "privacy_reviewed": prev, "rights_status": lstat,
                        "quarantine_status": qstat, "partition": "calibration",
                    })
                    w.writerow(row)

            chk_rows = [
                ("itm-1", "img-app", "yes", "yes", "yes", "n/a", "approved"),
                ("itm-1", "img-pend", "pending", "pending", "pending", "pending", "pending"),
                ("itm-1", "img-deny", "yes", "no", "yes", "n/a", "denied"),
                ("itm-1", "img-quar", "yes", "no", "yes", "n/a", "quarantined"),
                ("itm-1", "img-unrev", "unreviewed", "yes", "yes", "n/a", "approved"),
                ("itm-1", "img-bad", "yes", "yes", "yes", "n/a", "approved"),
            ]
            with (manifests / "owner_review_checklist.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=CHECKLIST_FIELDS)
                w.writeheader()
                for itm, iid, own, priv, pii, ind, rstat in chk_rows:
                    w.writerow({
                        "item_id": itm, "image_id": iid, "category": "wallets",
                        "proposed_role": "independent_query" if iid == "img-pend" else "gallery",
                        "relative_path": f"{iid}.png", "ownership_confirmed": own,
                        "privacy_reviewed": priv, "no_pii_or_banking_confirmed": pii,
                        "independent_capture_confirmed": ind, "rights_status": rstat,
                        "reviewer_notes": "",
                    })

            audit = audit_personal_dataset_permissions(root)
            self.assertEqual(audit["approved_count"], 1)
            self.assertEqual(audit["pending_count"], 1)
            self.assertEqual(audit["denied_count"], 1)
            self.assertEqual(audit["quarantined_count"], 1)
            self.assertEqual(audit["unreviewed_count"], 1)
            self.assertEqual(audit["invalid_or_excluded_count"], 1)
            self.assertEqual(audit["approved_image_ids"], ["img-app"])

        # Real repo dataset audit reflects owner-approved personal photos (held-out isolated)
        real_audit = audit_personal_dataset_permissions(PROJECT_ROOT / "dataset" / "v01")
        self.assertEqual(real_audit["approved_count"], 24)
        self.assertEqual(real_audit["pending_count"], 0)
        self.assertEqual(real_audit["calibration_personal_photos"], 15)
        self.assertEqual(real_audit["heldout_personal_photos"], 9)

    def test_benchmark_db_safety_guard_rejects_dev_and_prod_and_verifies_disposable(self):
        # Current disposable environment must pass live DB identity verification
        ident = assert_disposable_test_database()
        self.assertEqual(ident["database"], "matchmaker_test")
        self.assertEqual(ident["user"], "matchmaker_test")

        for env_patch in [
            {"POSTGRES_PORT": "55432"},
            {"POSTGRES_DB": "matchmaker"},
            {"POSTGRES_USER": "postgres"},
            {"POSTGRES_DB": "production_db"},
        ]:
            with patch.dict(os.environ, env_patch):
                with self.assertRaises(RuntimeError):
                    assert_disposable_test_database()

    def test_hybrid_notebook_structure_and_clean_outputs(self):
        nb_path = PROJECT_ROOT / "experiments" / "notebooks" / "10_hybrid_combined_matching.ipynb"
        if not nb_path.exists():
            self.skipTest("Notebook 10 not yet written")
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb["metadata"]["kernelspec"]["name"], "lost-found-matchmaker-ai")
        for cell in nb["cells"]:
            if cell["cell_type"] == "code":
                self.assertEqual(cell.get("outputs", []), [])
                self.assertIsNone(cell.get("execution_count"))
