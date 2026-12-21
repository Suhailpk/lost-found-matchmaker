"""Real OpenCLIP + PostgreSQL 16 end-to-end API tests for Phase 4.15 (`POST /api/v1/matching/search/`).

Run via `.venv-ai`:
    .venv-ai/bin/python -m unittest experiments/test_api_ml.py -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-api-ml-test-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from dataset_pipeline import audit_personal_dataset_permissions  # noqa: E402
from db_safety import assert_disposable_test_database  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client, TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from audit.models import AuditLog
from claims.models import Claim, Handover  # noqa: E402
from inventory import image_services, lost_reports, publication, services as inv_services  # noqa: E402
from inventory.models import Category, FoundItem, PublicationReason  # noqa: E402
from matching.admission import reset_admission_state  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, get_shared_encoder  # noqa: E402
from matching.models import ItemEmbedding  # noqa: E402
from matching.ranking import NO_CLOSE_MATCH_MESSAGE  # noqa: E402
from organizations.models import Organization, OrganizationMembership
from organizations.services import set_public_catalog  # noqa: E402

User = get_user_model()


def _syn_img(kind: str, fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", (224, 224), (242, 242, 242))
    draw = ImageDraw.Draw(img)
    if kind == "backpack":
        draw.rectangle((48, 36, 176, 188), fill=(25, 25, 30))
        draw.rectangle((70, 76, 154, 156), fill=(185, 35, 35))
    elif kind == "wallet":
        draw.rectangle((56, 72, 168, 152), fill=(110, 65, 35))
    elif kind == "umbrella":
        draw.pieslice((36, 40, 188, 160), 180, 360, fill=(215, 70, 130))
        draw.line((112, 100, 112, 195), fill=(70, 70, 70), width=5)
    else:
        draw.rectangle((100, 100, 124, 124), fill=(210, 210, 210))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class MatchingAPIOpenCLIPPG16Tests(TransactionTestCase):
    SEARCH_URL = "/api/v1/matching/search/"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert_disposable_test_database()
        cls.recipe = ModelRecipe.from_json_file()
        cls.encoder = get_shared_encoder(recipe=cls.recipe, num_threads=2)
        cls.encoder.ensure_loaded()

    def setUp(self):
        reset_admission_state()

    def _csrf_client(self, user) -> Client:
        c = Client(enforce_csrf_checks=True)
        c.force_login(user)
        c.defaults["HTTP_X_CSRFTOKEN"] = c.get("/api/v1/csrf/").json()["csrf_token"]
        return c

    def test_real_openclip_api_modes_report_freshness_preview_and_privacy(self):
        perm_audit = audit_personal_dataset_permissions(PROJECT_ROOT / "dataset" / "v01")
        self.assertEqual(perm_audit["approved_count"], 24)
        self.assertEqual(perm_audit["pending_count"], 0)

        mv, _ = register_model_version(self.recipe)
        tag = f"apiml_{os.getpid()}"
        staff = User.objects.create_user(f"s_{tag}", f"s_{tag}@example.test", "pw1234")
        admin = User.objects.create_user(f"a_{tag}", f"a_{tag}@example.test", "pw1234")
        owner = User.objects.create_user(f"o_{tag}", f"o_{tag}@example.test", "pw1234")
        other = User.objects.create_user(f"x_{tag}", f"x_{tag}@example.test", "pw1234")

        org = Organization.objects.create(
            name="API ML Org", slug=f"api-ml-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        loc = org.locations.create(code="desk", name="Main Desk", public_label="Campus Main Desk")
        m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

        # Restricted Org B must never appear in loc search.
        staff_b = User.objects.create_user(f"sb_{tag}", f"sb_{tag}@example.test", "pw1234")
        admin_b = User.objects.create_user(f"ab_{tag}", f"ab_{tag}@example.test", "pw1234")
        org_b = Organization.objects.create(
            name="Restricted Org B", slug=f"api-ml-b-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
        )
        loc_b = org_b.locations.create(code="bdesk", name="B Desk", public_label="Secret Desk")
        mb = org_b.memberships.create(user=staff_b, role=OrganizationMembership.Role.STAFF, is_active=True)
        org_b.memberships.create(user=admin_b, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org_b.staff_location_assignments.create(membership=mb, location=loc_b, is_active=True)

        cat = Category.objects.create(code=f"cat_{tag}", name_en="General", name_ml="സാധനങ്ങൾ", is_active=True)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "matching-tmp"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "items",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "ev",
                MATCHING_API_ENABLED=True,
                MATCHING_ALLOW_PROVISIONAL_POLICY=True,
                MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
                MATCHING_QUERY_TEMP_ROOT=spool,
                MATCHING_RATE_LIMIT_PER_ACCOUNT=50,
                MATCHING_RATE_LIMIT_PER_IP=100,
                ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
            ):
                specs = [
                    ("bag", "Black backpack with red pocket", "കറുത്ത ബാഗ്", "backpack"),
                    ("wallet", "Brown leather bifold wallet", "തവിട്ട് ലെതർ വാലറ്റ്", "wallet"),
                    ("umb", "Pink folding umbrella", "പിങ്ക് കുട", "umbrella"),
                ]
                items = {}
                imgs = {}
                revs = {}
                for key, en, ml, kind in specs:
                    fi = inv_services.receive_found_item(
                        actor=staff,
                        organization_id=org.pk,
                        category_id=cat.pk,
                        custody_location_id=loc.pk,
                        received_at=timezone.now() - timedelta(days=2),
                        found_location_id=loc.pk,
                        found_on=(timezone.now() - timedelta(days=3)).date(),
                        description_en=en,
                        description_ml=ml,
                    )
                    r = image_services.add_found_image(
                        actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(_syn_img(kind))
                    )
                    p = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=r.pk)
                    img = image_services.approve_found_image(
                        actor=staff, organization_id=org.pk, image_id=p.pk, preview_token=p.preview_token
                    )
                    rev = publication.request_publication(
                        actor=staff,
                        organization_id=org.pk,
                        item_id=fi.public_id,
                        description_en=en,
                        description_ml=ml,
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
                    items[key] = fi
                    imgs[key] = img
                    revs[key] = rev.revision

                fi_b = inv_services.receive_found_item(
                    actor=staff_b,
                    organization_id=org_b.pk,
                    category_id=cat.pk,
                    custody_location_id=loc_b.pk,
                    received_at=timezone.now() - timedelta(days=2),
                    found_location_id=loc_b.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en="Brown leather bifold wallet restricted",
                    description_ml="തവിട്ട് വാലറ്റ്",
                )
                rb = image_services.add_found_image(
                    actor=staff_b, organization_id=org_b.pk, item_id=fi_b.pk, source=BytesIO(_syn_img("wallet"))
                )
                pb = image_services.prepare_found_image_preview(actor=staff_b, organization_id=org_b.pk, image_id=rb.pk)
                image_services.approve_found_image(
                    actor=staff_b, organization_id=org_b.pk, image_id=pb.pk, preview_token=pb.preview_token
                )
                rev_b = publication.request_publication(
                    actor=staff_b,
                    organization_id=org_b.pk,
                    item_id=fi_b.public_id,
                    description_en="Brown leather bifold wallet restricted",
                    description_ml="തവിട്ട് വാലറ്റ്",
                    sensitive=True,
                    reviewed=True,
                )
                publication.publish(
                    actor=admin_b,
                    organization_id=org_b.pk,
                    item_id=fi_b.public_id,
                    revision=rev_b.revision,
                    sensitive=True,
                    reviewed=True,
                )

                refresh_embeddings_for_model(mv, num_threads=2)
                initial_emb = ItemEmbedding.objects.count()

                oc = self._csrf_client(owner)
                xc = self._csrf_client(other)
                loc_id = str(loc.public_id)

                # 1. Text mode (bilingual match + no_match)
                r_txt = oc.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "കറുത്ത ബാഗ്", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                self.assertEqual(r_txt.status_code, 200)
                b_txt = r_txt.json()
                self.assertEqual(b_txt["status"], "matched")
                self.assertEqual(b_txt["results"][0]["item_id"], str(items["bag"].public_id))
                self.assertNotIn(str(fi_b.public_id), json.dumps(b_txt))
                self.assertTrue(b_txt["requires_staff_verification"])
                self.assertFalse(b_txt["threshold_calibrated"])
                prev_r = oc.get(b_txt["results"][0]["previews"][0])
                self.assertEqual(prev_r.status_code, 200)
                prev_r.close()

                # Each supported language passes through the authenticated HTTP path.
                for query_text in ("black backpack", "karutha bag", "കറുത്ത backpack"):
                    translated = oc.post(
                        self.SEARCH_URL,
                        {"mode": "text", "query_text": query_text, "location_ids": [loc_id]},
                        content_type="application/json",
                    )
                    self.assertEqual(translated.status_code, 200)
                    self.assertEqual(translated.json()["results"][0]["item_id"], str(items["bag"].public_id))
                    self.assertLessEqual(translated.json()["result_count"], 3)

                out_of_date = oc.post(
                    self.SEARCH_URL,
                    {
                        "mode": "text", "query_text": "black backpack", "location_ids": [loc_id],
                        "found_until": (timezone.now() - timedelta(days=20)).date().isoformat(),
                        "include_unknown_dates": False,
                    },
                    content_type="application/json",
                )
                self.assertEqual(out_of_date.status_code, 200)
                self.assertEqual(out_of_date.json()["message"], NO_CLOSE_MATCH_MESSAGE)
                set_public_catalog(actor=admin_b, organization_id=org_b.pk, enabled=False)
                restricted = oc.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "brown wallet", "location_ids": [str(loc_b.public_id)]},
                    content_type="application/json",
                )
                self.assertEqual(restricted.status_code, 400)
                self.assertEqual(restricted.json()["code"], "invalid_scope")

                r_nomatch = oc.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "silver macbook laptop charger", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                self.assertEqual(r_nomatch.status_code, 200)
                self.assertEqual(r_nomatch.json()["status"], "no_match")
                self.assertEqual(r_nomatch.json()["message"], NO_CLOSE_MATCH_MESSAGE)

                # 2. Image mode (match + blank grey no_match + clean spool)
                r_img = oc.post(
                    self.SEARCH_URL,
                    {
                        "mode": "image",
                        "location_ids": loc_id,
                        "query_image": SimpleUploadedFile("w.png", _syn_img("wallet"), content_type="image/png"),
                    },
                )
                self.assertEqual(r_img.status_code, 200)
                self.assertEqual(r_img.json()["status"], "matched")
                self.assertEqual(r_img.json()["results"][0]["item_id"], str(items["wallet"].public_id))

                r_img_neg = oc.post(
                    self.SEARCH_URL,
                    {
                        "mode": "image",
                        "location_ids": loc_id,
                        "query_image": SimpleUploadedFile("g.png", _syn_img("blank"), content_type="image/png"),
                    },
                )
                self.assertEqual(r_img_neg.status_code, 200)
                self.assertEqual(r_img_neg.json()["status"], "no_match")
                self.assertEqual(r_img_neg.json()["message"], NO_CLOSE_MATCH_MESSAGE)

                # 3. Combined mode
                r_comb = oc.post(
                    self.SEARCH_URL,
                    {
                        "mode": "combined",
                        "query_text": "pink kuda",
                        "location_ids": loc_id,
                        "query_image": SimpleUploadedFile("u.png", _syn_img("umbrella"), content_type="image/png"),
                    },
                )
                self.assertEqual(r_comb.status_code, 200)
                self.assertEqual(r_comb.json()["status"], "matched")
                self.assertEqual(r_comb.json()["results"][0]["item_id"], str(items["umb"].public_id))

                # 4. Saved open LostReport (combined) + cross-user 404
                rep = lost_reports.create_lost_report(
                    actor=owner, category_id=cat.pk, description_en="Brown leather bifold wallet"
                )
                lost_reports.select_lost_report_location(actor=owner, report_id=rep.pk, location_id=loc.pk)
                lost_reports.open_lost_report(actor=owner, report_id=rep.pk)
                image_services.add_lost_image(actor=owner, report_id=rep.pk, source=BytesIO(_syn_img("wallet")))

                r_rep = oc.post(
                    self.SEARCH_URL,
                    {"mode": "combined", "lost_report_id": str(rep.public_id)},
                    content_type="application/json",
                )
                self.assertEqual(r_rep.status_code, 200)
                self.assertEqual(r_rep.json()["results"][0]["item_id"], str(items["wallet"].public_id))
                self.assertEqual(
                    xc.post(
                        self.SEARCH_URL,
                        {"mode": "combined", "lost_report_id": str(rep.public_id)},
                        content_type="application/json",
                    ).status_code,
                    404,
                )

                # 5. Live unpublish & derivative tamper exclusion + zero persistence + clean spool
                publication.unpublish(
                    actor=admin, organization_id=org.pk, item_id=items["umb"].public_id,
                    revision=revs["umb"], reason=PublicationReason.PRIVACY,
                )
                r_unpub = oc.post(
                    self.SEARCH_URL,
                    {"mode": "text", "query_text": "Pink folding umbrella", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                self.assertNotIn(str(items["umb"].public_id), json.dumps(r_unpub.json()))

                # Tamper wallet's derivative bytes on disk -> excluded from image search
                Path(imgs["wallet"].public_derivative.path).write_bytes(_syn_img("blank"))
                r_tamper = oc.post(
                    self.SEARCH_URL,
                    {
                        "mode": "image",
                        "location_ids": loc_id,
                        "query_image": SimpleUploadedFile("w2.png", _syn_img("wallet"), content_type="image/png"),
                    },
                )
                self.assertNotIn(str(items["wallet"].public_id), json.dumps(r_tamper.json()))

                # Production fail-closed provisional guard even with OpenCLIP ready -> 503
                with override_settings(MATCHING_ALLOW_PROVISIONAL_POLICY=False):
                    r_prod = oc.post(
                        self.SEARCH_URL,
                        {"mode": "text", "query_text": "black backpack", "location_ids": [loc_id]},
                        content_type="application/json",
                    )
                    self.assertEqual(r_prod.status_code, 503)

                # Real inference suggested the backpack. Only staff-reviewed claims may release it.
                self.assertEqual(FoundItem.objects.get(pk=items["bag"].pk).status, FoundItem.Status.LISTED)
                self.assertFalse(Claim.objects.filter(found_item=items["bag"]).exists())
                suggestion = b_txt["results"][0]["item_id"]
                claim_url = "/api/v1/owner/claims/"
                own_claim = oc.post(claim_url, {"found_item": suggestion}, content_type="application/json")
                wrong_claim = xc.post(claim_url, {"found_item": suggestion}, content_type="application/json")
                self.assertEqual((own_claim.status_code, wrong_claim.status_code), (201, 201))
                self.assertEqual(oc.post(claim_url, {"found_item": suggestion}, content_type="application/json").status_code, 400)
                winner = own_claim.json()["public_id"]
                loser = wrong_claim.json()["public_id"]
                for client, claim_id in ((oc, winner), (xc, loser)):
                    evidence = client.post(
                        f"{claim_url}{claim_id}/evidence/",
                        {"statement": "Synthetic distinguishing evidence"},
                        content_type="application/json",
                    )
                    self.assertEqual(evidence.status_code, 201)
                staff_client = self._csrf_client(staff)
                outsider = self._csrf_client(staff_b)
                staff_root = f"/api/v1/staff/{org.public_id}/"
                review_winner = f"{staff_root}claims/{winner}/verification/"
                review_loser = f"{staff_root}claims/{loser}/verification/"
                body = {"risk_level": "ordinary"}
                self.assertEqual(outsider.post(review_winner + "start/", body, content_type="application/json").status_code, 404)
                self.assertEqual(staff_client.post(review_loser + "start/", body, content_type="application/json").status_code, 200)
                self.assertEqual(staff_client.post(review_loser + "reject/", {}, content_type="application/json").status_code, 200)
                self.assertEqual(FoundItem.objects.get(pk=items["bag"].pk).status, FoundItem.Status.LISTED)
                self.assertEqual(staff_client.post(review_winner + "start/", body, content_type="application/json").status_code, 200)
                self.assertEqual(staff_client.post(review_winner + "approve/", {}, content_type="application/json").status_code, 200)
                reserved = oc.post(
                    self.SEARCH_URL, {"mode": "text", "query_text": "black backpack", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                self.assertEqual(reserved.status_code, 200)
                self.assertNotIn(suggestion, [result["item_id"] for result in reserved.json()["results"]])
                pickup = staff_client.post(f"{staff_root}claims/{winner}/schedule-pickup/", {}, content_type="application/json")
                self.assertEqual(pickup.status_code, 201)
                pickup_id = pickup.json()["public_id"]
                release = staff_client.post(
                    f"{staff_root}pickups/{pickup_id}/complete/",
                    {"recipient_confirmed": True, "acknowledged": True, "observed_risk": "ordinary"},
                    content_type="application/json",
                )
                self.assertEqual(release.status_code, 200)
                self.assertEqual(Handover.objects.get(public_id=pickup_id).status, Handover.Status.COMPLETED)
                self.assertEqual(Claim.objects.get(public_id=winner).status, Claim.Status.FULFILLED)
                self.assertEqual(Claim.objects.get(public_id=loser).status, Claim.Status.REJECTED)
                self.assertEqual(FoundItem.objects.get(pk=items["bag"].pk).status, FoundItem.Status.RETURNED)
                self.assertEqual(AuditLog.objects.filter(action="handover.completed", organization=org).count(), 1)
                self.assertEqual(oc.get(b_txt["results"][0]["previews"][0]).status_code, 404)
                self.assertEqual(list(spool.iterdir()), [])
                self.assertEqual(ItemEmbedding.objects.count(), initial_emb)
                self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
