import csv
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError, call_command
from django.db import DatabaseError, IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from claims.models import Claim, ClaimEvidence, VerificationLog
from claims.tests import synthetic_png
from config.test_operations import OperationsFixtures
from inventory import image_services
from inventory.models import FoundItem, ItemImage, LostReport

from .api import csv_cell
from .holds import set_item_hold, set_owner_report_hold
from .models import DisputeHold
from .policy import set_tenant_retention
from .retention import due_evidence, retain_closed_report, retain_found_photo, stage_evidence, stage_found_photo
from .search import catalog_keyword_candidates


class RetentionFixtures(OperationsFixtures):
    def close_claim(self, *, age=30, with_file=False, linked=False):
        claim = self.submit(lost_report_id=self.own_report.pk if linked else None)
        evidence = self.add_evidence(
            claim, statement="Synthetic ownership proof", source=BytesIO(synthetic_png()) if with_file else None,
        )
        Claim.objects.filter(pk=claim.pk).update(status=Claim.Status.WITHDRAWN, updated_at=self.now - timedelta(days=age))
        return claim, evidence

    def hold_item(self, *, release_id=None):
        return set_item_hold(
            actor=self.unassigned, organization_id=self.organization.pk, item_public_id=self.item.public_id,
            release_id=release_id,
        )

    def found_photo(self):
        return image_services.add_found_image(
            actor=self.staff, organization_id=self.organization.pk, item_id=self.item.pk, source=BytesIO(synthetic_png()),
        )


class RetentionTests(RetentionFixtures, TestCase):
    def setUp(self):
        self.now = timezone.now()

    def test_cutoff_and_current_eligible_visibility(self):
        claim, evidence = self.close_claim()
        self.assertTrue(due_evidence(self.now).filter(pk=evidence.pk).exists())
        self.assertFalse(due_evidence(self.now - timedelta(microseconds=1)).filter(pk=evidence.pk).exists())
        client = self.client_for(self.owner)
        url = self.root + f"owner/claims/{claim.public_id}/evidence/"
        self.assertEqual(client.get(url).json()["count"], 0)
        hold = self.hold_item()
        self.assertEqual(client.get(url).json()["count"], 1)
        self.hold_item(release_id=hold.public_id)
        self.assertEqual(client.get(url).json()["count"], 0)

    def test_expired_attachment_route_and_staged_revocation(self):
        self.use_private_roots()
        claim, evidence = self.close_claim(with_file=True)
        owner = self.client_for(self.owner)
        path = self.root + f"owner/claims/{claim.public_id}/evidence/{evidence.public_id}/attachment/"
        self.assertEqual(owner.get(path).status_code, 404)
        hold = self.hold_item()
        stream = owner.get(path)
        self.assertEqual(stream.status_code, 200)
        list(stream.streaming_content)
        self.hold_item(release_id=hold.public_id)
        self.assertTrue(stage_evidence(evidence.pk, self.now))
        self.hold_item()
        self.assertEqual(owner.get(path).status_code, 404)
        self.assertTrue(Path(evidence.attachment.path).is_file())

    def test_legacy_image_purge_cannot_execute_an_automatic_retention_request(self):
        self.use_private_roots()
        image = self.found_photo()
        FoundItem.objects.filter(pk=self.item.pk).update(
            status=FoundItem.Status.RETURNED, updated_at=self.now - timedelta(days=90),
        )
        self.assertTrue(stage_found_photo(image.pk, self.now))
        call_command("purge_requested_item_images", stdout=StringIO())
        self.assertTrue(Path(image.original.path).is_file())
        self.assertTrue(retain_found_photo(image.pk, self.now))
        self.assertFalse(Path(image.original.path).exists())

    def test_hold_api_rejects_cross_tenant_and_uses_audited_service(self):
        admin = self.client_for(self.unassigned)
        staff = self.client_for(self.staff)
        path = f"items/{self.item.public_id}/dispute-holds/"
        self.assertEqual(self.json_request(staff, self.manage_path(path), {}).status_code, 404)
        self.assertEqual(self.json_request(admin, self.manage_path(path, self.other_org), {}).status_code, 404)
        result = self.json_request(admin, self.manage_path(path), {})
        self.assertEqual(result.status_code, 201)
        release = f"{path}{result.json()['public_id']}/release/"
        self.assertEqual(self.json_request(admin, self.manage_path(release), {}).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=Action.DISPUTE_HOLD_RELEASED, actor=self.unassigned).exists())

    def test_configured_floors_tenant_isolation_and_raw_range(self):
        values = {"actor": self.unassigned, "organization_id": self.organization.pk,
                  "evidence_retention_days": 20, "found_photo_retention_days": None}
        with self.assertRaises(ValidationError):
            set_tenant_retention(**values)
        with override_settings(OPERATIONAL_RETENTION_MINIMUM_DAYS={"evidence_retention_days": 20}):
            set_tenant_retention(**values)
            _, evidence = self.close_claim(age=20)
            self.assertTrue(due_evidence(self.now).filter(pk=evidence.pk).exists())
            with self.assertRaises(PermissionDenied):
                set_tenant_retention(**(values | {"organization_id": self.other_org.pk}))
            with self.assertRaises(PermissionDenied):
                set_tenant_retention(**(values | {"actor": self.staff}))
        self.assertFalse(due_evidence(self.now).filter(pk=evidence.pk).exists())
        self.other_org.refresh_from_db()
        self.assertIsNone(self.other_org.evidence_retention_days)
        with self.assertRaises(IntegrityError), transaction.atomic():
            type(self.organization).objects.filter(pk=self.organization.pk).update(evidence_retention_days=31)
        self.assertEqual(AuditLog.objects.filter(action=Action.RETENTION_POLICY_CHANGED).count(), 1)

    def test_dry_run_default_guard_and_idempotent_execution(self):
        _, evidence = self.close_claim()
        out = StringIO()
        call_command("process_retention", stdout=out, batch_size=1)
        self.assertIn("evidence due=1", out.getvalue())
        self.assertTrue(ClaimEvidence.objects.filter(pk=evidence.pk, deletion_requested_at__isnull=True).exists())
        with self.assertRaises(CommandError):
            call_command("process_retention", execute=True, stdout=StringIO())
        with override_settings(OPERATIONAL_RETENTION_EXECUTION_ENABLED=True):
            for processed in (1, 0):
                out = StringIO()
                call_command("process_retention", execute=True, stdout=out, batch_size=1)
                self.assertIn(f"evidence processed={processed}", out.getvalue())
        self.assertFalse(ClaimEvidence.objects.filter(pk=evidence.pk).exists())

    def test_attachment_retry_and_hold_between_preparation_and_purge(self):
        self.use_private_roots()
        _, evidence = self.close_claim(with_file=True)
        path = Path(evidence.attachment.path)
        self.assertTrue(stage_evidence(evidence.pk, self.now))
        hold = self.hold_item()
        with override_settings(OPERATIONAL_RETENTION_EXECUTION_ENABLED=True):
            out = StringIO()
            call_command("process_retention", execute=True, stdout=out)
            self.assertIn("evidence processed=0 skipped=1", out.getvalue())
            self.assertTrue(path.is_file())
            self.hold_item(release_id=hold.public_id)
            with patch.object(type(evidence.attachment.storage), "delete", side_effect=OSError("private fixture path")):
                out = StringIO()
                with self.assertRaises(CommandError):
                    call_command("process_retention", execute=True, stdout=out)
                self.assertNotIn("private fixture path", out.getvalue())
            self.assertTrue(ClaimEvidence.objects.filter(pk=evidence.pk, deletion_requested_at__isnull=False).exists())
            call_command("process_retention", execute=True, stdout=StringIO())
        self.assertFalse(path.exists())

    def test_multiple_holds_and_direct_deletion_protection(self):
        self.use_private_roots()
        _, evidence = self.close_claim()
        image = self.found_photo()
        image_services.request_found_image_deletion(actor=self.staff, organization_id=self.organization.pk, image_id=image.pk)
        first, second = self.hold_item(), self.hold_item()
        self.hold_item(release_id=first.public_id)
        self.hold_item(release_id=first.public_id)
        self.assertFalse(image_services.purge_requested_image(image.pk))
        with self.assertRaisesMessage(IntegrityError, "active dispute hold"), transaction.atomic():
            ClaimEvidence.objects.filter(pk=evidence.pk).delete()
        with self.assertRaisesMessage(IntegrityError, "active dispute hold"), transaction.atomic():
            ItemImage.objects.filter(pk=image.pk).delete()
        with self.assertRaises(DatabaseError), transaction.atomic():
            DisputeHold.objects.filter(pk=second.pk).delete()
        self.hold_item(release_id=second.public_id)
        self.assertTrue(image_services.purge_requested_image(image.pk))
        self.assertEqual(AuditLog.objects.filter(action=Action.DISPUTE_HOLD_RELEASED).count(), 2)

    def test_platform_report_hold_is_audited_and_protects_linked_claim_and_report(self):
        claim, evidence = self.close_claim(linked=True)
        LostReport.objects.filter(pk=self.own_report.pk).update(
            status=LostReport.Status.WITHDRAWN, updated_at=self.now - timedelta(days=90),
        )
        with self.assertRaises(PermissionDenied):
            set_owner_report_hold(actor=self.staff, report_public_id=self.own_report.public_id)
        self.staff.user_permissions.add(Permission.objects.get(codename="manage_owner_dispute_holds"))
        hold = set_owner_report_hold(actor=self.staff, report_public_id=self.own_report.public_id)
        self.assertEqual(hold.created_by, self.staff)
        self.assertFalse(stage_evidence(evidence.pk, self.now))
        self.assertFalse(retain_closed_report(self.own_report.pk, self.now))
        hold = set_owner_report_hold(actor=self.staff, report_public_id=self.own_report.public_id, release_id=hold.public_id)
        self.assertEqual(hold.released_by, self.staff)
        self.assertTrue(retain_closed_report(self.own_report.pk, self.now))
        self.own_report.refresh_from_db()
        self.assertIsNotNone(self.own_report.retention_redacted_at)
        self.assertEqual(self.own_report.description_en, "[retention redacted]")
        self.assertTrue(Claim.objects.filter(pk=claim.pk, lost_report=self.own_report).exists())

    def test_unreferenced_closed_report_and_photos_expire_at_platform_cutoff(self):
        self.use_private_roots()
        photo = image_services.add_lost_image(
            actor=self.owner, report_id=self.own_report.pk, source=BytesIO(synthetic_png()),
        )
        LostReport.objects.filter(pk=self.own_report.pk).update(
            status=LostReport.Status.WITHDRAWN, updated_at=self.now - timedelta(days=90),
        )
        self.assertFalse(retain_closed_report(self.own_report.pk, self.now - timedelta(microseconds=1)))
        self.assertTrue(retain_closed_report(self.own_report.pk, self.now))
        self.assertFalse(LostReport.objects.filter(pk=self.own_report.pk).exists())
        self.assertFalse(Path(photo.original.path).exists())

    def test_found_photo_effective_at_cutoff_and_audit_and_verification_remain_immutable(self):
        self.use_private_roots()
        image = self.found_photo()
        claim = self.review()
        self.approve(claim)
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.RETURNED, updated_at=self.now - timedelta(days=90))
        self.assertFalse(retain_found_photo(image.pk, self.now - timedelta(microseconds=1)))
        self.assertTrue(retain_found_photo(image.pk, self.now))
        for table in ("audit_auditlog", "claims_verificationlog"):
            with self.assertRaises(DatabaseError), transaction.atomic(), connections["default"].cursor() as cursor:
                cursor.execute(f"DELETE FROM {table}")
        self.assertTrue(VerificationLog.objects.filter(claim=claim).exists())

    def test_revocation_routes_recheck_membership_organization_custody_and_catalog(self):
        self.use_private_roots()
        image = self.found_photo()
        preview = image_services.prepare_found_image_preview(
            actor=self.staff, organization_id=self.organization.pk, image_id=image.pk,
        )
        image_services.approve_found_image(
            actor=self.staff, organization_id=self.organization.pk, image_id=image.pk, preview_token=preview.preview_token,
        )
        staff = self.client_for(self.staff)
        other = self.client_for(self.other_staff)
        review = self.publish_fixture(self.item, self.organization, self.staff, self.unassigned)
        private = reverse("found-image-file", args=[self.organization.public_id, image.public_id, "original"])
        public = reverse("public-item-image", args=[review.revision, image.public_id])
        for client, path in ((staff, private), (Client(), public)):
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            list(response.streaming_content)
        self.assertEqual(other.get(private).status_code, 404)
        org_model = type(self.organization)
        for model, obj, field, value, path, client in [
            (type(self.assignment), self.assignment, "is_active", False, private, staff),
            (type(self.assignment.membership), self.assignment.membership, "is_active", False, private, staff),
            (org_model, self.organization, "status", "suspended", private, staff),
            (org_model, self.organization, "status", "suspended", public, Client()),
            (org_model, self.organization, "public_catalog_enabled", False, public, Client()),
        ]:
            queryset = model.objects.filter(pk=obj.pk)
            queryset.update(**{field: value})
            self.assertEqual(client.get(path).status_code, 404)
            queryset.update(**{field: getattr(obj, field)})
        image_services.revoke_found_image(actor=self.staff, organization_id=self.organization.pk, image_id=image.pk)
        self.assertEqual(Client().get(public).status_code, 404)

    def test_export_is_audited_csrf_protected_scoped_and_formula_safe(self):
        self.organization.staff_location_assignments.create(
            membership=self.organization.memberships.get(user=self.unassigned), location=self.custody,
        )
        admin = self.client_for(self.unassigned)
        staff = self.client_for(self.staff)
        path = self.manage_path("inventory-export/")
        self.assertEqual(self.json_request(staff, path, {}).status_code, 404)
        self.assertEqual(self.json_request(admin, self.manage_path("inventory-export/", self.other_org), {}).status_code, 404)
        token = admin.defaults.pop("HTTP_X_CSRFTOKEN")
        self.assertEqual(self.json_request(admin, path, {}).status_code, 403)
        admin.defaults["HTTP_X_CSRFTOKEN"] = token
        response = self.json_request(admin, path, {})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        rows = list(csv.DictReader(StringIO(response.content.decode())))
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), {"status", "received_at", "public_id"})
        self.assertEqual(rows[0]["public_id"], str(self.item.public_id))
        self.assertEqual(AuditLog.objects.filter(action=Action.INVENTORY_EXPORTED).count(), 1)
        for value in ("=SUM(1)", " @test", "+1", "-1", "\tvalue"):
            self.assertEqual(csv_cell(value), "'" + value)

    def test_bilingual_keyword_evaluation_respects_normalization_and_visibility(self):
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD)
        # Seed a canonically decomposed reviewed description to exercise the search comparison.
        self.publish_fixture(self.item, self.organization, self.staff, self.unassigned,
                             description_en="Black backpack with red zip",
                             description_ml=unicodedata.normalize("NFD", "കോട്ട"))
        self.assertTrue(catalog_keyword_candidates("BLACK backpack").filter(pk=self.item.pk).exists())
        self.assertTrue(catalog_keyword_candidates("കോട്ട").filter(pk=self.item.pk).exists())
        self.assertFalse(catalog_keyword_candidates("കോട്ട", normalize=False).filter(pk=self.item.pk).exists())
        self.assertFalse(catalog_keyword_candidates("backpack zip").filter(pk=self.item.pk).exists())
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD)
        self.assertFalse(catalog_keyword_candidates("backpack").filter(pk=self.item.pk).exists())


class RetentionConcurrencyTests(RetentionFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()
        self.now = timezone.now()

    def test_cleanup_waits_for_concurrent_hold_and_preserves_data(self):
        _, evidence = self.close_claim()
        hold_created, release_transaction, cleanup_started = Event(), Event(), Event()

        def hold():
            try:
                with transaction.atomic():
                    self.hold_item()
                    hold_created.set()
                    if not release_transaction.wait(timeout=10):
                        raise TimeoutError
            finally:
                connections.close_all()

        def cleanup():
            try:
                cleanup_started.set()
                return stage_evidence(evidence.pk, self.now)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            holder = executor.submit(hold)
            self.assertTrue(hold_created.wait(timeout=10))
            cleaner = executor.submit(cleanup)
            try:
                self.assertTrue(cleanup_started.wait(timeout=10))
                self.assertFalse(cleaner.done())
            finally:
                release_transaction.set()
            holder.result(timeout=10)
            self.assertFalse(cleaner.result(timeout=10))
        evidence.refresh_from_db()
        self.assertIsNone(evidence.deletion_requested_at)
