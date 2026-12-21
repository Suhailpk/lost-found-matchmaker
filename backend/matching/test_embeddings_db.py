"""PostgreSQL 16 integrity, concurrency, retention, and command tests (Phase 4.10)."""
from __future__ import annotations

import json
import math
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from claims import services as claim_services, verification
from claims.models import Claim, VerificationRisk
from inventory import image_services, lost_reports, publication, services as inv_services
from inventory.models import ItemImage
from inventory.test_item_images import ImageFixtures, picture
from matching.embeddings import (
    MAX_RETRY_ATTEMPTS,
    MISSING_INPUT_DIGEST,
    STALE_PENDING_TIMEOUT,
    commit_ready_embedding,
    get_fresh_ready_embeddings,
    get_valid_ready_embeddings,
    prepare_pending_embedding,
    reconcile_embeddings,
    record_embedding_failure,
    refresh_embeddings_for_model,
    register_model_version,
    select_eligible_images,
    validate_embedding_vector_values,
    validate_embeddings_compatible,
)
from matching.encoders import MissingMLDependencyError, ModelRecipe, ModelRecipeError
from matching.models import EmbeddingModelVersion, ItemEmbedding
from operations import holds, retention
from operations.policy import FOUND_PHOTO_DAYS
from organizations.models import Organization

User = get_user_model()


def _unit_vector(dim: int = 512, seed_idx: int = 0) -> list[float]:
    raw = [0.0] * dim
    raw[seed_idx % dim] = 3.0
    raw[(seed_idx + 1) % dim] = 4.0
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]


class EmbeddingDatabaseIntegrityTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()
        cls.owner = User.objects.create_user("emb_owner", "embowner@example.test", "pass-1234")
        cls.platform_admin = User.objects.create_user("emb_plat", "plat@example.test", "pass-1234")
        cls.model_version, _ = register_model_version()

    def setUp(self):
        self.use_private_storage()

    def _create_listed_item_with_image(self, *, desc_en="Black Nike backpack"):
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
        from io import BytesIO

        raw = image_services.add_found_image(
            actor=self.staff, organization_id=self.org.pk, item_id=item.pk, source=BytesIO(picture())
        )
        prepared = image_services.prepare_found_image_preview(
            actor=self.staff, organization_id=self.org.pk, image_id=raw.pk
        )
        img = image_services.approve_found_image(
            actor=self.staff,
            organization_id=self.org.pk,
            image_id=prepared.pk,
            preview_token=prepared.preview_token,
        )
        rev = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=item.public_id,
            description_en=desc_en,
            description_ml="കറുത്ത ബാഗ്",
            sensitive=False,
            reviewed=True,
        )
        publication.publish(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=item.public_id,
            revision=rev.revision,
            sensitive=False,
            reviewed=True,
        )
        item.refresh_from_db()
        img.refresh_from_db()
        return item, img

    def test_total_project_model_count_is_21_and_recipe_registration_is_immutable(self):
        app_labels = {"accounts", "organizations", "inventory", "claims", "audit", "operations", "matching"}
        project_models = [m for m in apps.get_models() if m._meta.app_label in app_labels]
        self.assertEqual(len(project_models), 21)

        # Idempotent second registration returns existing row
        mv2, created = register_model_version()
        self.assertFalse(created)
        self.assertEqual(mv2.pk, self.model_version.pk)

        # ORM save() rejects modifying registered recipe
        with self.assertRaises(ValidationError):
            mv2.dimensions = 768
            mv2.save()

        # Direct SQL UPDATE trigger also blocks recipe mutation
        with self.assertRaises(Exception):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(
                        "UPDATE matching_embeddingmodelversion SET dimensions = 768 WHERE id = %s",
                        [self.model_version.pk],
                    )

        # Incompatible recipe under same code rejected
        bad_recipe = ModelRecipe(
            recipe_version="4.8.0",
            code=self.model_version.code,
            model_name="other/model",
            model_revision="abc",
            image_encoder_id="a",
            text_encoder_id="b",
            artifact_dir="models/selected/clip-vit-b32-laion2b",
            artifact_sha256={"model.safetensors": "a" * 64},
            embedding_dimension=512,
            image_resolution=224,
            normalization_mean=(0.5, 0.5, 0.5),
            normalization_std=(0.5, 0.5, 0.5),
            max_token_length=77,
            device="cpu",
            numeric_dtype="float32",
            normalization="l2",
            license_name="MIT",
        )
        with self.assertRaises(ModelRecipeError):
            register_model_version(bad_recipe)

    def test_postgresql_direct_sql_vector_integrity_guards(self):
        _, img = self._create_listed_item_with_image()
        valid_vec = _unit_vector(512, 0)
        digest = "a" * 64
        rev_uuid = str(img.found_item.publication_review.revision)
        tok_uuid = str(img.preview_token)

        # Direct SQL bypass attempts must fail for all invalid shapes/values/statuses.
        invalid_sql_vectors = [
            "ARRAY[]::double precision[]",  # Empty array
            "ARRAY[[0.5, 0.5], [0.5, 0.5]]::double precision[]",  # 2-D array
            "'[2:513]={" + ",".join(["0.044194"] * 512) + "}'::double precision[]",  # Non-1-based PG array bounds
            "ARRAY[" + ",".join(["0.0"] * 512) + "]::double precision[]",  # All-zero vector
            "ARRAY[" + ",".join(["0.044194"] * 511) + "]::double precision[]",  # Wrong length 511
            "ARRAY[NULL::double precision, " + ",".join(["0.0"] * 511) + "]",  # NULL element
            "ARRAY['NaN'::double precision, " + ",".join(["0.0"] * 511) + "]",  # NaN
            "ARRAY['Infinity'::double precision, " + ",".join(["0.0"] * 511) + "]",  # +Infinity
            "ARRAY['-Infinity'::double precision, " + ",".join(["0.0"] * 511) + "]",  # -Infinity
        ]
        for expr in invalid_sql_vectors:
            with self.subTest(expr=expr[:40]):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        with connection.cursor() as cur:
                            cur.execute(
                                f"""
                                INSERT INTO matching_itemembedding
                                    (image_id, model_version_id, input_digest, publication_revision, preview_token,
                                     vector, status, generated_at, attempts, failure_code, created_at, updated_at)
                                VALUES
                                    (%s, %s, %s, %s, %s, {expr}, 'ready', NOW(), 1, '', NOW(), NOW())
                                """,
                                [img.pk, self.model_version.pk, digest, rev_uuid, tok_uuid],
                            )

        # Invalid status/vector combination (pending with vector or ready with failure_code)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ItemEmbedding.objects.create(
                    image=img,
                    model_version=self.model_version,
                    input_digest=digest,
                    publication_revision=img.found_item.publication_review.revision,
                    preview_token=img.preview_token,
                    vector=valid_vec,
                    status=ItemEmbedding.Status.PENDING,
                )

        # Valid insertion succeeds once, duplicate (image, model_version) fails UniqueConstraint
        ItemEmbedding.objects.create(
            image=img,
            model_version=self.model_version,
            input_digest=digest,
            publication_revision=img.found_item.publication_review.revision,
            preview_token=img.preview_token,
            vector=valid_vec,
            status=ItemEmbedding.Status.READY,
            generated_at=timezone.now(),
            attempts=1,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ItemEmbedding.objects.create(
                    image=img,
                    model_version=self.model_version,
                    input_digest=digest,
                    publication_revision=img.found_item.publication_review.revision,
                    preview_token=img.preview_token,
                    vector=valid_vec,
                    status=ItemEmbedding.Status.READY,
                    generated_at=timezone.now(),
                    attempts=1,
                )

        # Service-level validation catches bad L2 norm even if all components are finite
        with self.assertRaises(Exception):
            validate_embedding_vector_values([2.0] * 512, expected_dimensions=512)

        # Direct PROTECT blocks naive deletion of ItemImage or EmbeddingModelVersion
        with self.assertRaises(ProtectedError):
            img.delete()
        with self.assertRaises(ProtectedError):
            self.model_version.delete()

    def test_eligibility_exclusion_and_private_owner_images_never_embedded(self):
        # Held item, owner lost report photo, unapproved preview, private org all excluded.
        from io import BytesIO

        # 1) Unapproved held item photo
        raw_held = image_services.add_found_image(
            actor=self.staff, organization_id=self.org.pk, item_id=self.item.pk, source=BytesIO(picture())
        )
        image_services.prepare_found_image_preview(actor=self.staff, organization_id=self.org.pk, image_id=raw_held.pk)

        # 2) Owner lost report photo (must NEVER enter public gallery embeddings!)
        report = lost_reports.create_lost_report(
            actor=self.owner, category_id=self.item.category.pk, description_en="Lost bag"
        )
        owner_img = image_services.add_lost_image(actor=self.owner, report_id=report.pk, source=BytesIO(picture()))

        # 3) One eligible listed item photo
        listed_item, ok_img = self._create_listed_item_with_image()

        # 4) Inactive/opted-out org photo
        priv_org = Organization.objects.create(
            name="Private Org", slug="priv-emb-org", status=Organization.Status.ACTIVE, public_catalog_enabled=False
        )
        priv_loc = priv_org.locations.create(code="ploc", name="Priv", public_label="Priv")
        priv_admin = User.objects.create_user("priv_adm", "pa@example.test", "pass-1234")
        priv_org.memberships.create(user=priv_admin, role="org_admin")

        eligible_ids = list(select_eligible_images().values_list("pk", flat=True))
        self.assertEqual(eligible_ids, [ok_img.pk])
        self.assertNotIn(raw_held.pk, eligible_ids)
        self.assertNotIn(owner_img.pk, eligible_ids)

        # Run refresh_embeddings dry-run and actual generation
        dry = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 1), dry_run=True)
        self.assertTrue(dry.dry_run)
        self.assertEqual(dry.eligible_count, 1)
        self.assertEqual(ItemEmbedding.objects.count(), 0)

        run1 = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 1))
        self.assertEqual(run1.encoded_ready_count, 1)
        self.assertEqual(ItemEmbedding.objects.count(), 1)
        self.assertEqual(get_valid_ready_embeddings(self.model_version).count(), 1)

        # Repeat run reuses unchanged ready vector
        run2 = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 2))
        self.assertEqual(run2.already_ready_count, 1)
        self.assertEqual(run2.encoded_ready_count, 0)

        # Deactivate org catalog -> valid ready query immediately excludes it even before reconciliation
        self.org.public_catalog_enabled = False
        self.org.save(update_fields=["public_catalog_enabled"])
        self.assertEqual(get_valid_ready_embeddings(self.model_version).count(), 0)

        rec = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 2), reconcile_only=True)
        self.assertEqual(rec.stale_reconciled_count, 1)
        self.org.public_catalog_enabled = True
        self.org.save(update_fields=["public_catalog_enabled"])

    def test_failed_retry_backoff_interrupted_pending_and_multi_version_isolation(self):
        _, img = self._create_listed_item_with_image()

        # Simulate inference error -> failed with backoff
        def broken_encoder(_bytes):
            raise MissingMLDependencyError("No torch")

        res1 = refresh_embeddings_for_model(self.model_version, encode_fn=broken_encoder)
        self.assertEqual(res1.failed_count, 1)
        row = ItemEmbedding.objects.get(image=img, model_version=self.model_version)
        self.assertEqual(row.status, ItemEmbedding.Status.FAILED)
        self.assertEqual(row.failure_code, "missing_ml_dependency")
        self.assertEqual(row.attempts, 1)
        self.assertIsNotNone(row.retry_after)

        # Immediate rerun without retry flag honors backoff
        res2 = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 3))
        self.assertEqual(res2.skipped_backoff_or_locked_count, 1)

        # Explicit retry succeeds
        res3 = refresh_embeddings_for_model(
            self.model_version, encode_fn=lambda b: _unit_vector(512, 3), retry_failed=True
        )
        self.assertEqual(res3.encoded_ready_count, 1)
        row.refresh_from_db()
        self.assertEqual(row.status, ItemEmbedding.Status.READY)
        self.assertEqual(row.failure_code, "")

        # Register a second synthetic model version -> does not overwrite v1!
        mv_alt = EmbeddingModelVersion.objects.create(
            code="synthetic-alt-256",
            model_name="synthetic/alt",
            model_revision="rev2",
            artifact_digest="b" * 64,
            artifact_manifest={"note": "synthetic test"},
            preprocessing_version="img:4.9.0",
            dimensions=256,
            numeric_dtype="float32",
            normalization="l2",
        )
        run_alt = refresh_embeddings_for_model(mv_alt, encode_fn=lambda b: _unit_vector(256, 4))
        self.assertEqual(run_alt.encoded_ready_count, 1)
        self.assertEqual(ItemEmbedding.objects.filter(image=img).count(), 2)
        self.assertEqual(len(ItemEmbedding.objects.get(image=img, model_version=mv_alt).vector), 256)
        self.assertEqual(len(ItemEmbedding.objects.get(image=img, model_version=self.model_version).vector), 512)

        # Interrupted stale pending job recovery
        ItemEmbedding.objects.filter(pk=row.pk).update(
            status=ItemEmbedding.Status.PENDING,
            vector=None,
            generated_at=None,
            updated_at=timezone.now() - STALE_PENDING_TIMEOUT - timedelta(minutes=1),
        )
        rec = reconcile_embeddings(self.model_version)
        self.assertEqual(rec.interrupted_pending, 1)
        row.refresh_from_db()
        self.assertEqual(row.status, ItemEmbedding.Status.FAILED)
        self.assertEqual(row.failure_code, "interrupted_pending")

    def test_management_command_dry_run_and_register_only(self):
        out_reg = StringIO()
        call_command("refresh_embeddings", "--register-recipe-only", stdout=out_reg)
        reg_payload = json.loads(out_reg.getvalue())
        self.assertEqual(reg_payload["recipe_code"], "clip-vit-b32-laion2b-fp32")

        out_dry = StringIO()
        call_command("refresh_embeddings", "--dry-run", stdout=out_dry)
        dry_payload = json.loads(out_dry.getvalue())
        self.assertTrue(dry_payload["dry_run"])

    def test_retention_and_dispute_hold_protect_and_purge_embeddings(self):
        item, img = self._create_listed_item_with_image()
        refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 5))
        emb = ItemEmbedding.objects.get(image=img, model_version=self.model_version)

        # Fulfill a claim + return/close item past retention period, WITH an active dispute hold.
        claim = claim_services.submit_claim(actor=self.owner, found_item_id=item.pk)
        claim_services.add_claim_evidence(actor=self.owner, claim_id=claim.pk, statement="My bag")
        verification.start_claim_review(
            actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk, risk_level=VerificationRisk.ORDINARY
        )
        verification.approve_claim(actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk, notes="OK")
        item.refresh_from_db()
        # Claim approval reserves item -> immediately ineligible for valid ready embeddings!
        self.assertEqual(get_valid_ready_embeddings(self.model_version).count(), 0)

        # Manually advance item status to returned and age timestamps inside test
        from claims import handover as handover_svc

        h = handover_svc.schedule_handover(
            actor=self.staff,
            organization_id=self.org.pk,
            claim_id=claim.pk,
            scheduled_for=None,
        )
        handover_svc.complete_handover(
            actor=self.staff,
            organization_id=self.org.pk,
            handover_id=h.pk,
            confirmed_recipient_id=self.owner.pk,
            acknowledged=True,
            observed_risk=VerificationRisk.ORDINARY,
        )
        hold = holds.set_item_hold(
            actor=self.unassigned_admin, organization_id=self.org.pk, item_public_id=item.public_id
        )

        future_now = timezone.now() + timedelta(days=FOUND_PHOTO_DAYS + 5)
        # Dispute hold blocks staging AND blocks direct SQL deletion of ItemEmbedding!
        self.assertFalse(retention.stage_found_photo(img.pk, future_now))
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("DELETE FROM matching_itemembedding WHERE id = %s", [emb.pk])

        # Release hold -> stage & purge succeeds cleanly, removing ItemEmbedding + ItemImage without ProtectedError!
        holds.set_item_hold(
            actor=self.unassigned_admin,
            organization_id=self.org.pk,
            item_public_id=item.public_id,
            release_id=hold.public_id,
        )
        self.assertTrue(retention.stage_found_photo(img.pk, future_now))
        self.assertTrue(image_services.purge_requested_image(img.pk, retention_now=future_now))
        self.assertFalse(ItemEmbedding.objects.filter(pk=emb.pk).exists())
        self.assertFalse(ItemImage.objects.filter(pk=img.pk).exists())

    def test_source_checksum_freshness_detects_silent_derivative_replacement(self):
        from django.core.files.base import ContentFile

        _, img_ok = self._create_listed_item_with_image(desc_en="Blue water bottle")
        _, img_mutated = self._create_listed_item_with_image(desc_en="Red folded umbrella")
        run = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 7))
        self.assertEqual(run.encoded_ready_count, 2)

        # Replace derivative file bytes on storage WITHOUT changing publication_revision or preview_token.
        storage = img_mutated.public_derivative.storage
        name = img_mutated.public_derivative.name
        storage.delete(name)
        storage.save(name, ContentFile(picture(color=(12, 180, 90))))

        # Bounded checksum verification detects silent replacement on img_mutated while keeping img_ok ready.
        fresh = get_fresh_ready_embeddings(self.model_version, image_ids=[img_ok.pk, img_mutated.pk])
        self.assertEqual([e.image_id for e in fresh.valid_embeddings], [img_ok.pk])
        self.assertEqual(fresh.stale_checksum_image_ids, (img_mutated.pk,))
        self.assertEqual(fresh.missing_derivative_image_ids, ())

        # Reconcile marks silent checksum mismatch STALE so retrieval/reindexing cannot serve old vector.
        rec = reconcile_embeddings(self.model_version)
        self.assertEqual(rec.marked_stale, 1)
        mutated_row = ItemEmbedding.objects.get(image=img_mutated, model_version=self.model_version)
        self.assertEqual(mutated_row.status, ItemEmbedding.Status.STALE)
        self.assertEqual(mutated_row.failure_code, "stale_digest")
        self.assertIsNone(mutated_row.vector)

        # Missing derivative on disk excludes img_ok before scoring without failing cleanly.
        img_ok.public_derivative.storage.delete(img_ok.public_derivative.name)
        fresh_after_del = get_fresh_ready_embeddings(self.model_version, image_ids=[img_ok.pk])
        self.assertEqual(fresh_after_del.valid_embeddings, ())
        self.assertEqual(fresh_after_del.missing_derivative_image_ids, (img_ok.pk,))

    def test_missing_file_retries_respect_backoff_max_attempts_and_source_recovery(self):
        from django.core.files.base import ContentFile

        _, img = self._create_listed_item_with_image(desc_en="Black leather satchel")
        raw_bytes = img.public_derivative.storage.open(img.public_derivative.name).read()
        img.public_derivative.storage.delete(img.public_derivative.name)

        t0 = timezone.now()
        run1 = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 1), now=t0)
        self.assertEqual(run1.failed_count, 1)
        row = ItemEmbedding.objects.get(image=img, model_version=self.model_version)
        self.assertEqual(row.status, ItemEmbedding.Status.FAILED)
        self.assertEqual(row.failure_code, "missing_derivative")
        self.assertEqual(row.input_digest, MISSING_INPUT_DIGEST)
        self.assertEqual(row.attempts, 1)
        first_retry_at = row.retry_after

        # Ordinary refresh during backoff MUST NOT increment attempts or overwrite retry_after.
        run_backoff = refresh_embeddings_for_model(
            self.model_version, encode_fn=lambda b: _unit_vector(512, 1), now=t0 + timedelta(seconds=10)
        )
        self.assertEqual(run_backoff.failed_count, 0)
        self.assertEqual(run_backoff.skipped_backoff_or_locked_count, 1)
        row.refresh_from_db()
        self.assertEqual(row.attempts, 1)
        self.assertEqual(row.retry_after, first_retry_at)

        # Exhaust attempts cleanly (up to MAX_RETRY_ATTEMPTS=5) via bounded retries.
        cur_t = t0
        for expected_attempt in range(2, MAX_RETRY_ATTEMPTS + 1):
            cur_t = row.retry_after + timedelta(seconds=1)
            res = refresh_embeddings_for_model(self.model_version, encode_fn=lambda b: _unit_vector(512, 1), now=cur_t)
            self.assertEqual(res.failed_count, 1)
            row.refresh_from_db()
            self.assertEqual(row.attempts, expected_attempt)

        self.assertEqual(row.attempts, MAX_RETRY_ATTEMPTS)
        self.assertIsNone(row.retry_after)

        # Both ordinary and retry_failed runs stay capped at MAX_RETRY_ATTEMPTS while file remains missing.
        res_cap_1 = refresh_embeddings_for_model(
            self.model_version, encode_fn=lambda b: _unit_vector(512, 1), now=cur_t + timedelta(days=2)
        )
        res_cap_2 = refresh_embeddings_for_model(
            self.model_version,
            encode_fn=lambda b: _unit_vector(512, 1),
            retry_failed=True,
            now=cur_t + timedelta(days=2),
        )
        self.assertEqual(res_cap_1.skipped_backoff_or_locked_count, 1)
        self.assertEqual(res_cap_2.skipped_backoff_or_locked_count, 1)
        row.refresh_from_db()
        self.assertEqual(row.attempts, MAX_RETRY_ATTEMPTS)

        # Genuine approved source restoration resets retry eligibility cleanly and encodes READY.
        img.public_derivative.storage.save(img.public_derivative.name, ContentFile(raw_bytes))
        res_recovered = refresh_embeddings_for_model(
            self.model_version, encode_fn=lambda b: _unit_vector(512, 8), now=cur_t + timedelta(days=2)
        )
        self.assertEqual(res_recovered.encoded_ready_count, 1)
        row.refresh_from_db()
        self.assertEqual(row.status, ItemEmbedding.Status.READY)
        self.assertEqual(row.attempts, 1)
        self.assertNotEqual(row.input_digest, MISSING_INPUT_DIGEST)

        # Mixed EmbeddingModelVersion rows sharing identical dimensions (512) are rejected together.
        mv_other = EmbeddingModelVersion.objects.create(
            code="synthetic-other-512",
            model_name="synthetic/other",
            model_revision="rev9",
            artifact_digest="c" * 64,
            artifact_manifest={"note": "recipe isolation"},
            preprocessing_version="img:4.9.0",
            dimensions=512,
            numeric_dtype="float32",
            normalization="l2",
        )
        refresh_embeddings_for_model(mv_other, encode_fn=lambda b: _unit_vector(512, 9))
        emb_other = ItemEmbedding.objects.get(image=img, model_version=mv_other)
        with self.assertRaises(ModelRecipeError):
            validate_embeddings_compatible([row, emb_other])


class EmbeddingConcurrencyRaceTests(ImageFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()
        self.use_private_storage()
        self.mv, _ = register_model_version()

        from io import BytesIO

        self.item = inv_services.receive_found_item(
            actor=self.staff,
            organization_id=self.org.pk,
            category_id=self.item.category.pk,
            custody_location_id=self.location.pk,
            received_at=timezone.now() - timedelta(days=1),
            found_location_id=self.location.pk,
            description_en="Black wallet",
            description_ml="കറുത്ത വാലറ്റ്",
        )
        raw = image_services.add_found_image(
            actor=self.staff, organization_id=self.org.pk, item_id=self.item.pk, source=BytesIO(picture())
        )
        prep = image_services.prepare_found_image_preview(
            actor=self.staff, organization_id=self.org.pk, image_id=raw.pk
        )
        self.img = image_services.approve_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=prep.pk, preview_token=prep.preview_token
        )
        rev = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            description_en="Black wallet",
            description_ml="കറുത്ത വാലറ്റ്",
            sensitive=False,
            reviewed=True,
        )
        publication.publish(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            revision=rev.revision,
            sensitive=False,
            reviewed=True,
        )

    def test_concurrent_workers_and_revocation_or_unpublish_during_inference(self):
        # Worker 1 starts snapshot -> pending
        state1, job1 = prepare_pending_embedding(self.img.pk, self.mv)
        self.assertEqual(state1, "pending")
        assert job1 is not None

        # Second worker sees inflight pending and backs off cleanly
        state2, job2 = prepare_pending_embedding(self.img.pk, self.mv)
        self.assertEqual(state2, "locked_or_inflight")
        self.assertIsNone(job2)

        # Simulate stale worker (attempts=1) vs newer recovered worker (attempts=2) that commits first
        state_rec, job_new = prepare_pending_embedding(self.img.pk, self.mv, recover_stale_pending=True)
        self.assertEqual(state_rec, "pending")
        assert job_new is not None
        self.assertEqual(commit_ready_embedding(job_new, _unit_vector(512, 9)), "ready")
        # Stale worker 1 tries to commit -> rejected as stale_superseded without overwriting newer vector!
        self.assertEqual(commit_ready_embedding(job1, _unit_vector(512, 1)), "stale_superseded")
        stored_vec = ItemEmbedding.objects.get(pk=job_new.embedding_id).vector
        self.assertAlmostEqual(stored_vec[9], _unit_vector(512, 9)[9], places=5)

        # Preview revocation during Step 2 inference must reject commit as stale
        self.img.refresh_from_db()
        image_services.revoke_found_image(actor=self.staff, organization_id=self.org.pk, image_id=self.img.pk)
        self.item.refresh_from_db()
        # Re-approve and re-publish so we test mid-inference revocation cleanly
        self.img.refresh_from_db()
        image_services.approve_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=self.img.pk, preview_token=self.img.preview_token
        )
        rev2 = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            description_en="Black updated leather wallet",
            description_ml="കറുത്ത വാലറ്റ്",
            sensitive=False,
            reviewed=True,
        )
        publication.publish(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            revision=rev2.revision,
            sensitive=False,
            reviewed=True,
        )
        state3, job3 = prepare_pending_embedding(self.img.pk, self.mv)
        self.assertEqual(state3, "pending")
        assert job3 is not None

        # Now revoke WHILE Step 2 inference is "running"
        image_services.revoke_found_image(actor=self.staff, organization_id=self.org.pk, image_id=self.img.pk)
        outcome = commit_ready_embedding(job3, _unit_vector(512, 2))
        self.assertEqual(outcome, "stale")
        row = ItemEmbedding.objects.get(pk=job3.embedding_id)
        self.assertEqual(row.status, ItemEmbedding.Status.STALE)
        self.assertIsNone(row.vector)

        # Inflight PENDING job must not be clobbered by a concurrent missing-file worker check.
        self.img.refresh_from_db()
        image_services.approve_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=self.img.pk, preview_token=self.img.preview_token
        )
        rev3 = publication.request_publication(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            description_en="Black leather satchel refreshed",
            description_ml="കറുത്ത വാലറ്റ്",
            sensitive=False,
            reviewed=True,
        )
        publication.publish(
            actor=self.staff,
            organization_id=self.org.pk,
            item_id=self.item.public_id,
            revision=rev3.revision,
            sensitive=False,
            reviewed=True,
        )
        state4, job4 = prepare_pending_embedding(self.img.pk, self.mv)
        self.assertEqual(state4, "pending")
        assert job4 is not None
        self.img.public_derivative.storage.delete(self.img.public_derivative.name)
        conc_state, conc_job = prepare_pending_embedding(self.img.pk, self.mv)
        self.assertEqual(conc_state, "locked_or_inflight")
        self.assertIsNone(conc_job)
        row.refresh_from_db()
        self.assertEqual(row.status, ItemEmbedding.Status.PENDING)
