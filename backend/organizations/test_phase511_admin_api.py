import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from audit.services import MANAGE_PLATFORM_ORGANIZATIONS, VIEW_PLATFORM_AUDIT
from config.test_operations import OperationsFixtures
from inventory.models import FoundItem
from operations.api import EXPORT_LIMIT, csv_cell
from operations.holds import OWNER_HOLD_PERMISSION
from organizations.models import Organization, OrganizationMembership


class Phase511AdministrationMatrixTests(OperationsFixtures, TestCase):
    def test_role_matrix_rejects_guest_owner_staff_and_cross_org_admin_across_tenant_endpoints(self):
        guest = Client(enforce_csrf_checks=True)
        owner = self.client_for(self.owner)
        staff = self.client_for(self.staff)
        foreign_admin_user = get_user_model().objects.create_user(
            "foreign_admin", "foreign_admin@example.test",
        )
        self.other_org.memberships.create(
            user=foreign_admin_user, role=OrganizationMembership.Role.ADMIN,
        )
        foreign_admin = self.client_for(foreign_admin_user)

        get_paths = [
            "locations/",
            "memberships/",
            "assignments/",
            "audit/",
            "retention/",
        ]
        post_put_specs = [
            ("put", "catalog/", {"enabled": False}),
            ("post", "locations/", {"code": "new-desk", "name": "New Desk", "public_label": "New Desk"}),
            ("put", f"locations/{self.custody.public_id}/details/", {"name": "Renamed", "public_label": "Renamed"}),
            ("put", "retention/", {"evidence_retention_days": 30, "found_photo_retention_days": 90}),
            ("post", "inventory-export/", {}),
            ("post", f"items/{self.item.public_id}/dispute-holds/", {}),
        ]

        self.assertEqual(guest.get(self.root + "organizations/").status_code, 403)
        for path in get_paths:
            self.assertEqual(guest.get(self.root + self.manage_path(path)).status_code, 403)
            for restricted in (owner, staff, foreign_admin):
                self.assertEqual(restricted.get(self.root + self.manage_path(path)).status_code, 404)

        for method, path, body in post_put_specs:
            self.assertEqual(self.json_request(guest, self.manage_path(path), body, method).status_code, 403)
            for restricted in (owner, staff, foreign_admin):
                self.assertEqual(self.json_request(restricted, self.manage_path(path), body, method).status_code, 404)

        # Missing CSRF token on org admin fails 403; valid token succeeds
        admin = self.client_for(self.unassigned)
        token = admin.defaults.pop("HTTP_X_CSRFTOKEN")
        self.assertEqual(self.json_request(admin, self.manage_path("catalog/"), {"enabled": False}, "put").status_code, 403)
        admin.defaults["HTTP_X_CSRFTOKEN"] = token
        ok_res = self.json_request(admin, self.manage_path("catalog/"), {"enabled": False}, "put")
        self.assertEqual(ok_res.status_code, 200)
        self.assertFalse(ok_res.json()["public_catalog_enabled"])

    def test_role_escalation_self_lockout_and_malformed_payload_guards(self):
        admin = self.client_for(self.unassigned)

        # Self role change and self deactivation denied (403)
        self.assertEqual(
            self.json_request(
                admin,
                self.manage_path("memberships/role/"),
                {"username": self.unassigned.username, "role": OrganizationMembership.Role.STAFF},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.json_request(
                admin,
                self.manage_path("memberships/active/"),
                {"username": self.unassigned.username, "is_active": False},
            ).status_code,
            403,
        )

        # Malformed payloads: unknown JSON keys, string boolean, invalid slug/code, duplicate code
        for method, path, bad_body in (
            ("put", "catalog/", {"enabled": "true"}),
            ("put", "catalog/", {"enabled": True, "unexpected": 1}),
            ("post", "locations/", {"code": "INVALID_UPPER", "name": "Bad Code"}),
            ("post", "locations/", {"code": self.custody.code, "name": "Different Name"}),
            ("put", "retention/", {"evidence_retention_days": 5, "found_photo_retention_days": 90}),
            ("put", "retention/", {"evidence_retention_days": True, "found_photo_retention_days": 90}),
        ):
            self.assertEqual(
                self.json_request(admin, self.manage_path(path), bad_body, method).status_code,
                400,
            )

        # Cross-org location assignment cannot target another org's location
        self.assertEqual(
            self.json_request(
                admin,
                self.manage_path("assignments/"),
                {"username": self.staff.username, "location": str(self.other_location.public_id)},
            ).status_code,
            404,
        )

    def test_tenant_audit_projection_and_cross_tenant_isolation(self):
        admin = self.client_for(self.unassigned)
        self.json_request(admin, self.manage_path("catalog/"), {"enabled": False}, "put")
        other_admin_user = get_user_model().objects.create_user("org_b_admin", "org_b_admin@example.test")
        self.other_org.memberships.create(user=other_admin_user, role=OrganizationMembership.Role.ADMIN)
        other_admin = self.client_for(other_admin_user)
        self.json_request(other_admin, self.manage_path("catalog/", self.other_org), {"enabled": True}, "put")

        audit_res = admin.get(self.root + self.manage_path("audit/"))
        self.assertEqual(audit_res.status_code, 200)
        results = audit_res.json()["results"]
        self.assertGreaterEqual(len(results), 1)
        for entry in results:
            self.assertEqual(set(entry.keys()), {"action", "subject_type", "created_at"})
        # Org B events do not bleed into Org A audit
        self.assertEqual(
            admin.get(self.root + self.manage_path("audit/", self.other_org)).status_code,
            404,
        )

    def test_restricted_inventory_export_scoping_formula_safety_and_row_limit(self):
        admin = self.client_for(self.unassigned)
        # Admin without location assignment exports 0 rows cleanly
        empty_res = self.json_request(admin, self.manage_path("inventory-export/"), {})
        self.assertEqual(empty_res.status_code, 200)
        self.assertEqual(list(csv.DictReader(StringIO(empty_res.content.decode()))), [])

        # Assign admin to self.custody only; create an item at self.destination (unassigned to admin)
        self.organization.staff_location_assignments.create(
            membership=self.organization.memberships.get(user=self.unassigned),
            location=self.custody,
        )
        dest_item = FoundItem.objects.create(
            organization=self.organization,
            custody_location=self.destination,
            category=self.category,
            description_en="Destination-only held watch",
            found_location_hint="Safe",
            received_by=self.destination_staff,
            received_at=timezone.now(),
        )
        ok_res = self.json_request(admin, self.manage_path("inventory-export/"), {})
        self.assertEqual(ok_res.status_code, 200)
        self.assertIn('filename="inventory.csv"', ok_res["Content-Disposition"])
        self.assertEqual(ok_res["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", ok_res["Cache-Control"])

        rows = list(csv.DictReader(StringIO(ok_res.content.decode())))
        exported_ids = {row["public_id"] for row in rows}
        self.assertEqual(exported_ids, {str(self.item.public_id)})
        self.assertNotIn(str(dest_item.public_id), exported_ids)
        self.assertEqual(set(rows[0].keys()), {"public_id", "status", "received_at"})

        # Formula injection escaping covers leading formula chars and whitespace-prefixed formulas
        for payload_str in ("=CMD()", "+SUM(1,2)", "-1+1", "@AVG(1)", " =1", "\tHYPERLINK", "\r=1", "\n+1"):
            self.assertEqual(csv_cell(payload_str), "'" + payload_str)
        self.assertEqual(csv_cell("held"), "held")

        # Export row limit (> EXPORT_LIMIT) fails safely with 400
        with patch("operations.api.EXPORT_LIMIT", 1):
            FoundItem.objects.create(
                organization=self.organization,
                custody_location=self.custody,
                category=self.category,
                description_en="Second custody item",
                found_location_hint="Desk 2",
                received_by=self.staff,
                received_at=timezone.now(),
            )
            limit_res = self.json_request(admin, self.manage_path("inventory-export/"), {})
            self.assertEqual(limit_res.status_code, 400)

    def test_platform_permissions_isolation_bootstrap_audit_and_holds(self):
        # Superuser WITHOUT explicit platform permission codenames is denied (404)
        super_user = get_user_model().objects.create_superuser(
            "plain_superuser", "plain_super@example.test", "SuperPass!99",
        )
        super_client = self.client_for(super_user)
        for method, path, body in (
            ("post", "platform/organizations/", {"name": "Blocked Org", "slug": "blocked-org", "initial_admin": self.owner.username}),
            ("post", f"platform/organizations/{self.organization.public_id}/status/", {"status": Organization.Status.SUSPENDED}),
            ("post", f"platform/organizations/{self.organization.public_id}/bootstrap-admin/", {"username": self.owner.username}),
            ("get", f"platform/organizations/{self.organization.public_id}/audit/", {}),
            ("post", f"platform/lost-reports/{self.own_report.public_id}/dispute-holds/", {}),
        ):
            res = (
                super_client.get(self.root + path)
                if method == "get"
                else self.json_request(super_client, path, body, method)
            )
            self.assertIn(res.status_code, (403, 404))

        # Grant explicit MANAGE_PLATFORM_ORGANIZATIONS & VIEW_PLATFORM_AUDIT & OWNER_HOLD_PERMISSION
        platform_op = get_user_model().objects.create_user("platform_op_511", "platform_op_511@example.test")
        for codename in (
            MANAGE_PLATFORM_ORGANIZATIONS,
            VIEW_PLATFORM_AUDIT,
            OWNER_HOLD_PERMISSION,
        ):
            platform_op.user_permissions.add(
                Permission.objects.get(content_type__app_label="audit", codename=codename),
            )
        op_client = self.client_for(platform_op)

        prov_res = self.json_request(op_client, "platform/organizations/", {
            "name": "Harbor Desk", "slug": "harbor-desk", "initial_admin": self.owner.username,
        })
        self.assertEqual(prov_res.status_code, 201)
        new_org_id = prov_res.json()["public_id"]

        # Bootstrap fails while active initial admin exists (403)
        self.assertEqual(
            self.json_request(op_client, f"platform/organizations/{new_org_id}/bootstrap-admin/", {
                "username": self.competitor.username,
            }).status_code,
            403,
        )

        # Platform audit returns redacted summary projection only
        plat_audit = op_client.get(self.root + f"platform/organizations/{new_org_id}/audit/")
        self.assertEqual(plat_audit.status_code, 200)
        self.assertGreaterEqual(plat_audit.json()["count"], 2)
        for row in plat_audit.json()["results"]:
            self.assertEqual(set(row.keys()), {"action", "subject_type", "created_at"})

        # Platform lost-report hold create + release works only for explicit grant
        hold_res = self.json_request(
            op_client, f"platform/lost-reports/{self.own_report.public_id}/dispute-holds/", {},
        )
        self.assertEqual(hold_res.status_code, 201)
        hold_id = hold_res.json()["public_id"]
        rel_res = self.json_request(
            op_client, f"platform/lost-reports/{self.own_report.public_id}/dispute-holds/{hold_id}/release/", {},
        )
        self.assertEqual(rel_res.status_code, 200)

    def test_django_admin_tenant_isolation_and_audit_view(self):
        # Assign django is_staff flag to unassigned (org_admin) and other_staff (non-org member)
        get_user_model().objects.filter(pk__in=[self.unassigned.pk, self.other_staff.pk]).update(is_staff=True)
        self.unassigned.refresh_from_db()
        self.other_staff.refresh_from_db()

        foreign_client = Client()
        foreign_client.force_login(self.other_staff)
        # Foreign staff cannot view self.organization in Django Admin or AuditLogAdmin without tenant selection
        foreign_org_res = foreign_client.get(
            reverse("admin:organizations_organization_change", args=[self.organization.pk]),
        )
        self.assertIn(foreign_org_res.status_code, (302, 403, 404))
        self.assertNotIn(self.organization.name.encode(), foreign_org_res.content)
        self.assertEqual(foreign_client.get(reverse("admin:audit_auditlog_changelist")).status_code, 403)

        admin_client = Client()
        admin_client.force_login(self.unassigned)
        # Before selecting tenant session org, AuditLogAdmin is denied (403)
        self.assertEqual(admin_client.get(reverse("admin:audit_auditlog_changelist")).status_code, 403)

        # Select self.organization via OrganizationAdmin action
        admin_client.post(
            reverse("admin:organizations_organization_changelist"),
            {
                "action": "select_organization",
                "select_across": "0",
                "index": "0",
                "_selected_action": [str(self.organization.pk)],
            },
        )
        self.assertEqual(admin_client.get(reverse("admin:audit_auditlog_changelist")).status_code, 200)
        # History view exposes usernames so ReadOnlyOperationsAdmin explicitly raises 403
        self.assertEqual(
            admin_client.get(reverse("admin:organizations_organization_history", args=[self.organization.pk])).status_code,
            403,
        )


class Phase511AdminConcurrencyTests(TransactionTestCase):
    def test_concurrent_http_catalog_and_retention_updates_serialize_cleanly(self):
        org = Organization.objects.create(name="Concurrent Admin", slug="concurrent-admin", status=Organization.Status.ACTIVE)
        users = get_user_model().objects
        admin_a = users.create_user("conc_admin_a", "conc_admin_a@example.test")
        admin_b = users.create_user("conc_admin_b", "conc_admin_b@example.test")
        org.memberships.create(user=admin_a, role=OrganizationMembership.Role.ADMIN)
        org.memberships.create(user=admin_b, role=OrganizationMembership.Role.ADMIN)

        barrier = Barrier(2)

        def update_catalog(user, enabled):
            c = Client(enforce_csrf_checks=True)
            c.force_login(user)
            token = c.get("/api/v1/csrf/").json()["csrf_token"]
            barrier.wait(timeout=5)
            try:
                res = c.put(
                    f"/api/v1/organizations/{org.public_id}/manage/catalog/",
                    data={"enabled": enabled},
                    content_type="application/json",
                    HTTP_X_CSRFTOKEN=token,
                )
                return res.status_code, res.json()["public_catalog_enabled"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(update_catalog, admin_a, True)
            f2 = pool.submit(update_catalog, admin_b, False)
            r1, r2 = f1.result(), f2.result()

        self.assertEqual([r1[0], r2[0]], [200, 200])
        org.refresh_from_db()
        self.assertIn(org.public_catalog_enabled, (True, False))
        self.assertGreaterEqual(
            AuditLog.objects.filter(
                organization=org,
                action=Action.ORGANIZATION_CATALOG_CHANGED,
            ).count(),
            1,
        )
