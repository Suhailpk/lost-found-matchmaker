"""PostgreSQL & Django authorization integration tests for Phase 4.7 keywords module."""
from __future__ import annotations

import builtins
import unicodedata
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import Category, ItemPrivateDetail
from inventory.test_item_images import ImageFixtures, picture
from matching.candidates import CandidateFilter, revalidate_candidates, select_candidates
from matching.keywords import (
    KeywordIndex,
    MissingMLDependencyError,
    StaleKeywordIndexError,
    build_candidate_corpus,
    corpus_fingerprint,
    fit_keywords,
    score_keywords,
    score_literal_baseline,
    verify_index_freshness,
)
from operations.search import catalog_keyword_candidates
from organizations.models import Organization

User = get_user_model()


class KeywordDjangoIntegrationTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.user = User.objects.create_user("kw_user", "kw@example.test", "pass-1234")
        cls.loc_a = cls.location

        cls.private_org = Organization.objects.create(
            name="Hidden Org", slug="hidden-org", status=Organization.Status.ACTIVE, public_catalog_enabled=False
        )
        cls.loc_hidden = cls.private_org.locations.create(code="hidden", name="Hidden Desk", public_label="Hidden")

        cls.cat_bag = cls.item.category
        cls.cat_wallet = Category.objects.create(
            code="wallets_kw", name_en="Wallet", name_ml="വാലറ്റ്", is_active=True, publication_admin_required=False
        )

    def setUp(self):
        self.use_private_storage()

    def _create_listed(
        self,
        *,
        desc_en: str = "Black Nike backpack with red zip",
        desc_ml: str = "ചുവന്ന സിപ്പുള്ള കറുത്ത ബാഗ്",
        cat=None,
        with_photo: bool = True,
    ):
        cat = cat or self.cat_bag
        item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=cat.pk,
            custody_location_id=self.loc_a.pk,
            received_at=timezone.now(),
            found_location_id=self.loc_a.pk,
            found_location_hint="SECRET_DRAWER_99",
            found_on=timezone.localdate(),
            description_en=f"SECRET_INTAKE {desc_en}",
            description_ml=desc_ml,
        )
        ItemPrivateDetail.objects.create(
            found_item=item,
            serial_number="SECRET_SERIAL_XYZ",
            verification_notes="SECRET_STAFF_NOTE SECRET_BANK_CARD_4111",
        )
        img = None
        if with_photo:
            raw = image_services.add_found_image(
                actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture())
            )
            prepared = image_services.prepare_found_image_preview(
                actor=self.staff, organization_id=self.org.pk, image_id=raw.pk
            )
            img = image_services.approve_found_image(
                actor=self.staff, organization_id=self.org.pk, image_id=prepared.pk, preview_token=prepared.preview_token
            )
            raw2 = image_services.add_found_image(
                actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture())
            )
            prep2 = image_services.prepare_found_image_preview(
                actor=self.staff, organization_id=self.org.pk, image_id=raw2.pk
            )
            image_services.approve_found_image(
                actor=self.staff, organization_id=self.org.pk, image_id=prep2.pk, preview_token=prep2.preview_token
            )

        review = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=item.public_id,
            description_en=desc_en,
            description_ml=desc_ml,
            sensitive=False,
            reviewed=True,
        )
        publication.publish(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=item.public_id,
            revision=review.revision,
            sensitive=False,
            reviewed=True,
        )
        item.refresh_from_db()
        return item, img

    def test_no_private_data_or_unpublished_items_enter_candidate_corpus(self):
        listed_item, img = self._create_listed()
        # Unpublished HELD item in same location must never enter CandidateCorpus.
        inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.cat_bag.pk,
            custody_location_id=self.loc_a.pk,
            received_at=timezone.now(),
            found_location_id=self.loc_a.pk,
            description_en="Held secret watch",
            description_ml="രഹസ്യ വാച്ച്",
        )

        snapshot = select_candidates(self.user, CandidateFilter(location_ids=(self.loc_a.public_id,)))
        corpus = build_candidate_corpus(snapshot)

        self.assertEqual([d.item_public_id for d in corpus.documents], [listed_item.public_id])
        indexed = corpus.documents[0].indexed_text_nfc
        for forbidden in (
            "secret_bank_card_4111",
            "secret_drawer_99",
            "secret_serial_xyz",
            "secret_staff_note",
            "secret_intake",
            "held secret watch",
            img.public_derivative.name.casefold(),
        ):
            self.assertNotIn(forbidden, indexed)

    def test_literal_baseline_parity_with_phase3_catalog_keyword_candidates(self):
        listed_item, _ = self._create_listed(
            desc_en="Rose umbrella wooden handle",
            desc_ml="റോസ് കുട",
        )
        snapshot = select_candidates(self.user, CandidateFilter(location_ids=(self.loc_a.public_id,)))
        corpus = build_candidate_corpus(snapshot)

        nfd_query = unicodedata.normalize("NFD", "റോസ് കുട")
        phase3_raw_ids = {item.public_id for item in catalog_keyword_candidates(nfd_query, normalize=False)}
        phase3_nfc_ids = {item.public_id for item in catalog_keyword_candidates(nfd_query, normalize=True)}

        raw_scores, nfc_scores = score_literal_baseline(nfd_query, corpus)
        kw_raw_ids = {uid for uid, s in raw_scores.items() if s > 0.0}
        kw_nfc_ids = {uid for uid, s in nfc_scores.items() if s > 0.0}

        self.assertEqual(kw_raw_ids, phase3_raw_ids)
        self.assertEqual(kw_nfc_ids, phase3_nfc_ids)
        self.assertIn(listed_item.public_id, kw_nfc_ids)

    def test_missing_ml_dependency_error_raised_cleanly_without_sklearn(self):
        self._create_listed()
        snapshot = select_candidates(self.user, CandidateFilter(location_ids=(self.loc_a.public_id,)))
        real_import = builtins.__import__

        def block_sklearn(name, globals=None, locals=None, fromlist=(), level=0):
            if name in {"sklearn", "numpy", "scipy"} or name.startswith("sklearn.") or name.startswith("scipy."):
                raise ImportError(f"Blocked {name}")
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=block_sklearn):
            with self.assertRaises(MissingMLDependencyError):
                fit_keywords(snapshot)

    def test_corpus_fingerprint_invalidates_on_unpublish_image_revoke_and_scope(self):
        item_photo, img = self._create_listed(desc_en="Black Nike backpack", desc_ml="കറുത്ത ബാഗ്")
        item_manual, _ = self._create_listed(desc_en="Brown leather wallet", desc_ml="തവിട്ട് വാലറ്റ്", cat=self.cat_wallet)
        snapshot_1 = select_candidates(self.user, CandidateFilter(location_ids=(self.loc_a.public_id,)))
        fp_1 = corpus_fingerprint(snapshot_1)
        corpus_1 = build_candidate_corpus(snapshot_1)

        idx_stub = KeywordIndex(
            corpus=corpus_1,
            word_ngram_range=(1, 2),
            char_ngram_range=(3, 5),
            is_empty=False,
            fit_ms=0.0,
        )
        self.assertTrue(verify_index_freshness(snapshot_1, idx_stub))

        # Revoking an image automatically hides item_photo -> revalidation drops it & invalidates index.
        image_services.revoke_found_image(actor=self.staff, organization_id=self.org.pk, image_id=img.pk)
        revalidated = revalidate_candidates(self.user, snapshot_1)
        self.assertEqual([c.item_public_id for c in revalidated.candidates], [item_manual.public_id])
        self.assertNotEqual(fp_1, corpus_fingerprint(revalidated))
        self.assertFalse(verify_index_freshness(revalidated, idx_stub))

        with self.assertRaises(StaleKeywordIndexError):
            score_keywords("backpack", idx_stub, snapshot=revalidated, method="literal_nfc")

        # Explicitly unpublishing item_manual removes remaining candidate & invalidates fingerprint.
        item_manual.publication_review.refresh_from_db()
        publication.unpublish(
            actor=self.unassigned_admin,
            organization_id=self.org.pk,
            item_id=item_manual.public_id,
            revision=item_manual.publication_review.revision,
            reason="privacy",
        )
        revalidated_2 = revalidate_candidates(self.user, revalidated)
        self.assertEqual(revalidated_2.candidates, ())
        self.assertFalse(verify_index_freshness(revalidated_2, idx_stub))

    def test_report_scope_blocks_implicit_expansion_during_corpus_build(self):
        listed_item, _ = self._create_listed()
        report = lost_reports.create_lost_report(
            actor=self.user,
            category_id=self.cat_bag.pk,
            description_en="Black backpack",
        )
        lost_reports.select_lost_report_location(
            actor=self.user, report_id=report.pk, location_id=self.loc_a.pk
        )
        lost_reports.open_lost_report(actor=self.user, report_id=report.pk)

        snapshot = select_candidates(
            self.user,
            CandidateFilter(location_ids=(self.loc_a.public_id,)),
            report_id=report.public_id,
        )
        self.assertFalse(snapshot.effective_filters.expanded)
        corpus = build_candidate_corpus(snapshot)
        self.assertEqual([d.item_public_id for d in corpus.documents], [listed_item.public_id])
