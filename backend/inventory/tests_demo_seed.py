import json
import tempfile
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from inventory.models import Category, FoundItem
from organizations.models import Location, Organization


class DemoSeedCommandTests(TestCase):
    def test_requires_debug_and_explicit_confirmation(self):
        with self.assertRaises(CommandError):
            call_command("seed_local_demo_data", confirm_local_demo=True)
        with override_settings(DEBUG=True), self.assertRaises(CommandError):
            call_command("seed_local_demo_data")

    def test_idempotent_demo_seed_creates_categories_locations_and_listed_items(self):
        with tempfile.TemporaryDirectory() as media_dir:
            with override_settings(
                DEBUG=True,
                PRIVATE_ITEM_IMAGE_ROOT=f"{media_dir}/items",
                PRIVATE_CLAIM_EVIDENCE_ROOT=f"{media_dir}/evidence",
            ):
                out1 = StringIO()
                call_command("seed_local_demo_data", confirm_local_demo=True, skip_embeddings=True, stdout=out1)
                first = json.loads(out1.getvalue())
                self.assertEqual(first["organization"], "demo-campus-archive")
                self.assertEqual(first["categories_created"], 8)
                self.assertEqual(first["locations_created"], 3)
                self.assertEqual(first["items_created"], 6)

                self.assertEqual(Category.objects.filter(is_active=True).count(), 8)
                org = Organization.objects.get(slug="demo-campus-archive")
                self.assertEqual(org.status, Organization.Status.ACTIVE)
                self.assertTrue(org.public_catalog_enabled)
                self.assertEqual(Location.objects.filter(organization=org, is_active=True).count(), 3)
                self.assertEqual(
                    FoundItem.objects.filter(organization=org, status=FoundItem.Status.LISTED).count(),
                    6,
                )

                # Demo staff/admin accounts do not leave default usable passwords enabled.
                User = get_user_model()
                for username in ("demo_platform_op", "demo_archive_admin", "demo_archive_staff"):
                    self.assertFalse(User.objects.get(username=username).has_usable_password())

                # Running a second time is idempotent with 0 duplicates.
                out2 = StringIO()
                call_command("seed_local_demo_data", confirm_local_demo=True, skip_embeddings=True, stdout=out2)
                second = json.loads(out2.getvalue())
                self.assertEqual(second["categories_created"], 0)
                self.assertEqual(second["locations_created"], 0)
                self.assertEqual(second["items_created"], 0)
                self.assertEqual(FoundItem.objects.filter(organization=org).count(), 6)
