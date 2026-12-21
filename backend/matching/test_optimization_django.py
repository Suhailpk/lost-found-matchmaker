"""Core Django & pure-Python optimization, caching, invalidation & safety tests (Phase 4.17).

Runs inside the ML-free `.venv` against PostgreSQL 16 (zero PyTorch/Transformers/NumPy required).
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from inventory import image_services, publication, services as inv_services
from inventory.models import Category
from inventory.test_item_images import picture
from matching.candidates import CandidateFilter, CandidateItem, CandidatePreview, CandidateSnapshot, EffectiveFilters
from matching.embeddings import (
    EmbeddingValidationError,
    register_model_version,
    validate_embedding_vector_values,
    verify_ready_embedding_source,
)
from matching.encoders import (
    ModelRecipe,
    clear_recipe_cache,
    compute_file_sha256,
    prewarm_shared_encoder_if_enabled,
)
from matching.keywords import (
    KEYWORDS_VERSION,
    MAX_KEYWORD_INDEX_CACHE,
    CandidateCorpus,
    KeywordIndex,
    clear_keyword_index_cache,
    corpus_fingerprint,
    get_keyword_index_cache_stats,
    get_or_fit_keywords,
)
from matching.models import ItemEmbedding
from matching.ranking import (
    DEFAULT_THRESHOLD_CONFIG_PATH,
    clear_threshold_policy_cache,
    load_threshold_policy,
)
from organizations.models import Organization, OrganizationMembership

User = get_user_model()


def _make_fake_snapshot(tag: str, description_en: str = "black leather wallet") -> CandidateSnapshot:
    loc_id = uuid4()
    item = CandidateItem(
        item_public_id=uuid4(),
        publication_revision=uuid4(),
        category_public_id=uuid4(),
        category_code="wallets",
        category_name_en="Wallets",
        category_name_ml="പേഴ്‌സ്",
        description_en=f"{description_en} {tag}",
        description_ml="കറുത്ത പേഴ്സ്",
        location_public_id=loc_id,
        location_label="Main Desk",
        found_on=None,
        has_photo_exception=False,
        previews=(),
    )
    eff = EffectiveFilters(
        location_ids=(loc_id,),
        category_id=None,
        found_from=None,
        found_until=None,
        include_unknown_dates=True,
        expanded=False,
        report_id=None,
    )
    return CandidateSnapshot(effective_filters=eff, candidates=(item,), notices=())


class CacheAndMetadataInvalidationTests(SimpleTestCase):
    def setUp(self) -> None:
        clear_keyword_index_cache()
        clear_threshold_policy_cache()
        clear_recipe_cache()

    def tearDown(self) -> None:
        clear_keyword_index_cache()
        clear_threshold_policy_cache()
        clear_recipe_cache()

    def test_keyword_index_cache_hit_miss_invalidation_and_lru_eviction(self) -> None:
        fit_calls = 0

        def _fake_fit(snapshot, *, word_ngram_range=(1, 2), char_ngram_range=(3, 5)):
            nonlocal fit_calls
            fit_calls += 1
            fp = corpus_fingerprint(snapshot)
            return KeywordIndex(
                corpus=CandidateCorpus(corpus_fingerprint=fp, documents=()),
                word_ngram_range=word_ngram_range,
                char_ngram_range=char_ngram_range,
                is_empty=True,
                fit_ms=1.0,
            )

        with patch("matching.keywords.fit_keywords", side_effect=_fake_fit):
            snap_a = _make_fake_snapshot("alpha")
            idx1 = get_or_fit_keywords(snap_a)
            idx2 = get_or_fit_keywords(snap_a)
            self.assertIs(idx1, idx2)
            self.assertEqual(fit_calls, 1)

            stats = get_keyword_index_cache_stats()
            self.assertEqual(stats["hits"], 1)
            self.assertEqual(stats["misses"], 1)

            # Description change produces a different corpus_fingerprint -> invalidation miss.
            snap_a_edited = CandidateSnapshot(
                effective_filters=snap_a.effective_filters,
                candidates=(
                    CandidateItem(
                        item_public_id=snap_a.candidates[0].item_public_id,
                        publication_revision=uuid4(),
                        category_public_id=snap_a.candidates[0].category_public_id,
                        category_code="wallets",
                        category_name_en="Wallets",
                        category_name_ml="പേഴ്‌സ്",
                        description_en="brown leather wallet alpha",
                        description_ml="തവിട്ട് പേഴ്സ്",
                        location_public_id=snap_a.candidates[0].location_public_id,
                        location_label="Main Desk",
                        found_on=None,
                        has_photo_exception=False,
                        previews=(CandidatePreview(uuid4(), uuid4(), 0),),
                    ),
                ),
                notices=(),
            )
            idx3 = get_or_fit_keywords(snap_a_edited)
            self.assertIsNot(idx1, idx3)
            self.assertEqual(fit_calls, 2)

            # Fill past MAX_KEYWORD_INDEX_CACHE and confirm bounded eviction.
            for idx_i in range(MAX_KEYWORD_INDEX_CACHE + 3):
                get_or_fit_keywords(_make_fake_snapshot(f"item-{idx_i}"))
            final_stats = get_keyword_index_cache_stats()
            self.assertEqual(final_stats["size"], MAX_KEYWORD_INDEX_CACHE)
            self.assertGreaterEqual(final_stats["evictions"], 3)

    def test_keyword_index_cache_is_thread_safe_under_concurrent_access(self) -> None:
        snaps = [_make_fake_snapshot(f"conc-{i}") for i in range(4)]

        def _fake_fit(snapshot, *, word_ngram_range=(1, 2), char_ngram_range=(3, 5)):
            fp = corpus_fingerprint(snapshot)
            return KeywordIndex(
                corpus=CandidateCorpus(corpus_fingerprint=fp, documents=()),
                word_ngram_range=word_ngram_range,
                char_ngram_range=char_ngram_range,
                is_empty=True,
                fit_ms=0.5,
            )

        errors: list[BaseException] = []
        results: list[str] = []
        lock = threading.Lock()

        def _worker(round_idx: int) -> None:
            try:
                snap = snaps[round_idx % len(snaps)]
                res = get_or_fit_keywords(snap)
                with lock:
                    results.append(res.corpus.corpus_fingerprint)
            except BaseException as exc:  # pragma: no cover - asserted empty
                with lock:
                    errors.append(exc)

        with patch("matching.keywords.fit_keywords", side_effect=_fake_fit):
            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(24)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 24)
        self.assertLessEqual(get_keyword_index_cache_stats()["size"], MAX_KEYWORD_INDEX_CACHE)

    def test_threshold_policy_cache_invalidates_immediately_on_file_edit(self) -> None:
        base_raw = json.loads(DEFAULT_THRESHOLD_CONFIG_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "thresholds_temp.json"
            cfg_path.write_text(json.dumps(base_raw), encoding="utf-8")

            p1 = load_threshold_policy(cfg_path, require_final_frozen=False)
            p2 = load_threshold_policy(cfg_path, require_final_frozen=False)
            self.assertIs(p1, p2)

            edited = dict(base_raw)
            edited["modes"] = json.loads(json.dumps(base_raw["modes"]))
            edited["modes"]["text"]["acceptance_threshold"] = 0.25
            cfg_path.write_text(json.dumps(edited), encoding="utf-8")

            p3 = load_threshold_policy(cfg_path, require_final_frozen=False)
            self.assertIsNot(p1, p3)
            self.assertEqual(p3.modes["text"].acceptance_threshold, 0.25)

    def test_model_recipe_cache_invalidates_immediately_on_file_edit(self) -> None:
        recipe_path = Path(__file__).resolve().parents[2] / "experiments" / "selected_model_recipe.json"
        base_raw = json.loads(recipe_path.read_text(encoding="utf-8"))
        digest_bin = compute_file_sha256(recipe_path)
        self.assertEqual(len(digest_bin), 64)

        with tempfile.TemporaryDirectory() as tmp:
            rec_file = Path(tmp) / "recipe.json"
            rec_file.write_text(json.dumps(base_raw), encoding="utf-8")
            r1 = ModelRecipe.from_json_file(rec_file)
            r2 = ModelRecipe.from_json_file(rec_file)
            self.assertIs(r1, r2)

            edited = dict(base_raw)
            edited["max_token_length"] = int(base_raw["max_token_length"])
            edited["code"] = f"{base_raw['code']}-v2"
            rec_file.write_text(json.dumps(edited), encoding="utf-8")

            r3 = ModelRecipe.from_json_file(rec_file)
            self.assertIsNot(r1, r3)
            self.assertEqual(r3.code, edited["code"])

    def test_prewarm_disabled_by_default_keeps_django_ml_free(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MATCHING_PREWARM_ON_STARTUP", None)
            self.assertFalse(prewarm_shared_encoder_if_enabled())

    def test_embedding_vector_validation_rejects_booleans_and_nonfinite(self) -> None:
        with self.assertRaises(EmbeddingValidationError):
            validate_embedding_vector_values([True] + [0.0] * 511, expected_dimensions=512)
        with self.assertRaises(EmbeddingValidationError):
            validate_embedding_vector_values([float("nan")] + [0.0] * 511, expected_dimensions=512)


class StreamingChecksumIntegrityTests(TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        troot = Path(self._tmp.name)
        self._override = override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-ev",
        )
        self._override.enable()
        self.addCleanup(self._override.disable)

        self.org = Organization.objects.create(
            name="Opt Org",
            slug=f"opt-{uuid4().hex[:6]}",
            status=Organization.Status.ACTIVE,
            public_catalog_enabled=True,
        )
        self.loc = self.org.locations.create(code="main", name="Main", public_label="Main Desk")
        self.staff = User.objects.create_user("opt_staff", "opt_staff@example.test", "pw")
        self.admin = User.objects.create_user("opt_admin", "opt_admin@example.test", "pw")
        m = self.org.memberships.create(user=self.staff, role=OrganizationMembership.Role.STAFF, is_active=True)
        self.org.memberships.create(user=self.admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
        self.org.staff_location_assignments.create(membership=m, location=self.loc, is_active=True)
        self.cat = Category.objects.create(code="opt_cat", name_en="Wallets", name_ml="പേഴ്സ്", is_active=True)
        self.mv, _ = register_model_version(ModelRecipe.from_json_file())

    def test_streaming_sha256_detects_same_size_tampering_and_missing_files_live(self) -> None:
        fi = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.cat.pk,
            custody_location_id=self.loc.pk,
            received_at=timezone.now() - timedelta(days=1),
            found_location_id=self.loc.pk,
            found_on=(timezone.now() - timedelta(days=2)).date(),
            description_en="black leather bifold wallet",
            description_ml="കറുത്ത പേഴ്സ്",
        )
        raw_img = picture(name="w.jpg", fmt="JPEG", color=(40, 40, 40))
        ri = image_services.add_found_image(
            actor=self.staff, organization_id=self.org.pk, item_id=fi.pk, source=BytesIO(raw_img)
        )
        pi = image_services.prepare_found_image_preview(actor=self.staff, organization_id=self.org.pk, image_id=ri.pk)
        img = image_services.approve_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=pi.pk, preview_token=pi.preview_token
        )
        rev = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=fi.public_id,
            description_en="black leather bifold wallet",
            description_ml="കറുത്ത പേഴ്സ്",
            sensitive=True,
            reviewed=True,
        )
        publication.publish(
            actor=self.admin,
            organization_id=self.org.pk,
            item_id=fi.public_id,
            revision=rev.revision,
            sensitive=True,
            reviewed=True,
        )
        img.refresh_from_db()
        fi.refresh_from_db()

        with img.public_derivative.open("rb") as fh:
            deriv_bytes = fh.read()
        import hashlib
        digest = hashlib.sha256(deriv_bytes).hexdigest()
        emb = ItemEmbedding.objects.create(
            image=img,
            model_version=self.mv,
            status=ItemEmbedding.Status.READY,
            generated_at=timezone.now(),
            input_digest=digest,
            publication_revision=fi.publication_review.revision,
            preview_token=img.preview_token,
            vector=[1.0] + [0.0] * (self.mv.dimensions - 1),
        )
        self.assertEqual(verify_ready_embedding_source(emb), (True, "ok"))

        # Overwrite derivative with identical byte length -> must be caught live immediately.
        deriv_path = Path(img.public_derivative.path)
        tampered = bytes([deriv_bytes[0] ^ 0xFF]) + deriv_bytes[1:]
        self.assertEqual(len(tampered), len(deriv_bytes))
        deriv_path.write_bytes(tampered)
        self.assertEqual(verify_ready_embedding_source(emb), (False, "stale_digest"))

        # Delete derivative file -> must report missing_derivative.
        deriv_path.unlink()
        self.assertEqual(verify_ready_embedding_source(emb), (False, "missing_derivative"))
