from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from claims.models import Claim, Handover
from claims.test_verification import VerificationFixtures
from claims.tests import synthetic_png
from inventory.models import Category, FoundItem, FoundReport
from organizations.models import Organization


class OperationsFixtures(VerificationFixtures):
    root = "/api/v1/"

    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def client_for(self, user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        response = client.get(self.root + "csrf/")
        self.assertEqual(response.status_code, 200)
        token = response.json()["csrf_token"]
        client.defaults["HTTP_X_CSRFTOKEN"] = token
        return client

    def json_request(self, client, path, values, method="post"):
        return getattr(client, method)(self.root + path, values, content_type="application/json")

    def staff_path(self, suffix, org=None):
        return f"staff/{(org or self.organization).public_id}/{suffix}"

    def manage_path(self, suffix, org=None):
        return f"organizations/{(org or self.organization).public_id}/manage/{suffix}"

    def use_private_roots(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=directory / "item-images", PRIVATE_CLAIM_EVIDENCE_ROOT=directory / "evidence",
        ))


class OperationsTests(OperationsFixtures, TestCase):
    def test_session_authentication_csrf_and_safe_methods(self):
        guest = Client(enforce_csrf_checks=True)
        self.assertEqual(guest.get(self.root + "owner/lost-reports/").status_code, 403)
        self.assertEqual(self.json_request(guest, "owner/claims/", {"found_item": str(self.item.public_id)}).status_code, 403)
        self.assertEqual(guest.get(self.root + "catalog/").status_code, 200)
        self.assertEqual(self.json_request(guest, "catalog/", {}).status_code, 405)
        owner = self.client_for(self.owner)
        data = {"category": str(self.category.public_id), "description_ml": "കൃത്രിമ വിവരണം"}
        token = owner.defaults.pop("HTTP_X_CSRFTOKEN")
        self.assertEqual(self.json_request(owner, "owner/lost-reports/", data).status_code, 403)
        owner.defaults["HTTP_X_CSRFTOKEN"] = token
        self.assertEqual(self.json_request(owner, "owner/lost-reports/", data).status_code, 201)
        self.assertEqual(self.json_request(owner, "catalog/", {}).status_code, 405)
        self.assertEqual(owner.head(self.root + "owner/lost-reports/").status_code, 200)

    def test_owner_scope_and_strict_input_fields(self):
        owner = self.client_for(self.owner)
        other = self.client_for(self.competitor)
        staff = self.client_for(self.staff)
        path = f"owner/lost-reports/{self.own_report.public_id}/"
        for client in (other, staff):
            self.assertEqual(client.get(self.root + path).status_code, 404)
            self.assertEqual(self.json_request(client, path, {"description_en": "Synthetic"}, "put").status_code, 404)
        links = path + f"locations/{self.other_location.public_id}/"
        self.assertEqual(self.json_request(owner, links, {"location_hint": "private fixture"}, "put").status_code, 204)
        self.assertEqual(self.json_request(owner, path + "state/", {"action": "open"}).status_code, 200)
        data = {"found_item": str(self.item.public_id), "lost_report": str(self.own_report.public_id)}
        self.assertEqual(self.json_request(owner, "owner/claims/", data | {"status": "approved"}).status_code, 400)
        self.assertEqual(self.json_request(other, "owner/claims/", data).status_code, 404)
        response = self.json_request(owner, "owner/claims/", data)
        self.assertEqual(response.status_code, 201)
        claim_id = response.json()["public_id"]
        staff_result = staff.get(self.root + self.staff_path(f"claims/{claim_id}/")).json()
        self.assertEqual(set(staff_result), {"public_id", "status", "created_at", "updated_at", "found_item"})
        self.assertEqual(other.get(self.root + f"owner/claims/{claim_id}/").status_code, 404)

    def test_staff_scope_rechecks_membership_assignment_and_tenant(self):
        staff = self.client_for(self.staff)
        other = self.client_for(self.other_staff)
        admin = self.client_for(self.unassigned)
        path = self.staff_path("items/")
        self.assertEqual(staff.get(self.root + path).json()["count"], 1)
        self.assertEqual(other.get(self.root + path).status_code, 404)
        self.assertEqual(admin.get(self.root + path).json()["count"], 0)
        self.assertEqual(staff.get(self.root + self.staff_path("items/", self.other_org)).status_code, 404)
        self.assignment.is_active = False
        self.assignment.save(update_fields=["is_active"])
        self.assertEqual(staff.get(self.root + path).json()["count"], 0)
        self.assignment.membership.is_active = False
        self.assignment.membership.save(update_fields=["is_active"])
        self.assertEqual(staff.get(self.root + path).status_code, 404)

    def test_admin_api_scope_and_write_service_audit(self):
        client = self.client_for(self.unassigned)
        staff = self.client_for(self.staff)
        location = str(self.custody.public_id)
        self.assertEqual(staff.get(self.root + self.manage_path("memberships/")).status_code, 404)
        self.assertEqual(client.get(self.root + self.manage_path("memberships/", self.other_org)).status_code, 404)
        for path in ("assignments/", f"locations/{self.other_location.public_id}/active/"):
            data = {"is_active": False}
            if path == "assignments/":
                data |= {"username": self.staff.username, "location": str(self.other_location.public_id)}
            self.assertEqual(self.json_request(client, self.manage_path(path), data, "put").status_code, 404)
        self.assertEqual(self.json_request(client, self.manage_path("catalog/"), {"enabled": "false"}, "put").status_code, 400)
        result = self.json_request(client, self.manage_path("assignments/"), {
            "location": location, "username": self.staff.username, "is_active": False,
        }, "put")
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["is_active"])
        self.assertTrue(AuditLog.objects.filter(action=Action.ASSIGNMENT_DEACTIVATED).exists())
        result = self.json_request(client, self.manage_path("catalog/"), {"enabled": False}, "put")
        self.assertEqual(result.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=Action.ORGANIZATION_CATALOG_CHANGED, actor=self.unassigned).exists())
        timeline = client.get(self.root + self.manage_path("audit/")).json()
        self.assertEqual(set(timeline["results"][0]), {"action", "subject_type", "created_at"})

    def test_platform_api_requires_explicit_grant_even_for_superuser(self):
        root_user = get_user_model().objects.create_user("synthetic-root", is_staff=True, is_superuser=True)
        client = self.client_for(root_user)
        audit_url = self.root + f"platform/organizations/{self.organization.public_id}/audit/"
        self.assertEqual(client.get(audit_url).status_code, 404)
        self.assertEqual(client.get(self.root + self.staff_path("items/")).status_code, 404)
        root_user.user_permissions.add(Permission.objects.get(
            content_type__app_label="audit", codename="view_platform_auditlog",
        ))
        self.assertEqual(client.get(audit_url).status_code, 200)
        self.assertEqual(client.get(self.root + self.staff_path("items/")).status_code, 404)

    def test_evidence_attachment_and_statement_follow_claim_scope(self):
        self.use_private_roots()
        claim = self.submit()
        owner = self.client_for(self.owner)
        staff = self.client_for(self.staff)
        other = self.client_for(self.competitor)
        path = f"owner/claims/{claim.public_id}/evidence/"
        result = owner.post(self.root + path, {
            "statement": "Synthetic private statement", "source": SimpleUploadedFile("fixture.png", synthetic_png()),
        })
        self.assertEqual(result.status_code, 201)
        evidence = result.json()
        self.assertEqual(set(evidence), {"public_id", "statement", "created_at", "has_attachment"})
        self.assertEqual(other.get(self.root + path).status_code, 404)
        suffix = f"claims/{claim.public_id}/evidence/{evidence['public_id']}/attachment/"
        self.assertEqual(other.get(self.root + "owner/" + suffix).status_code, 404)
        for client, route in [(owner, "owner/" + suffix), (staff, self.staff_path(suffix))]:
            response = client.get(self.root + route)
            self.assertEqual(response.status_code, 200)
            self.assertIn("attachment", response["Content-Disposition"])
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(b"".join(response.streaming_content), synthetic_png())
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD, custody_location=self.destination)
        self.assertEqual(staff.get(self.root + self.staff_path(suffix)).status_code, 404)

    def test_catalog_allowlist_previews_and_current_visibility(self):
        self.use_private_roots()
        staff = self.client_for(self.staff)
        guest = Client()
        path = self.staff_path(f"items/{self.item.public_id}/images/")
        response = staff.post(self.root + path, {"source": SimpleUploadedFile("fixture.png", synthetic_png())})
        self.assertEqual(response.status_code, 201)
        photo = response.json()["public_id"]
        image_route = f"/item-images/public/{photo}/"
        catalog = self.root + f"catalog/{self.item.public_id}/"
        view = guest.get(catalog).json()
        self.assertEqual(set(view), {"public_id", "description_en", "description_ml", "category", "location", "previews"})
        self.assertEqual(view["previews"], [])
        self.assertEqual(guest.get(image_route).status_code, 404)
        private = reverse("found-image-file", args=[self.organization.public_id, photo, "original"])
        preview = reverse("found-image-file", args=[self.organization.public_id, photo, "preview"])
        self.assertEqual(guest.get(private).status_code, 404)
        self.assertEqual(self.json_request(staff, self.staff_path(f"images/{photo}/prepare/"), {}).status_code, 204)
        inspected = staff.get(preview)
        token = inspected["X-Image-Preview-Token"]
        b"".join(inspected.streaming_content)
        self.assertEqual(self.json_request(staff, self.staff_path(f"images/{photo}/approve/"),
                                          {"preview_token": token}).status_code, 204)
        self.assertEqual(guest.get(catalog).status_code, 404)
        review = self.publish_fixture(self.item, self.organization, self.staff, self.unassigned)
        image_route = reverse("public-item-image", args=[review.revision, photo])
        self.assertEqual(guest.get(catalog).json()["previews"], [image_route])
        approved = guest.get(image_route)
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved["Content-Type"], "image/jpeg")
        b"".join(approved.streaming_content)
        for model, instance, field, value in [
            (Organization, self.organization, "status", Organization.Status.SUSPENDED),
            (Organization, self.organization, "public_catalog_enabled", False),
            (type(self.custody), self.custody, "is_active", False),
        ]:
            with self.subTest(field=field):
                model.objects.filter(pk=instance.pk).update(**{field: value})
                self.assertEqual(guest.get(catalog).status_code, 404)
                self.assertEqual(guest.get(image_route).status_code, 404)
                model.objects.filter(pk=instance.pk).update(**{field: getattr(instance, field)})
        self.assertEqual(self.json_request(staff, self.staff_path(f"images/{photo}/revoke/"), {}).status_code, 204)
        self.assertEqual(guest.get(catalog).status_code, 404)

    def test_platform_provisioning_and_location_management_use_existing_services(self):
        operator = get_user_model().objects.create_user("synthetic-operator")
        operator.user_permissions.add(Permission.objects.get(
            content_type__app_label="audit", codename="manage_platform_organizations",
        ))
        client = self.client_for(operator)
        response = self.json_request(client, "platform/organizations/", {
            "name": "Synthetic tenant", "slug": "synthetic-tenant", "initial_admin": self.unassigned.username,
        })
        self.assertEqual(response.status_code, 201)
        organization_id = response.json()["public_id"]
        prefix = f"platform/organizations/{organization_id}/"
        self.assertEqual(self.json_request(client, prefix + "status/", {"status": "active"}).status_code, 200)
        admin = self.client_for(self.unassigned)
        prefix = f"organizations/{organization_id}/manage/locations/"
        response = self.json_request(admin, prefix, {"code": "test-site", "name": "Synthetic site"})
        self.assertEqual(response.status_code, 201)
        location_prefix = prefix + response.json()["public_id"] + "/"
        self.assertEqual(self.json_request(admin, location_prefix + "details/", {
            "name": "Updated fixture", "public_label": "Fixture desk",
        }, "put").status_code, 200)
        self.assertEqual(self.json_request(admin, location_prefix + "active/", {"is_active": False}, "put").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=Action.LOCATION_DEACTIVATED, actor=self.unassigned).exists())

    def test_direct_intake_transfer_and_private_details_recheck_current_assignment(self):
        admin = self.client_for(self.unassigned)
        staff = self.client_for(self.staff)
        receiver = self.client_for(self.destination_staff)
        self.assertEqual(self.json_request(admin, self.manage_path("assignments/"), {
            "username": self.staff.username, "location": str(self.destination.public_id),
        }).status_code, 201)
        result = self.json_request(staff, self.staff_path("items/"), {
            "custody_location": str(self.custody.public_id), "category": str(self.category.public_id),
            "received_at": timezone.now().isoformat(), "description_en": "Synthetic clock",
        })
        self.assertEqual(result.status_code, 201)
        item_id = result.json()["public_id"]
        details = self.staff_path(f"items/{item_id}/private-details/")
        self.assertEqual(self.json_request(staff, details, {
            "serial_number": "SYNTHETIC-123", "verification_notes": "Synthetic confidential notes",
        }, "put").status_code, 200)
        self.assertEqual(receiver.get(self.root + details).status_code, 404)
        result = self.json_request(staff, self.staff_path(f"items/{item_id}/transfer/"), {
            "destination": str(self.destination.public_id),
        })
        self.assertEqual(result.status_code, 200)
        self.assertEqual(receiver.get(self.root + details).json()["serial_number"], "SYNTHETIC-123")
        self.assertTrue(AuditLog.objects.filter(action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED).exists())

    def test_lost_image_original_remains_private_after_parent_and_image_checks(self):
        self.use_private_roots()
        owner = self.client_for(self.owner)
        staff = self.client_for(self.staff)
        path = f"owner/lost-reports/{self.own_report.public_id}/images/"
        result = owner.post(self.root + path, {"source": SimpleUploadedFile("fixture.png", synthetic_png())})
        self.assertEqual(result.status_code, 201)
        image_id = result.json()["public_id"]
        direct = reverse("lost-image-original", args=[image_id])
        self.assertEqual(staff.get(direct).status_code, 404)
        stream = owner.get(direct)
        self.assertEqual(stream.status_code, 200)
        self.assertEqual(b"".join(stream.streaming_content), synthetic_png())
        self.assertEqual(owner.delete(self.root + path + image_id + "/").status_code, 204)
        self.assertEqual(owner.get(direct).status_code, 404)

    def test_intake_to_pickup_through_session_endpoints(self):
        self._recover_backpack(reject_competitor=False)

    def test_ordinary_recovery_after_incorrect_claim_is_rejected(self):
        self._recover_backpack(reject_competitor=True)

    def _recover_backpack(self, *, reject_competitor):
        self.use_private_roots()
        category = Category.objects.create(code="backpack", name_en="Backpack", publication_admin_required=False)
        finder = self.client_for(self.competitor)
        staff = self.client_for(self.staff)
        owner = self.client_for(self.owner)
        intake = f"owner/organizations/{self.organization.public_id}/found-reports/"
        found_response = self.json_request(finder, intake, {
            "intake_location": str(self.custody.public_id), "category": str(category.public_id),
            "found_location_hint": "Synthetic private discovery", "description_en": "Synthetic backpack",
        })
        self.assertEqual(found_response.status_code, 201)
        report_id = found_response.json()["public_id"]
        self.assertEqual(owner.get(self.root + intake).json()["count"], 0)
        result = self.json_request(staff, self.staff_path(f"found-reports/{report_id}/decision/"), {
            "action": "accept", "received_at": timezone.now().isoformat(), "description_en": "Backpack",
        })
        self.assertEqual(result.status_code, 200)
        item_id = result.json()["public_id"]
        self.assertEqual(result.json()["status"], "held")
        media_path = self.staff_path(f"items/{item_id}/images/")
        upload = staff.post(self.root + media_path, {"source": SimpleUploadedFile("fixture.png", synthetic_png())})
        self.assertEqual(upload.status_code, 201)
        photo = upload.json()["public_id"]
        image_path = self.staff_path(f"images/{photo}/")
        self.assertEqual(self.json_request(staff, image_path + "prepare/", {}).status_code, 204)
        preview = staff.get(reverse("found-image-file", args=[self.organization.public_id, photo, "preview"]))
        token = preview["X-Image-Preview-Token"]
        self.assertTrue(b"".join(preview.streaming_content))
        self.assertEqual(self.json_request(staff, image_path + "approve/", {"preview_token": token}).status_code, 204)
        listing_path = self.staff_path(f"items/{item_id}/publication/")
        review = self.json_request(staff, listing_path + "request/", {"description_en": "Black backpack", "reviewed": True})
        self.assertEqual(review.status_code, 200)
        self.assertEqual(self.json_request(staff, listing_path + "publish/", {
            "revision": review.json()["revision"], "reviewed": True,
        }).status_code, 200)
        self.assertEqual(Client().get(self.root + f"catalog/{item_id}/").json()["description_en"], "Black backpack")
        competitor = self.client_for(self.other_staff)
        other_claim = self.json_request(competitor, "owner/claims/", {"found_item": item_id})
        self.assertEqual(other_claim.status_code, 201)
        claim = self.json_request(owner, "owner/claims/", {"found_item": item_id})
        self.assertEqual(claim.status_code, 201)
        claim_id = claim.json()["public_id"]
        self.assertEqual(Client().get(self.root + f"catalog/{item_id}/").status_code, 200)
        self.assertEqual(self.json_request(owner, "owner/claims/", {"found_item": item_id}).status_code, 400)
        self.assertEqual(self.json_request(owner, f"owner/claims/{claim_id}/evidence/",
                                           {"statement": "Synthetic evidence"}).status_code, 201)
        other_id = other_claim.json()["public_id"]
        if reject_competitor:
            self.assertEqual(self.json_request(competitor, f"owner/claims/{other_id}/evidence/", {
                "statement": "Synthetic incorrect proof",
            }).status_code, 201)
            other_path = self.staff_path(f"claims/{other_id}/verification/")
            self.assertEqual(self.json_request(staff, other_path + "start/", {"risk_level": "ordinary"}).status_code, 200)
            self.assertEqual(self.json_request(staff, other_path + "reject/", {}).status_code, 200)
            self.assertEqual(Client().get(self.root + f"catalog/{item_id}/").status_code, 200)
            self.assertTrue(AuditLog.objects.filter(action=Action.CLAIM_REJECTED).exists())
        review_path = f"claims/{claim_id}/verification/"
        self.assertEqual(self.json_request(staff, self.staff_path(review_path + "start/"),
                                          {"risk_level": "ordinary"}).status_code, 200)
        self.assertEqual(self.json_request(staff, self.staff_path(review_path + "approve/"), {}).status_code, 200)
        self.assertEqual(Client().get(self.root + f"catalog/{item_id}/").status_code, 404)
        pickup = self.json_request(staff, self.staff_path(f"claims/{claim_id}/schedule-pickup/"), {})
        self.assertEqual(pickup.status_code, 201)
        pickup_id = pickup.json()["public_id"]
        complete = self.staff_path(f"pickups/{pickup_id}/complete/")
        confirmation = {"recipient_confirmed": True, "acknowledged": True, "observed_risk": "ordinary"}
        self.assertEqual(self.json_request(staff, complete, confirmation | {"recipient_confirmed": False}).status_code, 400)
        self.assertEqual(self.json_request(staff, complete, confirmation | {"acknowledged": 1}).status_code, 400)
        for _ in range(2):
            result = self.json_request(staff, complete, confirmation)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(set(result.json()), {"public_id", "status", "scheduled_for", "completed_at", "claim", "location"})
            self.assertEqual(result.json()["status"], "completed")
        self.assertEqual(Handover.objects.get(public_id=pickup_id).status, "completed")
        self.assertEqual(Claim.objects.get(public_id=claim_id).status, "fulfilled")
        self.assertEqual(FoundReport.objects.get(public_id=report_id).status, "accepted")
        self.assertEqual(self.json_request(staff, listing_path + "request/", {
            "description_en": "Black backpack", "reviewed": True,
        }).status_code, 400)
        self.assertEqual(Client().get(self.root + f"catalog/{item_id}/").status_code, 404)
        self.assertEqual(Claim.objects.get(public_id=other_id).status, "rejected" if reject_competitor else "expired")
        self.assertEqual(FoundItem.objects.get(public_id=item_id).status, "returned")
        self.assertEqual(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).count(), 1)
        self.assertTrue(AuditLog.objects.filter(action=Action.ITEM_PUBLISHED).exists())
        self.assertEqual(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).count(), 1)


class OperationsAdminTests(OperationsFixtures, TestCase):
    def admin_client(self, account):
        account.is_staff = True
        account.save(update_fields=["is_staff"])
        return self.client_for(account)

    def admin_action(self, client, operation, ids):
        return client.post(reverse("admin:organizations_organization_changelist"), {
            "action": operation, "_selected_action": ids, "index": "0",
        })

    def test_admin_selected_tenant_and_current_custody_without_raw_writes(self):
        staff = self.admin_client(self.staff)
        self.assertEqual(staff.get(reverse("admin:inventory_founditem_changelist")).status_code, 403)
        self.assertEqual(self.admin_action(staff, "select_organization", [self.organization.pk]).status_code, 302)
        listing = reverse("admin:inventory_founditem_changelist")
        self.assertContains(staff.get(listing), str(self.item.public_id))
        form = reverse("admin:inventory_founditem_change", args=[self.item.pk])
        self.assertEqual(staff.get(form).status_code, 200)
        self.assertNotContains(staff.get(form), "Private fixture")
        self.assertEqual(staff.post(form, {"status": "returned"}).status_code, 403)
        self.assertEqual(staff.get(reverse("admin:inventory_founditem_add")).status_code, 403)
        self.assertEqual(staff.get(reverse("admin:inventory_founditem_history", args=[self.item.pk])).status_code, 403)
        self.assertEqual(staff.get(listing + "?received_by__email__icontains=fixture").status_code, 400)
        self.assertEqual(staff.get(reverse("admin:audit_auditlog_changelist")).status_code, 403)
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD, custody_location=self.destination)
        self.assertNotContains(staff.get(listing), str(self.item.public_id))
        self.assertEqual(staff.get(form).status_code, 302)

    def test_admin_action_enforces_csrf_and_tenant_role_and_writes_audit(self):
        admin = self.admin_client(self.unassigned)
        staff = self.admin_client(self.staff)
        self.assertEqual(self.admin_action(admin, "select_organization", [self.organization.pk]).status_code, 302)
        self.assertEqual(self.admin_action(staff, "select_organization", [self.organization.pk]).status_code, 302)
        self.assertEqual(self.admin_action(staff, "disable_catalog", [self.organization.pk]).status_code, 302)
        self.organization.refresh_from_db()
        self.assertTrue(self.organization.public_catalog_enabled)
        token = admin.defaults.pop("HTTP_X_CSRFTOKEN")
        self.assertEqual(self.admin_action(admin, "disable_catalog", [self.organization.pk]).status_code, 403)
        admin.defaults["HTTP_X_CSRFTOKEN"] = token
        self.assertEqual(self.admin_action(admin, "disable_catalog", [self.other_org.pk]).status_code, 403)
        self.assertEqual(self.admin_action(admin, "disable_catalog", [self.organization.pk]).status_code, 302)
        self.organization.refresh_from_db()
        self.assertFalse(self.organization.public_catalog_enabled)
        audit_path = reverse("admin:audit_auditlog_changelist")
        self.assertContains(admin.get(audit_path), "Organization Catalog Changed")
        Organization.objects.filter(pk=self.organization.pk).update(status=Organization.Status.SUSPENDED)
        self.assertEqual(admin.get(audit_path).status_code, 403)

    def test_admin_superuser_flag_does_not_grant_domain_access(self):
        root_user = get_user_model().objects.create_user("synthetic-platform", is_staff=True, is_superuser=True)
        client = self.admin_client(root_user)
        org_list = reverse("admin:organizations_organization_changelist")
        self.assertNotContains(client.get(org_list), str(self.organization.public_id))
        self.assertEqual(self.admin_action(client, "select_organization", [self.organization.pk]).status_code, 302)
        self.assertEqual(client.get(reverse("admin:inventory_founditem_changelist")).status_code, 403)
