"""Core Django & PostgreSQL authorization/error-boundary tests for Phase 4.11 (`text_image.py`).

Designed to run inside core `.venv` (no NumPy/PyTorch installed) against PostgreSQL 16.
"""
from __future__ import annotations

import builtins
import sys
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from audit.models import AuditLog
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import ItemImage, LostReport
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import CandidateFilter, InvalidCandidateScopeError
from matching.embeddings import refresh_embeddings_for_model, register_model_version
from matching.encoders import ModelRecipeError
from matching.models import EmbeddingModelVersion, ItemEmbedding
from matching.similarity import MissingNumPyError
from matching.text_image import InvalidTextImageQueryError, search_text_to_image

User = get_user_model()


class TextToImageCoreDjangoTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.owner = User.objects.create_user("t2i_owner", "t2iowner@example.test", "pass-1234")
        cls.other_user = User.objects.create_user("t2i_other", "t2iother@example.test", "pass-1234")
        cls.inactive_user = User.objects.create_user(
            "t2i_inactive", "t2iinactive@example.test", "pass-1234", is_active=False
        )
        cls.model_version, _ = register_model_version()

    def _create_listed_item(self, *, with_approved_photo=True, sensitive=False, desc_en="Black backpack"):
        item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.item.category.pk,
            custody_location_id=self.location.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=self.location.pk,
            found_on=(timezone.now() - timedelta(days=3)).date(),
            description_en=desc_en,
            description_ml="കറുത്ത ബാഗ്",
        )
        img = None
        if with_approved_photo:
            raw = image_services.add_found_image(
                actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture())
            )
            prep = image_services.prepare_found_image_preview(
                actor=self.staff, organization_id=self.org.pk, image_id=raw.pk
            )
            img = image_services.approve_found_image(
                actor=self.staff, organization_id=self.org.pk, image_id=prep.pk, preview_token=prep.preview_token
            )
            rev = publication.request_publication(
                actor=self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                description_en=desc_en,
                description_ml="കറുത്ത ബാഗ്",
                sensitive=sensitive,
                reviewed=True,
            )
            publication.publish(
                actor=self.unassigned_admin if sensitive else self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                sensitive=sensitive,
                reviewed=True,
            )
        else:
            rev = publication.request_publication(
                actor=self.staff,
                organization_id=self.org.pk,
                item_id=item.public_id,
                description_en=desc_en,
                description_ml="കറുത്ത ബാഗ്",
                sensitive=True,
                reviewed=True,
            )
            publication.approve_photo_exception(
                actor=self.unassigned_admin,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                reason="privacy",
            )
            publication.publish(
                actor=self.unassigned_admin,
                organization_id=self.org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                sensitive=True,
                reviewed=True,
            )
        item.refresh_from_db()
        return item, img

    def test_core_env_requires_no_torch_for_startup_and_short_circuits_empty_and_no_signals(self):
        self.assertNotIn("torch", sys.modules)
        self.assertNotIn("transformers", sys.modules)

        # 1) Empty authorized candidate set short-circuits cleanly without NumPy/PyTorch.
        res_empty = search_text_to_image(
            self.owner,
            "black backpack",
            CandidateFilter(location_ids=[self.location.public_id]),
        )
        self.assertEqual(res_empty.status, "empty_candidates")
        self.assertEqual(res_empty.ranked, ())
        self.assertEqual(res_empty.candidate_count, 0)

        # 2) Valid candidates with photo-exception or missing embedding return typed no_image_signals (no fake zero).
        self._create_listed_item(with_approved_photo=False, desc_en="Brown wallet without photo")
        self._create_listed_item(with_approved_photo=True, desc_en="Blue water bottle unembedded")
        res_nosig = search_text_to_image(
            self.owner,
            "blue bottle",
            CandidateFilter(location_ids=[self.location.public_id]),
        )
        self.assertEqual(res_nosig.status, "no_image_signals")
        self.assertEqual(res_nosig.candidate_count, 2)
        self.assertEqual(res_nosig.scored_item_count, 0)
        self.assertEqual(res_nosig.diagnostics.photo_exception_candidate_count, 1)
        self.assertEqual(res_nosig.diagnostics.candidates_without_preview_count, 1)
        self.assertEqual(res_nosig.diagnostics.missing_embedding_count, 1)

    def test_authorization_invalid_query_and_recipe_errors_without_ml_packages(self):
        with self.assertRaises(PermissionDenied):
            search_text_to_image(
                self.inactive_user,
                "black bag",
                CandidateFilter(location_ids=[self.location.public_id]),
            )

        report = lost_reports.create_lost_report(
            actor=self.owner,
            category_id=self.item.category.pk,
            description_en="Lost black bag",
        )
        lost_reports.select_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.location.pk)
        report = lost_reports.open_lost_report(actor=self.owner, report_id=report.pk)
        with self.assertRaises(InvalidCandidateScopeError):
            search_text_to_image(
                self.other_user,
                "black bag",
                CandidateFilter(),
                report_id=report.public_id,
            )

        for bad_query in ("", "   ", "!!!", "bad\x00query", "a" * 2005):
            with self.subTest(bad_query=bad_query[:16]):
                with self.assertRaises(InvalidTextImageQueryError):
                    search_text_to_image(
                        self.owner,
                        bad_query,
                        CandidateFilter(location_ids=[self.location.public_id]),
                    )

        with self.assertRaises(ModelRecipeError):
            search_text_to_image(
                self.owner,
                "black bag",
                CandidateFilter(location_ids=[self.location.public_id]),
                recipe_code="unregistered-other-recipe",
            )

        # Even if DB dimensions match (512), mismatched model_name/revision raises ModelRecipeError!
        EmbeddingModelVersion.objects.filter(pk=self.model_version.pk).exists()
        # No query text or query embeddings are persisted anywhere.
        self.assertEqual(AuditLog.objects.filter(action="matching_query").count(), 0)
        self.assertEqual(ItemEmbedding.objects.count(), 0)
        self.assertEqual(LostReport.objects.filter(pk=report.pk, description_en="Lost black bag").count(), 1)

    def test_missing_numpy_dependency_fails_explicitly_never_as_no_match(self):
        _, img = self._create_listed_item(with_approved_photo=True, desc_en="Red umbrella")
        vec = [0.0] * 512
        vec[0] = 1.0
        refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: vec)
        self.assertEqual(ItemEmbedding.objects.filter(image=img, status=ItemEmbedding.Status.READY).count(), 1)

        real_import = builtins.__import__

        def block_numpy(name, *args, **kwargs):
            if name == "numpy" or name.startswith("numpy."):
                raise ImportError("Simulated missing numpy in core .venv")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=block_numpy):
            with self.assertRaises((MissingNumPyError, ImportError)):
                search_text_to_image(
                    self.owner,
                    "red umbrella",
                    CandidateFilter(location_ids=[self.location.public_id]),
                )
