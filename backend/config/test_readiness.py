"""Phase 3 acceptance paths using real commands, session requests and synthetic media."""
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from claims import handover, services as claims
from claims.models import Claim
from claims.tests import synthetic_png
from inventory import image_services, lost_reports, publication, services as intake
from inventory.models import Category, FoundItem
from operations.holds import set_item_hold
from operations.retention import retain_evidence
from organizations import services as tenants
from organizations.models import OrganizationMembership

from .test_operations import OperationsFixtures


class ReadinessTests(OperationsFixtures, TestCase):
    def setUp(self):
        self.use_private_roots()
        self.context = dict(actor=self.staff, organization_id=self.organization.pk)

    def receive(self, category=None, **overrides):
        return intake.receive_found_item(
            **(self.context | {"custody_location_id": self.custody.pk} | overrides),
            category_id=(category or self.category).pk, received_at=timezone.now(),
            description_en="Private intake text", found_location_hint="Private discovery hint",
        )

    def prepare(self, item):
        photo = image_services.add_found_image(**self.context, item_id=item.pk, source=BytesIO(synthetic_png()))
        preview = image_services.prepare_found_image_preview(**self.context, image_id=photo.pk)
        return image_services.approve_found_image(
            **self.context, image_id=photo.pk, preview_token=preview.preview_token,
        )

    def request_review(self, item):
        return publication.request_publication(
            **self.context, item_id=item.public_id, reviewed=True, description_en="Black backpack",
        )

    def test_sensitive_intake_to_elevated_release_with_distinct_authorities(self):
        item = self.receive()
        review = publication.request_publication(
            **self.context, item_id=item.public_id, reviewed=True, description_ml="പേഴ്സ്",
        )
        args = dict(item_id=item.public_id, revision=review.revision, organization_id=self.organization.pk)
        with self.assertRaises(PermissionDenied):
            publication.publish(actor=self.staff, reviewed=True, **args)
        publication.approve_photo_exception(actor=self.unassigned, reason="privacy", **args)
        publication.publish(actor=self.unassigned, reviewed=True, sensitive=True, **args)
        url = self.root + f"catalog/{item.public_id}/"
        listing = self.client.get(url).json()
        self.assertEqual(listing["description_ml"], "പേഴ്സ്")
        self.assertEqual(listing["previews"], [])
        self.assertNotIn("Private", str(listing))
        claim = self.submit(found_item_id=item.pk)
        self.add_evidence(claim, statement="Synthetic proof")
        self.start(claim, risk_level="elevated")
        with self.assertRaises(ValidationError):
            self.approve(claim)
        with self.assertRaises(PermissionDenied):
            self.verify_independently(claim, actor=self.staff)
        self.verify_independently(claim)
        self.approve(claim)
        self.assertEqual(self.client.get(url).status_code, 404)
        pickup = handover.schedule_handover(**self.context, claim_id=claim.pk)
        handover.complete_handover(
            **self.context, handover_id=pickup.pk, confirmed_recipient_id=self.owner.pk,
            acknowledged=True, observed_risk="elevated",
        )
        item.refresh_from_db()
        self.assertEqual(item.status, FoundItem.Status.RETURNED)
        self.assertEqual(AuditLog.objects.get(action=Action.HANDOVER_COMPLETED).subject_id, pickup.pk)

    def test_unpublication_preserves_pending_claim_and_evidence_across_fresh_review(self):
        item = self.receive(Category.objects.create(code="bag", name_en="Bag", publication_admin_required=False))
        self.prepare(item)
        args = dict(self.context, item_id=item.public_id)
        review = publication.publish(**args, revision=self.request_review(item).revision, reviewed=True)
        url = self.root + f"catalog/{item.public_id}/"
        old = self.client.get(url).json()["previews"][0]
        claim = self.submit(found_item_id=item.pk)
        proof = self.add_evidence(claim, statement="Synthetic contents")
        with self.assertRaises(ValidationError):
            publication.unpublish(**args, revision=review.revision, reason="")
        publication.unpublish(**args, revision=review.revision, reason="privacy")
        for path in (url, old):
            self.assertEqual(self.client.get(path).status_code, 404)
        publication.publish(**args, revision=self.request_review(item).revision, reviewed=True)
        current = self.client.get(url).json()["previews"][0]
        self.assertEqual(self.client.get(old).status_code, 404)
        self.assertEqual(self.client.head(current).status_code, 200)
        claim.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.SUBMITTED)
        self.assertEqual(claim.evidence.get().pk, proof.pk)

    def test_dispute_release_rechecks_actual_closure_and_removes_only_expired_proof(self):
        claim = self.submit()
        proof = self.add_evidence(claim, source=BytesIO(synthetic_png()))
        path = Path(proof.attachment.path)
        closed = claims.withdraw_claim(actor=self.owner, claim_id=claim.pk)
        due = closed.updated_at + timedelta(days=30)
        args = dict(actor=self.unassigned, organization_id=self.organization.pk, item_public_id=self.item.public_id)
        hold = set_item_hold(**args)
        self.assertFalse(retain_evidence(proof.pk, due))
        self.assertTrue(path.exists())
        set_item_hold(**args, release_id=hold.public_id)
        self.assertFalse(retain_evidence(proof.pk, due - timedelta(microseconds=1)))
        self.assertTrue(retain_evidence(proof.pk, due))
        self.assertFalse(path.exists())
        self.assertFalse(claim.evidence.exists())

    def test_same_account_two_tenants_keeps_admin_media_claim_export_and_history_separate(self):
        self.staff.is_staff = True
        self.staff.save(update_fields=["is_staff"])
        self.assign(self.staff, self.other_location)
        tenants.change_membership_role(
            actor=self.unassigned, organization_id=self.organization.pk,
            membership_id=self.assignment.membership_id, role=OrganizationMembership.Role.ADMIN,
        )
        other = self.receive(organization_id=self.other_org.pk, custody_location_id=self.other_location.pk)
        claim = self.submit()
        photo = self.prepare(self.item)
        client = self.client_for(self.staff)
        for org, expected in ((self.organization, self.item), (self.other_org, other)):
            items = client.get(self.root + self.staff_path("items/", org)).json()["results"]
            self.assertEqual([i["public_id"] for i in items], [str(expected.public_id)])
        admin_url = reverse("admin:organizations_organization_changelist")
        client.post(admin_url, {"action": "select_organization", "_selected_action": [self.other_org.pk], "index": "0"})
        listing = client.get(reverse("admin:inventory_founditem_changelist"))
        self.assertContains(listing, str(other.public_id))
        self.assertNotContains(listing, str(self.item.public_id))
        self.assertEqual(client.get(reverse("admin:audit_auditlog_changelist")).status_code, 403)
        for org, status in ((self.organization, 200), (self.other_org, 404)):
            self.assertEqual(client.get(self.root + self.staff_path(f"claims/{claim.public_id}/", org)).status_code, status)
            original = reverse("found-image-file", args=[org.public_id, photo.public_id, "original"])
            self.assertEqual(client.head(original).status_code, status)
            self.assertEqual(client.get(self.root + self.manage_path("audit/", org)).status_code, status)
            export = self.json_request(client, self.manage_path("inventory-export/", org), {})
            self.assertEqual(export.status_code, status)
            self.assertNotIn(str(other.public_id).encode(), export.content)
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])
        self.assertEqual(client.get(self.root + self.staff_path("items/")).status_code, 403)
        self.assertEqual(client.head(reverse("found-image-file", args=[
            self.organization.public_id, photo.public_id, "original",
        ])).status_code, 404)

    def test_pending_intake_and_unresolved_custody_prevent_closure(self):
        self.owner.user_permissions.add(Permission.objects.get(
            content_type__app_label="audit", codename="manage_platform_organizations",
        ))
        report = intake.submit_found_report(
            reporter=self.owner, organization_id=self.other_org.pk, intake_location_id=self.other_location.pk,
            category_id=self.category.pk, description_en="Bag", found_location_hint="Desk",
        )
        self.other_org.memberships.create(user=self.unassigned, role=OrganizationMembership.Role.ADMIN)
        for org, site in ((self.other_org, self.other_location), (self.organization, self.custody)):
            with self.assertRaises(ValidationError):
                tenants.set_location_active(actor=self.unassigned, organization_id=org.pk, location_id=site.pk,
                                            is_active=False)
            with self.assertRaises(ValidationError):
                tenants.change_organization_status(actor=self.owner, organization_id=org.pk, status="archived")
        self.assertFalse(AuditLog.objects.filter(action__in=[Action.LOCATION_DEACTIVATED, Action.ORGANIZATION_ARCHIVED]).exists())
        intake.reject_found_report(actor=self.other_staff, organization_id=self.other_org.pk, report_id=report.pk,
                                  reason="duplicate")
        tenants.set_location_active(actor=self.unassigned, organization_id=self.other_org.pk,
                                    location_id=self.other_location.pk, is_active=False)
        tenants.change_organization_status(actor=self.owner, organization_id=self.other_org.pk, status="archived")

    def test_noncanonical_location_code_is_a_validation_error(self):
        response = self.json_request(self.client_for(self.unassigned), self.manage_path("locations/"),
                                     {"code": "UPPER", "name": "Fixture"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.organization.locations.filter(code="UPPER").exists())

    def test_publication_scope_rechecks_admin_role_at_read_time(self):
        scope = publication.publication_scope(self.unassigned, self.organization.pk)
        self.assertTrue(scope.filter(pk=self.item.pk).exists())
        self.organization.memberships.filter(user=self.unassigned).update(is_active=False)
        self.assertFalse(scope.filter(pk=self.item.pk).exists())

    def test_queue_and_report_query_cost_does_not_grow_per_child(self):
        staff, owner = self.client_for(self.staff), self.client_for(self.owner)
        counts = []
        for location in (self.custody, self.destination, self.other_location):
            item = self.receive()
            self.prepare(item)
            self.request_review(item)
            lost_reports.select_lost_report_location(
                actor=self.owner, report_id=self.own_report.pk, location_id=location.pk,
            )
            with CaptureQueriesContext(connection) as queue:
                reviews = staff.get(self.root + self.staff_path("publication-reviews/")).json()["results"]
            with CaptureQueriesContext(connection) as detail:
                report = owner.get(self.root + f"owner/lost-reports/{self.own_report.public_id}/").json()
            self.assertEqual(len(reviews), len(report["locations"]))
            self.assertTrue(all(len(row["previews"]) == 1 for row in reviews))
            counts.append((len(queue), len(detail)))
        self.assertEqual(len(set(counts)), 1, counts)
