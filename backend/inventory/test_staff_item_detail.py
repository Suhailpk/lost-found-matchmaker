from django.test import TestCase
from inventory.test_item_images import ImageFixtures


class StaffItemDetailTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def path(self, org=None, item=None):
        return f"/api/v1/staff/{(org or self.org).public_id}/items/{(item or self.item).public_id}/"

    def test_projection_matches_assigned_list_without_private_details(self):
        self.client.force_login(self.staff)
        result = self.client.get(self.path())
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result["Cache-Control"])
        rows = self.client.get(f"/api/v1/staff/{self.org.public_id}/items/").json()["results"]
        self.assertEqual(result.json(), rows[0])
        self.assertEqual(set(result.json()), {
            "public_id", "status", "category", "description_en", "description_ml", "created_at",
            "found_on", "found_location_hint", "received_at", "custody_location", "found_location",
        })
        self.assertEqual(self.client.patch(self.path(), {"status": "listed"}, content_type="application/json").status_code, 405)

    def test_denies_foreign_owner_and_unassigned_admin(self):
        for user in [self.owner, self.other_staff, self.unassigned_admin]:
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.path()).status_code, 404)
        self.client.force_login(self.other_staff)
        self.assertEqual(self.client.get(self.path(org=self.other_org)).status_code, 404)

    def test_revoked_assignment_membership_and_organization_deny(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.path()).status_code, 200)
        self.assignment.is_active = False
        self.assignment.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.path()).status_code, 404)
        self.assignment.is_active = True
        self.assignment.save(update_fields=["is_active"])
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.path()).status_code, 404)
        self.membership.is_active = True
        self.membership.save(update_fields=["is_active"])
        self.org.status = "suspended"
        self.org.save(update_fields=["status"])
        self.assertEqual(self.client.get(self.path()).status_code, 404)
