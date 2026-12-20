"""Automated Phase 4.11 unit & PostgreSQL 16 integration tests for similarity & text-to-image retrieval.

Run using `.venv-ai` against disposable PostgreSQL 16:
    .venv-ai/bin/python -m unittest experiments/test_text_image_ml.py -v
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-ml-test-secret-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

if os.environ.get("POSTGRES_PORT") == "55432":
    raise RuntimeError("Refusing to run automated ML/DB tests against local dev PostgreSQL 55432!")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.test import TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from audit.models import AuditLog  # noqa: E402
from inventory import image_services, lost_reports, publication, services as inv_services  # noqa: E402
from inventory.models import Category  # noqa: E402
from inventory.test_item_images import picture  # noqa: E402
from matching.candidates import CandidateFilter, InvalidCandidateScopeError  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import (  # noqa: E402
    ArtifactVerificationError,
    EncodedTextEmbeddings,
    ModelRecipe,
    ModelRecipeError,
    clear_shared_encoders,
    get_shared_encoder,
)
from matching.models import EmbeddingModelVersion, ItemEmbedding  # noqa: E402
from matching.similarity import (  # noqa: E402
    RecipeCompatibilityError,
    RecipeIdentity,
    VectorValidationError,
    assert_recipes_compatible,
    cosine_similarity_matrix,
    cosine_similarity_pair,
    cosine_similarity_vector_vs_matrix,
    pool_query_variant_scores,
)
from matching.text_image import (  # noqa: E402
    InvalidTextImageQueryError,
    search_text_to_image,
)
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREP_VERSION  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _unit_vec(vals: list[float]) -> np.ndarray:
    arr = np.asarray(vals, dtype=np.float32)
    return arr / np.float32(np.linalg.norm(arr))


def _basis(dim: int, idx: int) -> np.ndarray:
    v = np.zeros((dim,), dtype=np.float32)
    v[idx % dim] = 1.0
    return v


class CosineSimilarityMathTests(unittest.TestCase):
    def test_exact_identities_manual_096_and_negative_preservation(self):
        # Manual formula check: A=[3,4], B=[4,3] -> 24 / 25 = 0.96
        a = _unit_vec([3.0, 4.0])
        b = _unit_vec([4.0, 3.0])
        self.assertAlmostEqual(cosine_similarity_pair(a, b, expected_dimensions=2), 0.96, places=6)

        # Identical = 1.0, Opposite = -1.0, Orthogonal = 0.0
        self.assertAlmostEqual(cosine_similarity_pair(a, a, expected_dimensions=2), 1.0, places=6)
        self.assertAlmostEqual(cosine_similarity_pair(a, -a, expected_dimensions=2), -1.0, places=6)
        ortho = _unit_vec([-4.0, 3.0])
        self.assertAlmostEqual(cosine_similarity_pair(a, ortho, expected_dimensions=2), 0.0, places=6)

        # Batched vs single parity and empty gallery
        gallery = np.stack([b, -a, ortho], axis=0)
        v_scores = cosine_similarity_vector_vs_matrix(a, gallery, expected_dimensions=2)
        m_scores = cosine_similarity_matrix(np.stack([a, -a], axis=0), gallery, expected_dimensions=2)
        self.assertEqual(v_scores.shape, (3,))
        self.assertEqual(m_scores.shape, (2, 3))
        self.assertAlmostEqual(float(v_scores[0]), 0.96, places=6)
        self.assertAlmostEqual(float(v_scores[1]), -1.0, places=6)
        np.testing.assert_allclose(m_scores[0], v_scores, atol=1e-6)
        self.assertAlmostEqual(float(m_scores[1, 1]), 1.0, places=6)

        empty_gallery = np.zeros((0, 2), dtype=np.float32)
        self.assertEqual(cosine_similarity_vector_vs_matrix(a, empty_gallery, expected_dimensions=2).shape, (0,))
        self.assertEqual(cosine_similarity_matrix(np.stack([a], axis=0), empty_gallery).shape, (1, 0))

    def test_validation_rejects_zero_nan_inf_wrong_dims_bad_norms_and_mismatched_recipes(self):
        with self.assertRaises(VectorValidationError):
            cosine_similarity_pair(np.zeros((4,), dtype=np.float32), _basis(4, 0))
        with self.assertRaises(VectorValidationError):
            cosine_similarity_pair(np.array([float("nan"), 1.0], dtype=np.float32), _basis(2, 0))
        with self.assertRaises(VectorValidationError):
            cosine_similarity_pair(np.array([float("inf"), 0.0], dtype=np.float32), _basis(2, 0))
        with self.assertRaises(VectorValidationError):
            cosine_similarity_pair(_basis(4, 0), _basis(5, 0))
        with self.assertRaises(VectorValidationError):
            cosine_similarity_pair(np.array([2.0, 0.0], dtype=np.float32), _basis(2, 0))
        with self.assertRaises(VectorValidationError):
            cosine_similarity_matrix(_basis(4, 0), np.stack([_basis(4, 0)], axis=0))  # 1-D passed as 2-D

        # Equal dimension (512) MUST still reject different model recipes!
        r1 = RecipeIdentity(code="clip-v1", model_name="laion/CLIP", model_revision="rev1", dimensions=512)
        r2 = RecipeIdentity(code="siglip-v1", model_name="google/siglip", model_revision="rev2", dimensions=512)
        with self.assertRaises(RecipeCompatibilityError):
            assert_recipes_compatible(r1, r2)

        # Pooling over variants preserves winning variant index & handles empty gallery
        pooled, idxs, labels = pool_query_variant_scores(
            np.array([[-0.5, 0.2], [0.8, -0.3]], dtype=np.float32),
            variant_labels=("orig", "alt"),
        )
        np.testing.assert_allclose(pooled, np.array([0.8, 0.2], dtype=np.float32), atol=1e-6)
        self.assertEqual(idxs, (1, 0))
        self.assertEqual(labels, ("alt", "orig"))


class TextToImagePostgreSQLIntegrationTests(TransactionTestCase):
    @classmethod
    def tearDownClass(cls):
        clear_shared_encoders()
        super().tearDownClass()

    def _setup_tenant_and_inventory(self, media_tmp: Path):
        self.staff = User.objects.create_user(f"s_{uuid4().hex[:6]}", f"s_{uuid4().hex[:6]}@example.test", "pw1234")
        self.admin = User.objects.create_user(f"a_{uuid4().hex[:6]}", f"a_{uuid4().hex[:6]}@example.test", "pw1234")
        self.owner = User.objects.create_user(f"o_{uuid4().hex[:6]}", f"o_{uuid4().hex[:6]}@example.test", "pw1234")
        self.other = User.objects.create_user(f"x_{uuid4().hex[:6]}", f"x_{uuid4().hex[:6]}@example.test", "pw1234")

        self.org1 = Organization.objects.create(
            name="Campus A", slug=f"org-a-{uuid4().hex[:6]}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        self.org2 = Organization.objects.create(
            name="Campus B", slug=f"org-b-{uuid4().hex[:6]}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        self.loc1 = self.org1.locations.create(code="desk_a", name="Main Desk", public_label="Campus Help Desk")
        self.loc2 = self.org2.locations.create(code="desk_b", name="North Desk", public_label="North Help Desk")
        m1 = self.org1.memberships.create(user=self.staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        self.org1.memberships.create(user=self.admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        self.org1.staff_location_assignments.create(membership=m1, location=self.loc1, is_active=True)

        self.staff2 = User.objects.create_user(f"s2_{uuid4().hex[:6]}", f"s2_{uuid4().hex[:6]}@example.test", "pw1234")
        self.admin2 = User.objects.create_user(f"a2_{uuid4().hex[:6]}", f"a2_{uuid4().hex[:6]}@example.test", "pw1234")
        m2 = self.org2.memberships.create(user=self.staff2, role=OrganizationMembership.Role.STAFF, is_active=True)
        self.org2.memberships.create(user=self.admin2, role=OrganizationMembership.Role.ADMIN, is_active=True)
        self.org2.staff_location_assignments.create(membership=m2, location=self.loc2, is_active=True)

        self.cat_wallet = Category.objects.create(code=f"wal_{uuid4().hex[:6]}", name_en="Wallet", name_ml="വാലറ്റ്", is_active=True)
        self.cat_book = Category.objects.create(code=f"bk_{uuid4().hex[:6]}", name_en="Book", name_ml="പുസ്തകം", is_active=True)
        self.mv, _ = register_model_version()

    def _publish_item(self, *, org, loc, staff, admin, cat, img_bytes_list, desc_en, desc_ml, found_days_ago=3):
        item = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=cat.pk,
            custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=1),
            found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=found_days_ago)).date(),
            description_en=desc_en,
            description_ml=desc_ml,
        )
        imgs = []
        for idx, raw_bytes in enumerate(img_bytes_list):
            raw = image_services.add_found_image(
                actor=staff, organization_id=org.pk, item_id=item.pk, source=BytesIO(raw_bytes), position=idx
            )
            prep = image_services.prepare_found_image_preview(
                actor=staff, organization_id=org.pk, image_id=raw.pk
            )
            approved = image_services.approve_found_image(
                actor=staff, organization_id=org.pk, image_id=prep.pk, preview_token=prep.preview_token
            )
            imgs.append(approved)

        rev = publication.request_publication(
            actor=staff,
            organization_id=org.pk,
            item_id=item.public_id,
            description_en=desc_en,
            description_ml=desc_ml,
            sensitive=True,
            reviewed=True,
        )
        publication.publish(
            actor=admin,
            organization_id=org.pk,
            item_id=item.public_id,
            revision=rev.revision,
            sensitive=True,
            reviewed=True,
        )
        item.refresh_from_db()
        return item, imgs

    def test_real_openclip_multilingual_pg16_retrieval_aggregation_and_privacy_isolation(self):
        wallet_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/wallets/ext-0010.jpg").read_bytes()
        book_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/books/ext-0020.jpg").read_bytes()
        watch_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/watches/ext-0019.jpg").read_bytes()

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=root / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=root / "claim-evidence",
            ):
                self._setup_tenant_and_inventory(root)

                # Item 1 in org1 has TWO approved images (wallet + close view) -> must return ONLY ONE item slot!
                item_wallet, imgs_wallet = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff, admin=self.admin, cat=self.cat_wallet,
                    img_bytes_list=[book_bytes, wallet_bytes],
                    desc_en="Brown leather bifold wallet", desc_ml="തവിട്ട് ലെതർ വാലറ്റ്", found_days_ago=3,
                )
                # Item 2 in org2 -> cross-organization public catalog lookup
                item_book, imgs_book = self._publish_item(
                    org=self.org2, loc=self.loc2, staff=self.staff2, admin=self.admin2, cat=self.cat_book,
                    img_bytes_list=[book_bytes],
                    desc_en="Light green paperback book", desc_ml="ഇളം പച്ച പുസ്തകം", found_days_ago=10,
                )
                # Quarantined / unapproved watch on org1 held item -> MUST NOT be embedded or scored!
                held_watch = inv_services.receive_found_item(
                    actor=self.staff, organization_id=self.org1.pk, category_id=self.cat_wallet.pk,
                    custody_location_id=self.loc1.pk, received_at=timezone.now() - timedelta(days=1),
                    found_location_id=self.loc1.pk, description_en="Held watch",
                )
                held_raw = image_services.add_found_image(
                    actor=self.staff, organization_id=self.org1.pk, item_id=held_watch.pk, source=BytesIO(watch_bytes)
                )
                image_services.prepare_found_image_preview(actor=self.staff, organization_id=self.org1.pk, image_id=held_raw.pk)

                # Private owner lost report with private photo -> MUST NEVER be persisted in ItemEmbedding!
                report = lost_reports.create_lost_report(
                    actor=self.owner, category_id=self.cat_wallet.pk,
                    description_en="Lost brown wallet",
                )
                lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.loc1.pk)
                lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.loc2.pk)
                report = lost_reports.open_lost_report(actor=self.owner, report_id=report.pk)
                owner_img = image_services.add_lost_image(actor=self.owner, report_id=report.pk, source=BytesIO(wallet_bytes))

                # Populate PG16 embeddings using real pinned OpenCLIP
                summary = refresh_embeddings_for_model(self.mv)
                self.assertEqual(summary.encoded_ready_count, 3)
                self.assertEqual(ItemEmbedding.objects.count(), 3)
                self.assertFalse(ItemEmbedding.objects.filter(image__in=[held_raw, owner_img]).exists())
                audit_before = AuditLog.objects.count()

                # Verify real OpenCLIP across English, Malayalam, Manglish, Mixed, and long/truncated text!
                for lang_query in (
                    "brown leather folded wallet",
                    "തവിട്ട് ലെതർ വാലറ്റ്",
                    "thavittu leather wallet",
                    "തവിട്ട് OnePlus leather wallet",
                    "brown leather folded wallet " + ("detail " * 80),  # > 77 BPE tokens
                ):
                    with self.subTest(query=lang_query[:30]):
                        res = search_text_to_image(
                            self.owner,
                            lang_query,
                            CandidateFilter(),
                            report_id=report.public_id,
                            num_threads=2,
                        )
                        self.assertEqual(res.status, "ok")
                        self.assertEqual(res.scored_item_count, 2)
                        # Distinct items only (never 3 results for 3 photos)!
                        self.assertEqual(len({r.item_public_id for r in res.ranked}), 2)
                        # Cross-org wallet item ranks top-1 against green book across all 4 language styles!
                        self.assertEqual(res.ranked[0].item_public_id, item_wallet.public_id)
                        self.assertEqual(res.ranked[0].matched_image_count, 2)
                        # Winning photo for wallet query is imgs_wallet[1] (the wallet shot, not book shot)
                        self.assertEqual(res.ranked[0].winning_image_public_id, imgs_wallet[1].public_id)
                        self.assertNotIn("item-images", str(res))
                        self.assertNotIn(str(root), str(res))

                # Date & single-location scoping excludes out-of-range org2 book cleanly!
                scoped_res = search_text_to_image(
                    self.owner,
                    "brown leather wallet",
                    CandidateFilter(
                        location_ids=[self.loc1.public_id],
                        found_from=(timezone.now() - timedelta(days=5)).date(),
                    ),
                    num_threads=2,
                )
                self.assertEqual([r.item_public_id for r in scoped_res.ranked], [item_wallet.public_id])

                # Multi-image max vs mean aggregation preserves distinct item & tracks count cleanly
                res_mean = search_text_to_image(
                    self.owner,
                    "brown leather wallet",
                    CandidateFilter(location_ids=[self.loc1.public_id]),
                    image_aggregation="mean",
                    num_threads=2,
                )
                self.assertLess(res_mean.ranked[0].score, scoped_res.ranked[0].score)

                # Silent checksum mutation excludes compromised candidate cleanly without serving stale vector!
                imgs_book[0].public_derivative.storage.delete(imgs_book[0].public_derivative.name)
                imgs_book[0].public_derivative.storage.save(
                    imgs_book[0].public_derivative.name, ContentFile(watch_bytes)
                )
                res_after_tamper = search_text_to_image(
                    self.owner,
                    "green book",
                    CandidateFilter(location_ids=[self.loc1.public_id, self.loc2.public_id]),
                    num_threads=2,
                )
                self.assertEqual([r.item_public_id for r in res_after_tamper.ranked], [item_wallet.public_id])
                self.assertEqual(res_after_tamper.diagnostics.stale_checksum_count, 1)

                # Verify zero query text or query embeddings persisted
                self.assertEqual(ItemEmbedding.objects.count(), 3)
                self.assertEqual(AuditLog.objects.count(), audit_before)

    def test_concurrent_unpublish_revocation_org_deactivation_and_failure_modes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=root / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=root / "claim-evidence",
            ):
                self._setup_tenant_and_inventory(root)
                img_bytes = picture(color=(30, 80, 200))
                item1, imgs1 = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff, admin=self.admin, cat=self.cat_book,
                    img_bytes_list=[img_bytes], desc_en="Blue notebook", desc_ml="നീല നോട്ട്ബുക്ക്",
                )
                refresh_embeddings_for_model(self.mv, encode_fn=lambda b: _basis(512, 0).tolist())

                # Concurrent preview revocation DURING text encoding excludes candidate at revalidation!
                def revoking_encoder(q, use_alt):
                    image_services.revoke_found_image(actor=self.staff, organization_id=self.org1.pk, image_id=imgs1[0].pk)
                    return EncodedTextEmbeddings(
                        primary_vector=_basis(512, 0),
                        variant_vectors=np.stack([_basis(512, 0)], axis=0),
                        variant_count=1,
                        was_truncated=(False,),
                        recipe_version="4.8.0",
                        recipe_code=self.mv.code,
                        model_name=self.mv.model_name,
                        model_revision=self.mv.model_revision,
                        text_preprocessing_version=TEXT_PREP_VERSION,
                        encoding_ms=1.0,
                        encoded_variants=(q,),
                    )

                res_revoked = search_text_to_image(
                    self.owner,
                    "blue notebook",
                    CandidateFilter(location_ids=[self.loc1.public_id]),
                    text_encode_fn=revoking_encoder,
                )
                self.assertEqual(res_revoked.status, "no_image_signals")
                self.assertEqual(res_revoked.ranked, ())
                self.assertEqual(res_revoked.diagnostics.excluded_during_revalidation_count, 1)

                # Deterministic UUID tie-break when two distinct items have identical embeddings & scores
                item_a, _ = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff, admin=self.admin, cat=self.cat_book,
                    img_bytes_list=[img_bytes], desc_en="Tie notebook first", desc_ml="നോട്ട്ബുക്ക്",
                )
                item_b, _ = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff, admin=self.admin, cat=self.cat_book,
                    img_bytes_list=[img_bytes], desc_en="Tie notebook second", desc_ml="നോട്ട്ബുക്ക്",
                )
                refresh_embeddings_for_model(self.mv, encode_fn=lambda b: _basis(512, 0).tolist())

                def fixed_encoder(q, use_alt):
                    return EncodedTextEmbeddings(
                        primary_vector=_basis(512, 0),
                        variant_vectors=np.stack([_basis(512, 0)], axis=0),
                        variant_count=1,
                        was_truncated=(False,),
                        recipe_version="4.8.0",
                        recipe_code=self.mv.code,
                        model_name=self.mv.model_name,
                        model_revision=self.mv.model_revision,
                        text_preprocessing_version=TEXT_PREP_VERSION,
                        encoding_ms=1.0,
                        encoded_variants=(q,),
                    )

                res_tie = search_text_to_image(
                    self.owner, "notebook", CandidateFilter(location_ids=[self.loc1.public_id]), text_encode_fn=fixed_encoder
                )
                expected_order = sorted([str(item_a.public_id), str(item_b.public_id)])
                self.assertEqual([str(r.item_public_id) for r in res_tie.ranked], expected_order)

                # Org catalog deactivation excludes all org1 candidates immediately
                self.org1.public_catalog_enabled = False
                self.org1.save(update_fields=["public_catalog_enabled"])
                with self.assertRaises(InvalidCandidateScopeError):
                    search_text_to_image(
                        self.owner, "notebook", CandidateFilter(location_ids=[self.loc1.public_id]), text_encode_fn=fixed_encoder
                    )
                self.org1.public_catalog_enabled = True
                self.org1.save(update_fields=["public_catalog_enabled"])

                # Missing local model directory fails explicitly (never fabricated no-match)
                bad_recipe = replace(ModelRecipe.from_json_file(), artifact_dir="models/nonexistent_dir_check")
                # Must fail with ModelRecipeError or ArtifactVerificationError cleanly
                with self.assertRaises((ArtifactVerificationError, ModelRecipeError)):
                    enc_bad = get_shared_encoder(recipe=bad_recipe)
                    try:
                        enc_bad.encode_text("notebook")
                    finally:
                        clear_shared_encoders()

                # Empty/invalid query fails explicitly
                with self.assertRaises(InvalidTextImageQueryError):
                    search_text_to_image(self.owner, "   ", CandidateFilter(location_ids=[self.loc1.public_id]))
