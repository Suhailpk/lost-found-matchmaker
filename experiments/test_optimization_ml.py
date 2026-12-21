"""Real OpenCLIP + PostgreSQL 16 Phase 4.17 optimization, parity & live-invalidation tests.

Run via `.venv-ai`:
    .venv-ai/bin/python -m unittest experiments/test_optimization_ml.py -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-opt-ml-test-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from db_safety import assert_disposable_test_database  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client, TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category, ItemImage, PublicationReason  # noqa: E402
from matching.admission import reset_admission_state  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, clear_recipe_cache, get_shared_encoder  # noqa: E402
from matching.hybrid import search_hybrid  # noqa: E402
from matching.keywords import clear_keyword_index_cache, get_keyword_index_cache_stats  # noqa: E402
from matching.ranking import clear_threshold_policy_cache, load_threshold_policy, search_ranked  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()
POLICY_V4_16_PATH = BACKEND_DIR / "matching" / "config" / "thresholds_v4_16.json"


def _make_photo(color: tuple[int, int, int], shape: str = "box") -> bytes:
    img = Image.new("RGB", (224, 224), (240, 240, 240))
    draw = ImageDraw.Draw(img)
    if shape == "box":
        draw.rectangle([45, 55, 180, 170], fill=color, outline=(25, 25, 25), width=4)
    else:
        draw.ellipse([55, 35, 170, 185], fill=color, outline=(25, 25, 25), width=4)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


class Phase417OptimizationParityAndSecurityMLTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        assert_disposable_test_database()

    def setUp(self) -> None:
        super().setUp()
        clear_keyword_index_cache()
        clear_threshold_policy_cache()
        clear_recipe_cache()
        reset_admission_state()

    def _seed_items(self, troot: Path):
        tag = uuid4().hex[:6]
        staff = User.objects.create_user(f"o_s_{tag}", f"o_s_{tag}@example.test", "pw1234")
        admin = User.objects.create_user(f"o_a_{tag}", f"o_a_{tag}@example.test", "pw1234")
        seeker = User.objects.create_user(f"o_u_{tag}", f"o_u_{tag}@example.test", "pw1234")

        org = Organization.objects.create(
            name=f"OptOrg {tag}",
            slug=f"optorg-{tag}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        loc = org.locations.create(code="main", name="Main", public_label="Campus Help Desk")
        m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

        c_wallet = Category.objects.create(code=f"w_{tag}", name_en="Wallets", name_ml="പേഴ്‌സ്", is_active=True)
        c_bottle = Category.objects.create(code=f"b_{tag}", name_en="Water Bottles", name_ml="കുപ്പി", is_active=True)

        mv, _ = register_model_version(ModelRecipe.from_json_file())
        specs = [
            (c_wallet, "black leather bifold wallet", "കറുത്ത ലെതർ പേഴ്സ്", _make_photo((25, 25, 25), "box")),
            (c_bottle, "transparent plastic water bottle blue cap", "നീല അടപ്പുള്ള പ്ലാസ്റ്റിക് കുപ്പി", _make_photo((30, 120, 220), "circle")),
            (c_wallet, "brown folding leather purse", "തവിട്ട് ലെതർ പഴ്സ്", _make_photo((125, 70, 35), "box")),
        ]
        items = []
        imgs = []
        for cat, en_txt, ml_txt, raw in specs:
            fi = inv_services.receive_found_item(
                actor=staff,
                organization_id=org.pk,
                category_id=cat.pk,
                custody_location_id=loc.pk,
                received_at=timezone.now() - timedelta(days=2),
                found_location_id=loc.pk,
                found_on=(timezone.now() - timedelta(days=3)).date(),
                description_en=en_txt,
                description_ml=ml_txt,
            )
            ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw))
            pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
            ai = image_services.approve_found_image(
                actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token
            )
            rev = publication.request_publication(
                actor=staff,
                organization_id=org.pk,
                item_id=fi.public_id,
                description_en=en_txt,
                description_ml=ml_txt,
                sensitive=True,
                reviewed=True,
            )
            publication.publish(
                actor=admin,
                organization_id=org.pk,
                item_id=fi.public_id,
                revision=rev.revision,
                sensitive=True,
                reviewed=True,
            )
            items.append(fi)
            imgs.append(ai)

        refresh_embeddings_for_model(mv, num_threads=2)
        get_shared_encoder(recipe=ModelRecipe.from_json_file(), num_threads=2).ensure_loaded()
        return staff, admin, seeker, org, loc, items, imgs

    def test_exact_quality_parity_live_invalidation_single_decode_and_concurrency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "matching-spool"
            spool.mkdir(mode=0o700, parents=True, exist_ok=True)
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-ev",
                MATCHING_API_ENABLED=True,
                MATCHING_ALLOW_PROVISIONAL_POLICY=True,
                MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
                MATCHING_THRESHOLD_CONFIG_PATH=str(POLICY_V4_16_PATH),
                MATCHING_QUERY_TEMP_ROOT=spool,
                MATCHING_RATE_LIMIT_PER_ACCOUNT=100,
                MATCHING_RATE_LIMIT_PER_IP=200,
                ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
            ):
                staff, admin, seeker, org, loc, items, imgs = self._seed_items(troot)
                pol = load_threshold_policy(POLICY_V4_16_PATH, require_final_frozen=False)
                flt = CandidateFilter(location_ids=[loc.public_id])
                q_bottle_bytes = _make_photo((30, 120, 220), "circle")

                # 1. Exact quality parity across cold cache vs warm cache + API vs offline across modes.
                total_kw_hits = 0
                for qtext, qimg, mode in [
                    ("black leather wallet", None, "text"),
                    ("നീല അടപ്പുള്ള പ്ലാസ്റ്റിക് കുപ്പി", None, "text"),
                    (None, q_bottle_bytes, "image"),
                    ("transparent plastic water bottle blue cap", q_bottle_bytes, "combined"),
                    ("silver MacBook laptop charger", None, "text"),
                ]:
                    clear_keyword_index_cache()
                    r_cold = search_ranked(
                        seeker, flt, query_text=qtext, image_source=qimg, mode=mode, policy=pol, temp_root=spool
                    )
                    r_warm = search_ranked(
                        seeker, flt, query_text=qtext, image_source=qimg, mode=mode, policy=pol, temp_root=spool
                    )
                    total_kw_hits += get_keyword_index_cache_stats()["hits"]
                    self.assertEqual(r_cold.status, r_warm.status)
                    self.assertEqual(
                        [s.item_public_id for s in r_cold.suggestions],
                        [s.item_public_id for s in r_warm.suggestions],
                    )
                    self.assertEqual(len(r_cold.decision_diagnostics), len(r_warm.decision_diagnostics))
                    for d1, d2 in zip(r_cold.decision_diagnostics, r_warm.decision_diagnostics):
                        self.assertEqual(d1.item_public_id, d2.item_public_id)
                        self.assertEqual(d1.accepted, d2.accepted)
                        self.assertLess(abs(d1.fused_score - d2.fused_score), 1e-6)

                self.assertEqual(total_kw_hits, 4)

                # 2. Verify API uses single full PIL decode for combined/image uploads and leaves zero temp leftovers.
                client = Client(enforce_csrf_checks=True)
                client.force_login(seeker)
                csrf = client.get("/api/v1/csrf/").json()["csrf_token"]
                from matching import image_preprocessing as img_prep

                real_decode = img_prep.validate_and_decode_rgb
                with (
                    patch("matching.search_service.validate_and_decode_rgb", wraps=real_decode) as decode_srv,
                    patch("matching.hybrid.validate_and_decode_rgb", wraps=real_decode) as decode_hyb,
                ):
                    resp = client.post(
                        "/api/v1/matching/search/",
                        {
                            "mode": "combined",
                            "query_text": "transparent plastic water bottle blue cap",
                            "location_ids": str(loc.public_id),
                            "query_image": SimpleUploadedFile("bottle.jpg", q_bottle_bytes, content_type="image/jpeg"),
                        },
                        HTTP_X_CSRFTOKEN=csrf,
                        HTTP_HOST="127.0.0.1",
                    )
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                self.assertEqual(body["status"], "matched")
                self.assertEqual(body["results"][0]["item_id"], str(items[1].public_id))
                self.assertEqual(decode_srv.call_count, 1)
                self.assertEqual(decode_hyb.call_count, 0)
                self.assertEqual(list(spool.iterdir()), [])

                # 3. Live cache invalidation on unpublish AND live derivative tampering on disk.
                # Unpublish wallet item[0] -> next warm text search MUST immediately exclude it!
                items[0].refresh_from_db()
                publication.unpublish(
                    actor=admin,
                    organization_id=org.pk,
                    item_id=items[0].public_id,
                    revision=items[0].publication_review.revision,
                    reason=PublicationReason.PRIVACY,
                )
                r_after_unpub = search_ranked(
                    seeker, flt, query_text="black leather wallet", mode="text", policy=pol, temp_root=spool
                )
                self.assertNotIn(items[0].public_id, [s.item_public_id for s in r_after_unpub.suggestions])

                # Corrupt bottle item[1] derivative bytes with identical size on disk -> live SHA-256 catches it!
                img1 = ItemImage.objects.get(pk=imgs[1].pk)
                deriv_p = Path(img1.public_derivative.path)
                orig_bytes = deriv_p.read_bytes()
                deriv_p.write_bytes(bytes([orig_bytes[0] ^ 0xFF]) + orig_bytes[1:])
                r_after_tamper = search_hybrid(
                    seeker, flt, image_source=q_bottle_bytes, mode="image", temp_root=spool
                )
                self.assertGreaterEqual(r_after_tamper.diagnostics.stale_checksum_count, 1)
                self.assertNotIn(items[1].public_id, [s.item_public_id for s in r_after_tamper.suggestions])

                # Restore derivative for concurrency check
                deriv_p.write_bytes(orig_bytes)

                # 4. Concurrent threads hitting warm cache cleanly without errors.
                conc_errors: list[BaseException] = []
                conc_lock = threading.Lock()

                def _conc_worker() -> None:
                    try:
                        res = search_ranked(
                            seeker,
                            flt,
                            query_text="transparent plastic water bottle",
                            mode="text",
                            policy=pol,
                            temp_root=spool,
                        )
                        self.assertIn(res.status, {"matched", "no_match"})
                    except BaseException as exc:  # pragma: no cover
                        with conc_lock:
                            conc_errors.append(exc)

                workers = [threading.Thread(target=_conc_worker) for _ in range(4)]
                for w in workers:
                    w.start()
                for w in workers:
                    w.join()
                self.assertEqual(conc_errors, [])
