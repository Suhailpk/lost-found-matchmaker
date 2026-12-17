from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from claims import services as claim_services, verification
from organizations import services as org_services
from organizations.models import OrganizationMembership

from . import image_services, publication, services
from .authorization import public_found_items
from .models import FoundItem, PublicationReview
from .test_item_images import ImageFixtures


class PublicationFixtures(ImageFixtures):
    def decision(self, *, actor=None):
        return dict(actor=actor or self.staff, organization_id=self.org.pk, item_id=self.item.public_id)

    def photo(self):
        return self.approve(self.prepare(self.found_upload()))

    def request(self, **changes):
        return publication.request_publication(**(self.decision() | {
            "description_en": "Black bag", "reviewed": True,
        } | changes))

    def publish(self, review, **changes):
        return publication.publish(**(self.decision() | {"revision": review.revision, "reviewed": True} | changes))

    def unpublish(self, review, **changes):
        return publication.unpublish(**(self.decision() | {
            "revision": review.revision, "reason": "privacy",
        } | changes))

    def visible(self):
        return public_found_items().filter(pk=self.item.pk).exists()

    def tenant_admin(self):
        return self.decision(actor=self.unassigned_admin)


class PublicationTests(PublicationFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def setUp(self):
        self.use_private_storage()

    def test_ordinary_publication_requires_reviewed_description_and_stored_preview(self):
        with self.assertRaises(ValidationError):
            self.request(description_en="")
        with self.assertRaises(ValidationError):
            self.request(description_en="Call owner@example.test")
        with self.assertRaises(ValidationError):
            self.request(reviewed=False)
        review = self.request()
        with self.assertRaisesMessage(ValidationError, "approved preview photograph"):
            self.publish(review)
        image = self.photo()
        with self.assertRaisesMessage(ValidationError, "fresh review"):
            self.publish(review)
        review = self.request()
        photo_path = self.root / image.public_derivative.name
        content = photo_path.read_bytes()
        photo_path.unlink()
        with self.assertRaisesMessage(ValidationError, "missing"):
            self.publish(review)
        photo_path.write_bytes(content)
        self.publish(review)
        self.assertTrue(self.visible())
        self.publish(review)
        self.assertEqual(AuditLog.objects.filter(action=Action.ITEM_PUBLISHED).count(), 1)

    def test_admin_required_is_fail_closed_and_requires_independent_decision(self):
        self.item.category.publication_admin_required = True
        self.item.category.save(update_fields=["publication_admin_required"])
        self.photo()
        review = self.request(sensitive=False)
        self.assertTrue(review.sensitive)
        with self.assertRaises(PermissionDenied):
            self.publish(review)
        with self.assertRaises(ObjectDoesNotExist):
            self.publish(review, **(self.tenant_admin() | {"organization_id": self.other_org.pk, "actor": self.other_staff}),
                         sensitive=True)
        membership = self.org.memberships.get(user=self.staff)
        membership.role = OrganizationMembership.Role.ADMIN
        membership.save(update_fields=["role"])
        with self.assertRaises(PermissionDenied):
            self.publish(review, sensitive=True)
        self.publish(review, **self.tenant_admin(), sensitive=True)
        self.assertTrue(self.visible())

    def test_sensitive_exception_and_rejection_require_typed_reasons_and_are_audited(self):
        review = self.request(sensitive=True)
        with self.assertRaises(PermissionDenied):
            publication.approve_photo_exception(**self.decision(), revision=review.revision, reason="privacy")
        with self.assertRaises(ValidationError):
            publication.approve_photo_exception(**self.tenant_admin(), revision=review.revision, reason="")
        publication.reject_publication(**self.tenant_admin(), revision=review.revision, reason="incorrect_details")
        pending = self.request(sensitive=False, description_en="Dark bag")
        self.assertTrue(pending.sensitive)
        with self.assertRaises(ValidationError):
            self.publish(review, **self.tenant_admin(), sensitive=True)
        publication.approve_photo_exception(**self.tenant_admin(), revision=pending.revision, reason="privacy")
        self.prepare(self.found_upload())
        self.publish(pending, **self.tenant_admin(), sensitive=True)
        result = self.client.get(f"/api/v1/catalog/{self.item.public_id}/").json()
        self.assertEqual(result["previews"], [])
        self.assertTrue(AuditLog.objects.filter(action=Action.PUBLICATION_REJECTED).exists())
        self.assertTrue(AuditLog.objects.filter(action=Action.PHOTO_EXCEPTION_APPROVED).exists())

    def test_replacing_material_description_invalidates_revision_and_photo_exception(self):
        previous = self.request(sensitive=True)
        publication.approve_photo_exception(**self.tenant_admin(), revision=previous.revision, reason="privacy")
        updated = self.request(description_en="Different bag")
        self.assertNotEqual(updated.revision, previous.revision)
        self.assertIsNone(updated.exception_by_id)
        with self.assertRaises(ValidationError):
            self.publish(previous, **self.tenant_admin(), sensitive=True)
        with self.assertRaises(ValidationError):
            self.publish(updated, **self.tenant_admin(), sensitive=True)

    def test_catalog_scope_and_invalid_states(self):
        self.photo()
        review = self.request()
        for obj, values, error in [
            (self.org, {"status": "suspended"}, PermissionDenied),
            (self.org, {"public_catalog_enabled": False}, ValidationError),
            (self.location, {"is_active": False}, ObjectDoesNotExist),
            (self.assignment, {"is_active": False}, ObjectDoesNotExist),
            (self.item, {"status": "returned"}, ValidationError),
        ]:
            with self.subTest(values=values), transaction.atomic():
                type(obj).objects.filter(pk=obj.pk).update(**values)
                with self.assertRaises(error):
                    self.publish(review)
                transaction.set_rollback(True)
        self.assertFalse(self.visible())

    def test_reviewed_projection_and_old_preview_url_stay_private_on_republication(self):
        image = self.photo()
        review = self.publish(self.request())
        original = self.found_url(image, "original")
        old = reverse("public-item-image", args=[review.revision, image.public_id])
        self.assertEqual(self.client.get(original).status_code, 404)
        stream = self.client.get(old)
        self.assertIn("no-store", stream["Cache-Control"])
        self.assertTrue(b"".join(stream.streaming_content))
        result = self.client.get(f"/api/v1/catalog/{self.item.public_id}/").json()
        self.assertEqual(result["description_en"], "Black bag")
        self.assertEqual(set(result["location"]), {"label"})
        self.assertNotIn("Off-site", str(result))
        with self.assertRaises(ValidationError):
            self.unpublish(review, reason="")
        self.unpublish(review, **self.tenant_admin())
        self.assertEqual(self.client.get(old).status_code, 404)
        new = self.publish(self.request(description_en="Dark bag"))
        self.assertNotEqual(new.revision, review.revision)
        self.assertEqual(self.client.get(old).status_code, 404)
        with self.assertRaises(ValidationError):
            self.unpublish(review)
        self.assertTrue(AuditLog.objects.filter(action=Action.ITEM_REPUBLISHED).exists())

    def test_pending_claims_preserved_and_rejection_keeps_listing(self):
        self.photo()
        review = self.publish(self.request())
        claim = claim_services.submit_claim(actor=self.owner, found_item_id=self.item.pk)
        verification.start_claim_review(actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk, risk_level="ordinary")
        verification.reject_claim(actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk)
        self.assertTrue(self.visible())
        competing = claim_services.submit_claim(actor=self.other_staff, found_item_id=self.item.pk)
        self.unpublish(review)
        competing.refresh_from_db()
        self.assertEqual(competing.status, "submitted")
        self.assertFalse(self.visible())

    def test_postgres_blocks_raw_publish_and_material_review_or_preview_edits(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FoundItem.objects.filter(pk=self.item.pk).update(status="listed")
        image = self.photo()
        pending = self.request()
        with self.assertRaises(IntegrityError), transaction.atomic():
            FoundItem.objects.filter(pk=self.item.pk).update(status="listed")
        review = self.publish(pending)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PublicationReview.objects.filter(pk=review.pk).update(description_en="Unreviewed change")
        with self.assertRaises(IntegrityError), transaction.atomic():
            type(image).objects.filter(pk=image.pk).update(
                visibility="private", approved_at=None, approved_by=None,
            )

    def test_failed_audit_rolls_back_and_retry_is_clean(self):
        self.photo()
        review = self.request()
        with patch("inventory.publication._audit", side_effect=RuntimeError("synthetic failure")):
            with self.assertRaises(RuntimeError):
                self.publish(review)
        review.refresh_from_db()
        self.assertEqual(review.state, "pending")
        self.assertFalse(self.visible())
        self.publish(review)
        self.assertTrue(self.visible())

    def test_admin_and_api_require_csrf_scope_and_current_role(self):
        image = self.photo()
        review = self.request(sensitive=True)
        actor = self.unassigned_admin
        actor.is_staff = True
        actor.save(update_fields=["is_staff"])
        admin = Client(enforce_csrf_checks=True)
        admin.force_login(actor)
        csrf = admin.get("/api/v1/csrf/").json()["csrf_token"]
        session = admin.session
        session["operations_organization"] = self.org.pk
        session.save()
        admin_url = reverse("admin:inventory_publication_review", args=[self.item.public_id])
        listing = admin.get(admin_url)
        self.assertContains(listing, "Black bag")
        self.assertNotContains(listing, "Off-site")
        preview_url = reverse("publication-review-preview", args=[self.org.public_id, self.item.public_id, image.public_id])
        photo = admin.get(preview_url)
        self.assertEqual(photo.status_code, 200)
        self.assertTrue(b"".join(photo.streaming_content))
        self.assertEqual(Client().get(preview_url).status_code, 404)
        self.assertEqual(admin.get(self.found_url(image, "original")).status_code, 404)
        path = f"/api/v1/staff/{self.org.public_id}/items/{self.item.public_id}/publication/"
        self.assertEqual(admin.get(path).json()["state"], "pending")
        self.assertEqual(admin.post(path + "approve/", {}, content_type="application/json").status_code, 403)
        self.assertEqual(admin.post(admin_url, {"action": "approve"}).status_code, 403)
        form = {"action": "approve", "reviewed": "on", "revision": str(review.revision)}
        self.assertEqual(admin.post(admin_url, form, HTTP_X_CSRFTOKEN=csrf).status_code, 302)
        self.assertTrue(self.visible())
        form = {"action": "unpublish", "reason": "privacy", "revision": str(review.revision)}
        self.assertEqual(admin.post(admin_url, form, HTTP_X_CSRFTOKEN=csrf).status_code, 302)
        self.assertFalse(self.visible())


class PublicationConcurrencyTests(PublicationFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()
        self.use_private_storage()

    def race(self, first, second, *, second_errors=(ValidationError,)):
        first_ready, second_started, finish = Event(), Event(), Event()
        second_pid = []

        def hold_first():
            try:
                with transaction.atomic():
                    result = first()
                    first_ready.set()
                    if not finish.wait(timeout=10):
                        raise TimeoutError
                    return result
            finally:
                connections.close_all()

        def run_second():
            try:
                connection.ensure_connection()
                second_pid.append(connection.connection.info.backend_pid)
                second_started.set()
                return second()
            except second_errors as error:
                return error
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            left = executor.submit(hold_first)
            try:
                self.assertTrue(first_ready.wait(timeout=10), left.exception(timeout=1) if left.done() else "")
                right = executor.submit(run_second)
                self.assertTrue(second_started.wait(timeout=10))
                deadline = monotonic() + 5
                with connection.cursor() as cursor:
                    while True:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s)) > 0", [second_pid[0]])
                        if cursor.fetchone()[0]:
                            break
                        if right.done() or monotonic() >= deadline:
                            self.fail("The concurrent operation did not wait for the first transaction.")
                        sleep(0.02)
            finally:
                finish.set()
            return left.result(timeout=10), right.result(timeout=10)

    def test_duplicate_requests_and_publications_emit_one_event_each(self):
        self.photo()
        first, second = self.race(self.request, self.request)
        self.assertEqual(first.revision, second.revision)
        self.race(lambda: self.publish(first), lambda: self.publish(first))
        self.assertEqual(AuditLog.objects.filter(action=Action.PUBLICATION_REQUESTED).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=Action.ITEM_PUBLISHED).count(), 1)

    def test_publication_then_concurrent_unpublication_is_consistent(self):
        self.photo()
        review = self.request()
        self.race(lambda: self.publish(review), lambda: self.unpublish(review))
        self.assertFalse(self.visible())
        self.assertEqual(AuditLog.objects.filter(action=Action.ITEM_UNPUBLISHED).count(), 1)

    def test_custody_transfer_first_requires_fresh_review(self):
        self.photo()
        review = self.request()
        site = self.org.locations.create(code="second", name="Second")
        self.org.staff_location_assignments.create(membership=self.membership, location=site)
        _, denied = self.race(
            lambda: services.transfer_custody(
                actor=self.staff, organization_id=self.org.pk, item_id=self.item.pk, destination_location_id=site.pk,
            ),
            lambda: self.publish(review),
        )
        self.assertIsInstance(denied, ValidationError)
        self.assertFalse(self.visible())

    def test_revocation_first_prevents_publication(self):
        self.photo()
        review = self.request()
        _, denied = self.race(
            lambda: org_services.set_assignment_active(
                actor=self.unassigned_admin, organization_id=self.org.pk, assignment_id=self.assignment.pk, is_active=False,
            ),
            lambda: self.publish(review), second_errors=(ObjectDoesNotExist, PermissionDenied),
        )
        self.assertIsInstance(denied, (ObjectDoesNotExist, PermissionDenied))

    def test_photo_removal_first_prevents_stale_publication(self):
        image = self.photo()
        review = self.request()
        _, denied = self.race(
            lambda: image_services.request_found_image_deletion(
                actor=self.staff, organization_id=self.org.pk, image_id=image.pk,
            ),
            lambda: self.publish(review),
        )
        self.assertIsInstance(denied, ValidationError)
        self.assertFalse(self.visible())

    def test_ownership_approval_first_cannot_be_undone_by_unpublication(self):
        self.photo()
        review = self.publish(self.request())
        claim = claim_services.submit_claim(actor=self.owner, found_item_id=self.item.pk)
        claim_services.add_claim_evidence(actor=self.owner, claim_id=claim.pk, statement="Synthetic evidence")
        args = dict(actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk)
        verification.start_claim_review(**args, risk_level="ordinary")
        _, denied = self.race(lambda: verification.approve_claim(**args), lambda: self.unpublish(review))
        self.assertIsInstance(denied, ValidationError)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.RESERVED)

    def test_unpublication_first_prevents_waiting_approval(self):
        self.photo()
        review = self.publish(self.request())
        claim = claim_services.submit_claim(actor=self.owner, found_item_id=self.item.pk)
        claim_services.add_claim_evidence(actor=self.owner, claim_id=claim.pk, statement="Synthetic evidence")
        args = dict(actor=self.staff, organization_id=self.org.pk, claim_id=claim.pk)
        verification.start_claim_review(**args, risk_level="ordinary")
        _, denied = self.race(lambda: self.unpublish(review), lambda: verification.approve_claim(**args))
        self.assertIsInstance(denied, ValidationError)
        self.item.refresh_from_db()
        claim.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.HELD)
        self.assertEqual(claim.status, "under_review")
        self.assertFalse(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).exists())

    def test_location_closure_waits_for_intake_and_cannot_strand_it(self):
        site = self.org.locations.create(code="annex", name="Annex")
        self.org.staff_location_assignments.create(membership=self.assignment.membership, location=site)
        item, denied = self.race(
            lambda: services.receive_found_item(
                actor=self.staff, organization_id=self.org.pk, custody_location_id=site.pk,
                category_id=self.item.category_id, received_at=timezone.now(), description_en="Bag",
            ),
            lambda: org_services.set_location_active(
                actor=self.unassigned_admin, organization_id=self.org.pk, location_id=site.pk, is_active=False,
            ),
        )
        self.assertIsInstance(denied, ValidationError)
        self.assertEqual(item.custody_location_id, site.pk)
        site.refresh_from_db()
        self.assertTrue(site.is_active)
        self.assertFalse(AuditLog.objects.filter(action=Action.LOCATION_DEACTIVATED).exists())

    def test_catalog_disable_first_prevents_publication(self):
        self.photo()
        review = self.request()
        _, denied = self.race(
            lambda: org_services.set_public_catalog(actor=self.unassigned_admin, organization_id=self.org.pk, enabled=False),
            lambda: self.publish(review),
        )
        self.assertIsInstance(denied, ValidationError)
        self.assertFalse(self.visible())
