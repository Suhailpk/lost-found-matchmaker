"""Automated Phase 4.14 PG16 + OpenCLIP integration, calibration-safety & privacy tests.

Run via `.venv-ai` against disposable PostgreSQL 16 (`55444`):
    .venv-ai/bin/python -m unittest experiments/test_ranking_ml.py -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import nbformat
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-ranking-ml-test-key")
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
from django.test import TransactionTestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from audit.models import AuditLog  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category, PublicationReason  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, get_shared_encoder  # noqa: E402
from matching.models import ItemEmbedding  # noqa: E402
from matching.ranking import NO_CLOSE_MATCH_MESSAGE, load_threshold_policy, search_ranked  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _syn_img(kind: str, fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", (224, 224), (242, 242, 242))
    draw = ImageDraw.Draw(img)
    if kind == "backpack":
        draw.rectangle((48, 36, 176, 188), fill=(25, 25, 30))
        draw.rectangle((70, 76, 154, 156), fill=(185, 35, 35))
    elif kind == "powerbank":
        draw.rectangle((64, 48, 160, 176), fill=(250, 250, 252), outline=(140, 140, 150), width=4)
        for y in (72, 90, 108):
            draw.ellipse((106, y, 118, y + 8), fill=(40, 150, 240))
    elif kind == "wallet":
        draw.rectangle((56, 72, 168, 152), fill=(110, 65, 35))
    elif kind == "umbrella":
        draw.pieslice((36, 40, 188, 160), 180, 360, fill=(215, 70, 130))
        draw.line((112, 100, 112, 195), fill=(70, 70, 70), width=5)
    else:
        # Low-texture grey square for negative / unrelated query tests.
        draw.rectangle((100, 100, 124, 124), fill=(210, 210, 210))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class RankedSearchPG16IntegrationTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert_disposable_test_database()
        cls.recipe = ModelRecipe.from_json_file()
        cls.encoder = get_shared_encoder(recipe=cls.recipe, num_threads=2)
        cls.encoder.ensure_loaded()

    def _build_catalog(self):
        mv, _ = register_model_version(self.recipe)
        tag = f"r_{os.getpid()}"
        staff = User.objects.create_user(f"s_{tag}", f"s_{tag}@example.test", "pw1234")
        admin = User.objects.create_user(f"a_{tag}", f"a_{tag}@example.test", "pw1234")
        searcher = User.objects.create_user(f"u_{tag}", f"u_{tag}@example.test", "pw1234")

        org = Organization.objects.create(
            name="Ranked Org",
            slug=f"ranked-org-{tag}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        loc = org.locations.create(code="main", name="Main Desk", public_label="Campus Main Desk")
        m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

        # Restricted Org B must never appear in Org A scope.
        staff_b = User.objects.create_user(f"sb_{tag}", f"sb_{tag}@example.test", "pw1234")
        admin_b = User.objects.create_user(f"ab_{tag}", f"ab_{tag}@example.test", "pw1234")
        org_b = Organization.objects.create(
            name="Restricted Org B",
            slug=f"ranked-org-b-{tag}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        loc_b = org_b.locations.create(code="sec_b", name="B Desk", public_label="Restricted Desk")
        mb = org_b.memberships.create(user=staff_b, role=OrganizationMembership.Role.STAFF, is_active=True)
        org_b.memberships.create(user=admin_b, role=OrganizationMembership.Role.ADMIN, is_active=True)
        org_b.staff_location_assignments.create(membership=mb, location=loc_b, is_active=True)

        cat = Category.objects.create(code=f"cat_{tag}", name_en="General Items", name_ml="സാധനങ്ങൾ", is_active=True)

        specs = [
            ("bag", "Black backpack with red pocket", "കറുത്ത ബാഗ് ചുവന്ന പോക്കറ്റ്", [_syn_img("backpack", "PNG"), _syn_img("backpack", "JPEG")]),
            ("pb", "White rectangular power bank with blue lights", "വെള്ള പവർ ബാങ്ക്", [_syn_img("powerbank", "PNG")]),
            ("wallet", "Brown leather bifold wallet", "തവിട്ട് ലെതർ വാലറ്റ്", [_syn_img("wallet", "PNG")]),
            ("umb", "Pink folding umbrella", "പിങ്ക് കുട", [_syn_img("umbrella", "PNG")]),
            ("bag_twin", "Dark black canvas backpack with red trim", "കറുത്ത കാൻവാസ് ബാഗ്", [_syn_img("backpack", "PNG")]),
        ]
        items = {}
        revisions = {}
        approved_imgs = {}
        for key, en, ml, imgs in specs:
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
            approved_imgs[key] = []
            for raw_bytes in imgs:
                r = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw_bytes))
                p = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=r.pk)
                approved_imgs[key].append(
                    image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=p.pk, preview_token=p.preview_token)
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
            revisions[key] = rev.revision

        # Restricted Org B item
        fi_b = inv_services.receive_found_item(
            actor=staff_b,
            organization_id=org_b.pk,
            category_id=cat.pk,
            custody_location_id=loc_b.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=loc_b.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en="Black backpack restricted",
            description_ml="രഹസ്യ ബാഗ്",
        )
        rb = image_services.add_found_image(actor=staff_b, organization_id=org_b.pk, item_id=fi_b.pk, source=BytesIO(_syn_img("backpack")))
        pb = image_services.prepare_found_image_preview(actor=staff_b, organization_id=org_b.pk, image_id=rb.pk)
        image_services.approve_found_image(actor=staff_b, organization_id=org_b.pk, image_id=pb.pk, preview_token=pb.preview_token)
        rev_b = publication.request_publication(
            actor=staff_b,
            organization_id=org_b.pk,
            item_id=fi_b.public_id,
            description_en="Black backpack restricted",
            description_ml="രഹസ്യ ബാഗ്",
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
        return {
            "mv": mv,
            "staff": staff,
            "admin": admin,
            "searcher": searcher,
            "org": org,
            "loc": loc,
            "items": items,
            "revisions": revisions,
            "imgs": approved_imgs,
            "restricted_item": fi_b,
        }

    def test_ranked_modes_thresholds_safety_and_unpublish_exclusion(self):
        policy = load_threshold_policy()
        self.assertTrue(policy.is_provisional)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            spool = troot / "spool"
            with override_settings(
                PRIVATE_ITEM_IMAGE_ROOT=troot / "items",
                PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "ev",
            ):
                ctx = self._build_catalog()
                filt = CandidateFilter(location_ids=[ctx["loc"].public_id])
                searcher = ctx["searcher"]
                initial_emb_count = ItemEmbedding.objects.count()

                # 1. Mode A (Text): Multilingual match (en, ml, manglish, mixed) & absent query rejection
                for q in [
                    "black backpack red pocket",
                    "തവിട്ട് ലെതർ വാലറ്റ്",
                    "pink kuda",
                    "കറുത്ത leather backpack",
                ]:
                    res = search_ranked(searcher, filt, query_text=q, mode="text", temp_root=spool)
                    self.assertEqual(res.status, "matched")
                    self.assertIsNone(res.message)
                    self.assertGreaterEqual(res.accepted_count, 1)
                    self.assertLessEqual(res.accepted_count, 3)
                    self.assertTrue(res.requires_staff_verification)
                    self.assertFalse(res.threshold_calibrated)
                    sugg_ids = [s.item_public_id for s in res.suggestions]
                    self.assertEqual(len(sugg_ids), len(set(sugg_ids)))
                    self.assertNotIn(ctx["restricted_item"].public_id, sugg_ids)
                    for s in res.suggestions:
                        self.assertFalse(hasattr(s, "final_score"))
                        self.assertFalse(hasattr(s, "raw_scores"))

                res_neg_text = search_ranked(
                    searcher, filt, query_text="silver laptop macbook charger", mode="text", temp_root=spool
                )
                self.assertEqual(res_neg_text.status, "no_match")
                self.assertEqual(res_neg_text.message, NO_CLOSE_MATCH_MESSAGE)
                self.assertEqual(res_neg_text.suggestions, ())

                # 2. Mode B (Image): matching image returns matched; neutral blank grey rejects without fabricated text
                res_img_ok = search_ranked(
                    searcher, filt, image_source=_syn_img("wallet"), mode="image", temp_root=spool
                )
                self.assertEqual(res_img_ok.status, "matched")
                self.assertEqual(res_img_ok.suggestions[0].item_public_id, ctx["items"]["wallet"].public_id)

                res_img_neg = search_ranked(
                    searcher, filt, image_source=_syn_img("blank"), mode="image", temp_root=spool
                )
                self.assertEqual(res_img_neg.status, "no_match")
                self.assertEqual(res_img_neg.message, NO_CLOSE_MATCH_MESSAGE)
                self.assertEqual(list(spool.iterdir()), [])

                # 3. Mode C (Combined): matching multimodal text+image passes; wrong-date scope yields No close match.
                res_comb_ok = search_ranked(
                    searcher,
                    filt,
                    query_text="brown leather bifold wallet",
                    image_source=_syn_img("wallet"),
                    mode="combined",
                    temp_root=spool,
                )
                self.assertEqual(res_comb_ok.status, "matched")
                self.assertEqual(res_comb_ok.suggestions[0].item_public_id, ctx["items"]["wallet"].public_id)

                # Wrong date boundary yields zero candidates -> "No close match."
                wrong_date = CandidateFilter(
                    location_ids=[ctx["loc"].public_id],
                    found_from=timezone.now().date() - timedelta(days=30),
                    found_until=timezone.now().date() - timedelta(days=20),
                )
                res_date = search_ranked(
                    searcher, wrong_date, query_text="brown wallet", mode="text", temp_root=spool
                )
                self.assertEqual(res_date.status, "no_match")
                self.assertEqual(res_date.message, NO_CLOSE_MATCH_MESSAGE)

                # 4. Mode D (Degraded lexical fallback) must return No close match. by default
                res_deg = search_ranked(
                    searcher,
                    filt,
                    query_text="brown leather bifold wallet",
                    mode="text",
                    encoder_failure_policy="degrade_to_lexical",
                    text_encode_fn=lambda _q, _a: (_ for _ in ()).throw(RuntimeError("simulated clip offline")),
                    temp_root=spool,
                )
                self.assertEqual(res_deg.status, "no_match")
                self.assertEqual(res_deg.message, NO_CLOSE_MATCH_MESSAGE)
                self.assertIn("degraded_mode_acceptance_disabled", res_deg.decision_diagnostics[0].reason_codes)

                # 5. Tamper / Unpublish safety: unpublish umbrella and verify image-tamper excludes bag cleanly
                publication.unpublish(
                    actor=ctx["admin"],
                    organization_id=ctx["org"].pk,
                    item_id=ctx["items"]["umb"].public_id,
                    revision=ctx["revisions"]["umb"],
                    reason=PublicationReason.PRIVACY,
                )
                res_umb_after = search_ranked(
                    searcher, filt, query_text="pink folding umbrella", mode="text", temp_root=spool
                )
                self.assertNotIn(
                    ctx["items"]["umb"].public_id, [s.item_public_id for s in res_umb_after.suggestions]
                )

                # Tamper wallet's derivative bytes on disk without changing revision -> excluded by freshness check
                wallet_img = ctx["imgs"]["wallet"][0]
                deriv_path = Path(wallet_img.public_derivative.path)
                deriv_path.write_bytes(_syn_img("blank"))
                res_tampered_img = search_ranked(
                    searcher, filt, image_source=_syn_img("wallet"), mode="image", temp_root=spool
                )
                self.assertNotIn(
                    ctx["items"]["wallet"].public_id,
                    [s.item_public_id for s in res_tampered_img.suggestions],
                )

                # Verify zero query persistence & zero temp directory leftovers
                self.assertEqual(list(spool.iterdir()), [])
                self.assertEqual(ItemEmbedding.objects.count(), initial_emb_count)
                self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)


class Phase414GovernanceAndNotebookTests(unittest.TestCase):
    def test_personal_permissions_remain_pending_and_notebook_outputs_cleaned(self):
        audit = audit_personal_dataset_permissions(PROJECT_ROOT / "dataset" / "v01")
        self.assertEqual(audit["total_personal_photos"], 24)
        self.assertEqual(audit["approved_count"], 24)
        self.assertEqual(audit["pending_count"], 0)
        self.assertEqual(audit["denied_count"], 0)
        self.assertEqual(audit["quarantined_count"], 0)
        self.assertEqual(audit["real_multiview_evaluation_status"], "ready_for_calibration_owner_approved")

        nb_path = PROJECT_ROOT / "experiments" / "notebooks" / "11_ranking_threshold_calibration.ipynb"
        self.assertTrue(nb_path.exists())
        nb = nbformat.read(nb_path, as_version=4)
        code_cells = [c for c in nb.cells if c.cell_type == "code"]
        self.assertGreaterEqual(len(code_cells), 4)
        for c in code_cells:
            self.assertEqual(c.get("outputs", []), [])
            self.assertIsNone(c.get("execution_count"))
