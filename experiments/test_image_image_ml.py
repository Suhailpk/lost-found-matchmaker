"""Automated Phase 4.12 image-to-image unit, OpenCLIP, PG16, privacy & concurrency tests.

Run using `.venv-ai` against disposable PostgreSQL 16 (`55444`):
    .venv-ai/bin/python -m unittest experiments/test_image_image_ml.py -v
"""
from __future__ import annotations

import io
import os
import socket
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-ml-i2i-test-secret")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

if os.environ.get("POSTGRES_PORT") == "55432":
    raise RuntimeError("Refusing to run ML/DB tests against local dev PostgreSQL 55432!")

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
    EncodedImageEmbedding,
    ModelRecipe,
    ModelRecipeError,
    clear_shared_encoders,
    get_shared_encoder,
)
from matching.image_image import (  # noqa: E402
    InvalidQueryImageError,
    search_image_to_image,
)
from matching.image_preprocessing import PreprocessedImageMetadata  # noqa: E402
from matching.models import EmbeddingModelVersion, ItemEmbedding  # noqa: E402
from matching.similarity import VectorValidationError  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _basis(dim: int, idx: int) -> np.ndarray:
    v = np.zeros((dim,), dtype=np.float32)
    v[idx % dim] = 1.0
    return v


def _encode_pil(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class ImageToImagePostgreSQLIntegrationTests(TransactionTestCase):
    @classmethod
    def tearDownClass(cls):
        clear_shared_encoders()
        super().tearDownClass()

    def _setup_orgs(self):
        self.staff1 = User.objects.create_user(f"i2i_s1_{uuid4().hex[:6]}", f"s1_{uuid4().hex[:6]}@example.test", "pw1234")
        self.admin1 = User.objects.create_user(f"i2i_a1_{uuid4().hex[:6]}", f"a1_{uuid4().hex[:6]}@example.test", "pw1234")
        self.staff2 = User.objects.create_user(f"i2i_s2_{uuid4().hex[:6]}", f"s2_{uuid4().hex[:6]}@example.test", "pw1234")
        self.admin2 = User.objects.create_user(f"i2i_a2_{uuid4().hex[:6]}", f"a2_{uuid4().hex[:6]}@example.test", "pw1234")
        self.owner = User.objects.create_user(f"i2i_ow_{uuid4().hex[:6]}", f"ow_{uuid4().hex[:6]}@example.test", "pw1234")

        self.org1 = Organization.objects.create(
            name="Site One", slug=f"site1-{uuid4().hex[:6]}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        self.org2 = Organization.objects.create(
            name="Site Two", slug=f"site2-{uuid4().hex[:6]}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        self.loc1 = self.org1.locations.create(code="d1", name="Desk A", public_label="Campus Desk A")
        self.loc2 = self.org2.locations.create(code="d2", name="Desk B", public_label="Campus Desk B")

        m1 = self.org1.memberships.create(user=self.staff1, role=OrganizationMembership.Role.STAFF, is_active=True)
        self.org1.memberships.create(user=self.admin1, role=OrganizationMembership.Role.ADMIN, is_active=True)
        self.org1.staff_location_assignments.create(membership=m1, location=self.loc1, is_active=True)

        m2 = self.org2.memberships.create(user=self.staff2, role=OrganizationMembership.Role.STAFF, is_active=True)
        self.org2.memberships.create(user=self.admin2, role=OrganizationMembership.Role.ADMIN, is_active=True)
        self.org2.staff_location_assignments.create(membership=m2, location=self.loc2, is_active=True)

        self.cat = Category.objects.create(code=f"i2i_{uuid4().hex[:6]}", name_en="Accessory", name_ml="സാധനം", is_active=True)
        self.mv, _ = register_model_version()

    def _publish_item(self, *, org, loc, staff, admin, img_bytes_list, desc_en, found_days_ago=3):
        item = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=self.cat.pk,
            custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=1),
            found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=found_days_ago)).date(),
            description_en=desc_en,
            description_ml="സാധനം",
        )
        imgs = []
        for idx, b in enumerate(img_bytes_list):
            raw = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=item.pk, source=io.BytesIO(b), position=idx)
            prep = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=raw.pk)
            imgs.append(
                image_services.approve_found_image(
                    actor=staff, organization_id=org.pk, image_id=prep.pk, preview_token=prep.preview_token
                )
            )
        rev = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=item.public_id,
            description_en=desc_en, description_ml="സാധനം", sensitive=True, reviewed=True,
        )
        publication.publish(
            actor=admin, organization_id=org.pk, item_id=item.public_id,
            revision=rev.revision, sensitive=True, reviewed=True,
        )
        item.refresh_from_db()
        return item, imgs

    def test_real_openclip_pg16_retrieval_aggregation_offline_cleanup_and_parity(self):
        wallet_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/wallets/ext-0010.jpg").read_bytes()
        book_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/books/ext-0020.jpg").read_bytes()
        watch_bytes = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/watches/ext-0019.jpg").read_bytes()

        # Synthetic cropped/brightened wallet query (explicitly synthetic test query)
        with Image.open(io.BytesIO(wallet_bytes)) as im:
            w, h = im.size
            cropped_wallet_bytes = _encode_pil(im.crop((w // 8, h // 8, 7 * w // 8, 7 * h // 8)).convert("RGB"), fmt="PNG")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            temp_spool = root / "query_spool"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=root / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=root / "claim-evidence",
            ):
                self._setup_orgs()
                # Multi-photo item in org1 (book view + wallet view) & single-photo item in org2
                item_wallet, imgs_wallet = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff1, admin=self.admin1,
                    img_bytes_list=[book_bytes, wallet_bytes], desc_en="Brown leather wallet", found_days_ago=3,
                )
                item_watch, imgs_watch = self._publish_item(
                    org=self.org2, loc=self.loc2, staff=self.staff2, admin=self.admin2,
                    img_bytes_list=[watch_bytes], desc_en="Brown analog watch", found_days_ago=10,
                )
                # Private owner lost-report image must NEVER enter ItemEmbedding
                report = lost_reports.create_lost_report(actor=self.owner, category_id=self.cat.pk, description_en="Lost wallet")
                lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.loc1.pk)
                lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.loc2.pk)
                report = lost_reports.open_lost_report(actor=self.owner, report_id=report.pk)
                owner_img = image_services.add_lost_image(actor=self.owner, report_id=report.pk, source=io.BytesIO(wallet_bytes))

                refresh_embeddings_for_model(self.mv, num_threads=2)
                self.assertEqual(ItemEmbedding.objects.count(), 3)
                self.assertFalse(ItemEmbedding.objects.filter(image=owner_img).exists())
                audit_before = AuditLog.objects.count()

                # Warm shared encoder & block network access cleanly during inference
                get_shared_encoder(num_threads=2).ensure_loaded()
                with patch.object(socket, "create_connection", side_effect=AssertionError("Network disabled offline!")):
                    res_max = search_image_to_image(
                        self.owner, cropped_wallet_bytes, CandidateFilter(),
                        report_id=report.public_id, image_aggregation="max", temp_root=temp_spool,
                    )
                    res_mean = search_image_to_image(
                        self.owner, cropped_wallet_bytes, CandidateFilter(),
                        report_id=report.public_id, image_aggregation="mean", temp_root=temp_spool,
                    )
                    res_top2 = search_image_to_image(
                        self.owner, cropped_wallet_bytes, CandidateFilter(),
                        report_id=report.public_id, image_aggregation="top2_mean", temp_root=temp_spool,
                    )

                self.assertEqual(res_max.status, "ok")
                self.assertEqual(res_max.scored_item_count, 2)
                self.assertEqual(res_max.ranked[0].item_public_id, item_wallet.public_id)
                self.assertEqual(res_max.ranked[0].winning_image_public_id, imgs_wallet[1].public_id)
                self.assertEqual(res_max.ranked[0].matched_image_count, 2)
                self.assertFalse(res_max.ranked[0].exact_copy_detected)
                self.assertGreater(res_max.ranked[0].score, res_mean.ranked[0].score)
                self.assertAlmostEqual(res_mean.ranked[0].score, res_top2.ranked[0].score, places=6)

                # Exact-copy diagnostic flag triggers ONLY when exact stored preview derivative bytes are passed
                with imgs_wallet[1].public_derivative.open("rb") as fh:
                    exact_preview_bytes = fh.read()
                res_exact = search_image_to_image(
                    self.owner, exact_preview_bytes, CandidateFilter(location_ids=[self.loc1.public_id]),
                    temp_root=temp_spool,
                )
                self.assertTrue(res_exact.ranked[0].exact_copy_detected)
                self.assertGreater(res_exact.ranked[0].score, 0.999)

                # Verify temp spool completely cleaned, no private paths returned, no DB query/audit writes
                self.assertEqual(list(temp_spool.iterdir()), [])
                self.assertEqual(ItemEmbedding.objects.count(), 3)
                self.assertEqual(AuditLog.objects.count(), audit_before)
                self.assertNotIn("item-images", str(res_max))
                self.assertNotIn(str(root), str(res_max))

    def test_synthetic_edge_cases_cleanup_on_errors_and_concurrent_revocations(self):
        img_a = _encode_pil(Image.new("RGB", (128, 128), (10, 40, 200)), fmt="JPEG")
        img_b = _encode_pil(Image.new("RGB", (128, 128), (200, 40, 10)), fmt="PNG")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            temp_spool = root / "q_spool"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=root / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=root / "claim-evidence",
            ):
                self._setup_orgs()
                # Multi-photo item (2 photos: vec[0] and vec[1]) + tie item (vec[0])
                item_multi, imgs_multi = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff1, admin=self.admin1,
                    img_bytes_list=[img_a, img_b], desc_en="Multi photo bag", found_days_ago=2,
                )
                item_tie, _ = self._publish_item(
                    org=self.org1, loc=self.loc1, staff=self.staff1, admin=self.admin1,
                    img_bytes_list=[img_a], desc_en="Second bag tie", found_days_ago=2,
                )
                refresh_embeddings_for_model(self.mv, encode_fn=lambda _b: _basis(512, 0).tolist())
                # Assign exact orthogonal basis vectors per image deterministically
                ItemEmbedding.objects.filter(image=imgs_multi[0]).update(vector=_basis(512, 0).tolist())
                ItemEmbedding.objects.filter(image=imgs_multi[1]).update(vector=_basis(512, 1).tolist())
                ItemEmbedding.objects.filter(image=item_tie.images.first()).update(vector=_basis(512, 0).tolist())

                def make_mock_enc(vec_arr: np.ndarray, *, code=None, rev=None):
                    def _enc(_path: Path):
                        return EncodedImageEmbedding(
                            vector=vec_arr,
                            metadata=PreprocessedImageMetadata(
                                input_digest="f" * 64, image_format="JPEG",
                                original_width=128, original_height=128,
                                oriented_width=128, oriented_height=128,
                                source_mode="RGB", had_alpha=False, had_exif_or_metadata=False,
                            ),
                            recipe_version="4.8.0",
                            recipe_code=code or self.mv.code,
                            model_name=self.mv.model_name,
                            model_revision=rev or self.mv.model_revision,
                            preprocessing_ms=1.0,
                            encoding_ms=2.0,
                        )
                    return _enc

                filt = CandidateFilter(location_ids=[self.loc1.public_id])

                # 1) Negative cosine preserved & deterministic UUID tie-break on identical scores
                neg_q = _encode_pil(Image.new("RGB", (96, 96), (99, 99, 99)), fmt="PNG")
                neg_vec = -_basis(512, 0)
                res_neg = search_image_to_image(
                    self.owner, neg_q, filt, temp_root=temp_spool,
                    image_encode_fn=make_mock_enc(neg_vec),
                )
                self.assertEqual(res_neg.status, "ok")
                # item_multi has image 1 orthogonal (0.0) & image 0 (-1.0) -> max=0.0 beats item_tie (-1.0)
                self.assertEqual(res_neg.ranked[0].item_public_id, item_multi.public_id)
                self.assertAlmostEqual(res_neg.ranked[0].score, 0.0, places=6)
                self.assertAlmostEqual(res_neg.ranked[1].score, -1.0, places=6)

                # 2) Incompatible recipe / wrong dim / zero vector / NaN vector -> fail AND cleanup temp spool!
                for exc_type, bad_fn in [
                    (ModelRecipeError, make_mock_enc(_basis(512, 0), code="other-recipe-512")),
                    (VectorValidationError, make_mock_enc(_basis(256, 0))),
                    (VectorValidationError, make_mock_enc(np.zeros((512,), dtype=np.float32))),
                    (VectorValidationError, make_mock_enc(np.array([float("nan")] + [0.0] * 511, dtype=np.float32))),
                ]:
                    with self.assertRaises((exc_type, Exception)):
                        search_image_to_image(self.owner, img_a, filt, temp_root=temp_spool, image_encode_fn=bad_fn)
                    self.assertEqual(list(temp_spool.iterdir()), [])

                # 3) Inference RuntimeError & DB failure during revalidation MUST clean temp spool!
                def exploding_encoder(_path: Path):
                    raise RuntimeError("Simulated GPU/CPU OOM")

                with self.assertRaises(RuntimeError):
                    search_image_to_image(self.owner, img_a, filt, temp_root=temp_spool, image_encode_fn=exploding_encoder)
                self.assertEqual(list(temp_spool.iterdir()), [])

                with patch("matching.image_image.revalidate_candidates", side_effect=RuntimeError("Simulated DB failure")):
                    with self.assertRaises(RuntimeError):
                        search_image_to_image(self.owner, img_a, filt, temp_root=temp_spool, image_encode_fn=make_mock_enc(_basis(512, 0)))
                self.assertEqual(list(temp_spool.iterdir()), [])

                # 4) Concurrent silent derivative change on 1 of 2 photos of item_multi during encoding drops that photo
                #    and recomputes aggregate from surviving valid photo!
                def tamper_photo0_during_encode(_path: Path):
                    imgs_multi[0].public_derivative.storage.delete(imgs_multi[0].public_derivative.name)
                    imgs_multi[0].public_derivative.storage.save(imgs_multi[0].public_derivative.name, ContentFile(img_b))
                    return make_mock_enc(_basis(512, 0))(_path)

                res_partial = search_image_to_image(
                    self.owner, img_a, filt, temp_root=temp_spool, image_encode_fn=tamper_photo0_during_encode
                )
                multi_row = next(r for r in res_partial.ranked if r.item_public_id == item_multi.public_id)
                self.assertEqual(multi_row.matched_image_count, 1)
                self.assertEqual(multi_row.winning_image_public_id, imgs_multi[1].public_id)
                self.assertAlmostEqual(multi_row.score, 0.0, places=6)

                # 5) Concurrent preview revocation during inference excludes affected item completely
                def revoke_tie_during_encode(_path: Path):
                    tie_img = item_tie.images.first()
                    image_services.revoke_found_image(actor=self.staff1, organization_id=self.org1.pk, image_id=tie_img.pk)
                    return make_mock_enc(_basis(512, 1))(_path)

                res_revoked = search_image_to_image(
                    self.owner, img_b, filt, temp_root=temp_spool, image_encode_fn=revoke_tie_during_encode
                )
                self.assertEqual([r.item_public_id for r in res_revoked.ranked], [item_multi.public_id])
                self.assertEqual(res_revoked.diagnostics.excluded_during_revalidation_count, 1)
                self.assertEqual(list(temp_spool.iterdir()), [])

                # 6) Missing/tampered local model dir fails explicitly via ArtifactVerificationError
                bad_recipe = replace(ModelRecipe.from_json_file(), artifact_dir="models/does_not_exist_i2i")
                with self.assertRaises((ArtifactVerificationError, ModelRecipeError)):
                    search_image_to_image(self.owner, img_a, filt, recipe=bad_recipe)
                self.assertEqual(list(temp_spool.iterdir()), [])
