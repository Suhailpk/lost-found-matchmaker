from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image, PngImagePlugin

from organizations.models import Organization, OrganizationMembership

from . import image_services, publication
from .image_content import MAX_IMAGE_BYTES, PREVIEW_SIDE
from .image_storage import PrivateImageStorage
from .models import Category, FoundItem, ItemImage, LostReport


def picture(format="PNG", size=(4, 3), **options):
    output = BytesIO()
    with Image.new("RGB", size, (23, 96, 115)) as image:
        image.save(output, format=format, **options)
    return output.getvalue()


class ImageFixtures:
    @classmethod
    def create_fixtures(cls):
        cls.org = Organization.objects.create(
            name="First", slug="first", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.other_org = Organization.objects.create(
            name="Other", slug="other", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.location = cls.org.locations.create(code="desk", name="Desk")
        other_location = cls.other_org.locations.create(code="desk", name="Desk")
        User = get_user_model()
        cls.owner = User.objects.create_user("owner", "owner@example.test")
        cls.staff = User.objects.create_user("staff", "staff@example.test")
        cls.other_staff = User.objects.create_user("other-staff", "other-staff@example.test")
        cls.unassigned_admin = User.objects.create_user("unassigned", "unassigned@example.test")
        cls.membership = cls.org.memberships.create(user=cls.staff, role=OrganizationMembership.Role.STAFF)
        cls.assignment = cls.org.staff_location_assignments.create(membership=cls.membership, location=cls.location)
        other_membership = cls.other_org.memberships.create(user=cls.other_staff, role=OrganizationMembership.Role.ADMIN)
        cls.other_org.staff_location_assignments.create(membership=other_membership, location=other_location)
        cls.org.memberships.create(user=cls.unassigned_admin, role=OrganizationMembership.Role.ADMIN)
        category = Category.objects.create(code="wallet", name_en="Wallet", publication_admin_required=False)
        cls.report = LostReport.objects.create(owner=cls.owner, category=category, description_en="Lost wallet")
        cls.item = FoundItem.objects.create(
            organization=cls.org, custody_location=cls.location, category=category, description_en="Wallet",
            found_location_hint="Off-site", received_by=cls.staff, received_at=timezone.now(),
        )

    def use_private_storage(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(PRIVATE_ITEM_IMAGE_ROOT=self.root))

    def found_upload(self, **changes):
        defaults = {
            "actor": self.staff, "organization_id": self.org.pk, "item_id": self.item.pk,
            "source": BytesIO(picture()),
        }
        return image_services.add_found_image(**(defaults | changes))

    def lost_upload(self, **changes):
        defaults = {"actor": self.owner, "report_id": self.report.pk, "source": BytesIO(picture())}
        return image_services.add_lost_image(**(defaults | changes))

    def prepare(self, image):
        return image_services.prepare_found_image_preview(
            actor=self.staff, organization_id=self.org.pk, image_id=image.pk,
        )

    def approve(self, image, token=None):
        return image_services.approve_found_image(
            actor=self.staff, organization_id=self.org.pk, image_id=image.pk,
            preview_token=image.preview_token if token is None else token,
        )

    def found_url(self, image, variant, organization=None):
        return reverse("found-image-file", args=((organization or self.org).public_id, image.public_id, variant))

    def list_item(self):
        args = dict(actor=self.staff, organization_id=self.org.pk, item_id=self.item.public_id, reviewed=True)
        review = publication.request_publication(description_en="Wallet", **args)
        return publication.publish(revision=review.revision, **args)



class ImageTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def setUp(self):
        self.use_private_storage()

    def test_upload_decodes_format_and_ignores_supplied_name_and_mime(self):
        data = picture()
        image = self.lost_upload(source=SimpleUploadedFile("original-name.html", data, content_type="text/html"))
        self.assertRegex(image.original.name, r"^original/[0-9a-f]{32}\.png$")
        self.assertEqual((self.root / image.original.name).read_bytes(), data)
        self.assertEqual((self.root / image.original.name).stat().st_mode & 0o777, 0o600)

    def test_invalid_truncated_oversize_and_unsupported_inputs_leave_no_files(self):
        for data in [
            b"not an image", picture("JPEG")[:75], b"x" * (MAX_IMAGE_BYTES + 1),
            picture("GIF"), picture(size=(6001, 1)),
        ]:
            with self.subTest(size=len(data)), self.assertRaises(ValidationError):
                self.lost_upload(source=BytesIO(data))
        self.assertFalse(ItemImage.objects.exists())
        self.assertFalse(list(self.root.rglob("*")))

    def test_model_save_cannot_implicitly_store_unvalidated_upload(self):
        with self.assertRaises(ValidationError):
            ItemImage.objects.create(
                lost_report=self.report, position=0, original=SimpleUploadedFile("bad.png", b"invalid"),
            )
        self.assertFalse(list(self.root.rglob("*")))

    def test_bulk_create_cannot_implicitly_store_unvalidated_upload(self):
        with self.assertRaises(ValidationError):
            ItemImage.objects.bulk_create([
                ItemImage(lost_report=self.report, position=0, original=SimpleUploadedFile("bad.png", b"invalid")),
            ])
        self.assertFalse(list(self.root.rglob("*")))

    def test_field_delete_cannot_bypass_the_deletion_queue(self):
        image = self.lost_upload()
        with self.assertRaises(ValidationError):
            image.original.delete()
        self.assertTrue((self.root / image.original.name).exists())

    def test_animated_png_is_rejected(self):
        output = BytesIO()
        with Image.new("RGB", (4, 3), "red") as first, Image.new("RGB", (4, 3), "blue") as second:
            first.save(output, format="PNG", save_all=True, append_images=[second], duration=100)
        output.seek(0)
        with self.assertRaisesMessage(ValidationError, "single-frame"):
            self.lost_upload(source=output)
        self.assertFalse(ItemImage.objects.exists())

    def test_positions_are_ordered_and_unique_per_parent(self):
        first = self.found_upload(position=3)
        second = self.found_upload(position=1)
        third = self.found_upload()
        lost = self.lost_upload(position=1)
        self.assertEqual(list(self.item.images.all()), [second, first, third])
        self.assertEqual(third.position, 4)
        self.assertEqual(lost.position, 1)
        with self.assertRaises(ValidationError):
            self.found_upload(position=1)

    def test_upload_requires_parent_access_and_editable_status(self):
        with self.assertRaises(LostReport.DoesNotExist):
            self.lost_upload(actor=self.staff)
        with self.assertRaises(FoundItem.DoesNotExist):
            self.found_upload(actor=self.unassigned_admin)
        with self.assertRaises(FoundItem.DoesNotExist):
            self.found_upload(actor=self.other_staff, organization_id=self.other_org.pk)
        LostReport.objects.filter(pk=self.report.pk).update(status=LostReport.Status.WITHDRAWN)
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.RESERVED)
        with self.assertRaises(ValidationError):
            self.lost_upload()
        with self.assertRaises(ValidationError):
            self.found_upload()
        self.assertFalse(list(self.root.rglob("*")))

    def test_lost_original_is_owner_only_and_has_no_direct_storage_url(self):
        image = self.lost_upload()
        url = reverse("lost-image-original", args=(image.public_id,))
        with self.assertRaises(NotImplementedError):
            _ = image.original.url
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "image/png")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(b"".join(response.streaming_content), (self.root / image.original.name).read_bytes())
        self.assertEqual(self.client.get(f"/media/{image.original.name}").status_code, 404)
        self.assertEqual(self.client.get(f"/private/{image.original.name}").status_code, 404)
        self.assertEqual(self.client.get(reverse("public-item-image", args=(uuid4(), image.public_id,))).status_code, 404)

    def test_found_original_and_preview_require_staff_at_current_custody_site(self):
        image = self.prepare(self.found_upload())
        for actor in (self.owner, self.unassigned_admin, self.other_staff):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(self.found_url(image, "original")).status_code, 404)
            self.assertEqual(self.client.get(self.found_url(image, "preview")).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.found_url(image, "original", self.other_org)).status_code, 404)
        original = self.client.get(self.found_url(image, "original"))
        self.assertEqual(original.status_code, 200)
        self.assertTrue(b"".join(original.streaming_content))
        preview = self.client.get(self.found_url(image, "preview"))
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.headers["X-Image-Preview-Token"], str(image.preview_token))
        self.assertEqual(preview.headers["Content-Type"], "image/jpeg")
        self.assertTrue(b"".join(preview.streaming_content))
        type(self.assignment).objects.filter(pk=self.assignment.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.found_url(image, "original")).status_code, 404)
        self.assertEqual(self.client.get(self.found_url(image, "preview")).status_code, 404)

    def test_preview_strips_metadata_applies_orientation_and_resizes(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "Fixture metadata"
        raw = picture("JPEG", size=(1800, 900), exif=exif)
        image = self.prepare(self.found_upload(source=BytesIO(raw)))
        self.assertEqual((self.root / image.original.name).read_bytes(), raw)
        with Image.open(self.root / image.public_derivative.name) as derivative:
            self.assertEqual(derivative.size, (PREVIEW_SIDE // 2, PREVIEW_SIDE))
            self.assertFalse(derivative.getexif())
            self.assertNotIn("icc_profile", derivative.info)
        self.assertEqual(image.visibility, ItemImage.Visibility.PRIVATE)
        self.assertNotEqual(image.original.name, image.public_derivative.name)

    def test_preview_does_not_expose_hidden_pixels_or_png_text(self):
        output = BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("fixture", "Hidden fixture text")
        with Image.new("RGBA", (4, 4), (255, 0, 0, 0)) as image:
            image.save(output, format="PNG", pnginfo=metadata)
        image = self.prepare(self.found_upload(source=BytesIO(output.getvalue())))
        with Image.open(self.root / image.public_derivative.name) as derivative:
            self.assertEqual(derivative.getpixel((0, 0)), (255, 255, 255))
            self.assertNotIn("fixture", derivative.info)
            self.assertNotIn(b"Hidden fixture text", (self.root / image.public_derivative.name).read_bytes())

    def test_public_read_requires_approval_listed_item_active_tenant_and_custody_location(self):
        image = self.prepare(self.found_upload())
        url = reverse("public-item-image", args=(uuid4(), image.public_id,))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.approve(image)
        self.assertEqual(self.client.get(url).status_code, 404)
        review = self.list_item()
        url = reverse("public-item-image", args=(review.revision, image.public_id))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(b"".join(response.streaming_content), (self.root / image.public_derivative.name).read_bytes())
        for model, pk, updates in [
            (Organization, self.org.pk, {"public_catalog_enabled": False}),
            (Organization, self.org.pk, {"status": Organization.Status.SUSPENDED}),
            (type(self.location), self.location.pk, {"is_active": False}),
        ]:
            with self.subTest(updates=updates):
                previous = model.objects.filter(pk=pk).values(*updates).get()
                model.objects.filter(pk=pk).update(**updates)
                self.assertEqual(self.client.get(url).status_code, 404)
                model.objects.filter(pk=pk).update(**previous)

    def test_approval_requires_assigned_staff_and_current_preview_token(self):
        image = self.found_upload()
        with self.assertRaises(ValidationError):
            self.approve(image, uuid4())
        image = self.prepare(image)
        with self.assertRaises(ItemImage.DoesNotExist):
            image_services.approve_found_image(
                actor=self.unassigned_admin, organization_id=self.org.pk, image_id=image.pk,
                preview_token=image.preview_token,
            )
        with self.assertRaises(ValidationError):
            self.approve(image, uuid4())
        approved = self.approve(image)
        self.assertEqual(approved.approved_by, self.staff)
        self.assertIsNotNone(approved.approved_at)

    def test_revocation_blocks_public_reads_and_invalidates_prior_preview_token(self):
        image = self.prepare(self.found_upload())
        approved = self.approve(image)
        review = self.list_item()
        version = approved.preview_token
        url = reverse("public-item-image", args=(review.revision, image.public_id,))
        self.assertTrue(b"".join(self.client.get(url).streaming_content))
        revoked = image_services.revoke_found_image(actor=self.staff, organization_id=self.org.pk, image_id=image.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertIsNone(revoked.approved_by)
        self.assertNotEqual(revoked.preview_token, version)
        with self.assertRaises(ValidationError):
            self.approve(revoked, version)
        self.assertEqual(self.approve(revoked).visibility, ItemImage.Visibility.PUBLIC)

    def test_failed_storage_purge_is_retried_without_reopening_access(self):
        image = self.approve(self.prepare(self.found_upload()))
        review = self.list_item()
        url = reverse("public-item-image", args=(review.revision, image.public_id,))
        original_name = image.original.name
        image_services.request_found_image_deletion(actor=self.staff, organization_id=self.org.pk, image_id=image.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.found_url(image, "original")).status_code, 404)
        actual_delete = PrivateImageStorage.delete

        def flaky_delete(storage, name):
            if name == original_name:
                raise OSError("Fixture storage failure")
            actual_delete(storage, name)

        with patch.object(PrivateImageStorage, "delete", autospec=True, side_effect=flaky_delete):
            with self.assertRaises(CommandError):
                call_command("purge_requested_item_images", stdout=StringIO(), stderr=StringIO())
        image.refresh_from_db()
        self.assertIsNotNone(image.deletion_requested_at)
        self.assertFalse((self.root / image.public_derivative.name).exists())
        self.assertTrue((self.root / image.original.name).exists())
        call_command("purge_requested_item_images", stdout=StringIO())
        image_services.purge_requested_image(image.pk)
        self.assertFalse(ItemImage.objects.filter(pk=image.pk).exists())
        self.assertFalse((self.root / original_name).exists())
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_owner_can_request_lost_image_deletion_and_staff_cannot(self):
        image = self.lost_upload()
        with self.assertRaises(ItemImage.DoesNotExist):
            image_services.request_lost_image_deletion(actor=self.staff, image_id=image.pk)
        first = image_services.request_lost_image_deletion(actor=self.owner, image_id=image.pk)
        second = image_services.request_lost_image_deletion(actor=self.owner, image_id=image.pk)
        self.assertEqual(first.deletion_requested_at, second.deletion_requested_at)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("lost-image-original", args=(image.public_id,))).status_code, 404)
        image_services.purge_requested_image(image.pk)
        self.assertFalse(ItemImage.objects.filter(pk=image.pk).exists())

    def test_committed_deletion_is_required_before_purging(self):
        image = self.lost_upload()
        with self.assertRaises(ValidationError):
            image_services.purge_requested_image(image.pk)
        self.assertTrue((self.root / image.original.name).exists())

    def test_db_failure_during_upload_removes_uncommitted_file(self):
        with patch("inventory.image_services.ItemImage.objects.create", side_effect=IntegrityError("fixture failure")):
            with self.assertRaises(IntegrityError):
                self.lost_upload()
        self.assertFalse(ItemImage.objects.exists())
        self.assertFalse(list(self.root.rglob("*.png")))


class ImageDatabaseTests(ImageFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def rejected(self, constraint, operation):
        with self.assertRaises(IntegrityError) as error, transaction.atomic():
            operation()
        self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)

    def raw_image(self, **kwargs):
        return ItemImage.objects.create(original=f"original/{uuid4().hex}.png", **kwargs)

    def test_exactly_one_parent_enforced_in_database(self):
        for parents in ({}, {"found_item": self.item, "lost_report": self.report}):
            with self.subTest(parents=parents):
                self.rejected("item_image_exactly_one_parent", lambda: self.raw_image(position=0, **parents))

    def test_parent_and_original_cannot_change_via_query_updates(self):
        image = self.raw_image(position=0, found_item=self.item)
        queryset = ItemImage.objects.filter(pk=image.pk)
        self.rejected("item_image_immutable_links", lambda: queryset.update(found_item=None, lost_report=self.report))
        self.rejected("item_image_immutable_links", lambda: queryset.update(original=f"original/{uuid4().hex}.png"))

    def test_approved_image_requires_derivative_and_lost_image_cannot_have_one(self):
        found = self.raw_image(position=0, found_item=self.item)
        lost = self.raw_image(position=0, lost_report=self.report)
        self.rejected(
            "item_image_valid_approval",
            lambda: ItemImage.objects.filter(pk=found.pk).update(
                visibility=ItemImage.Visibility.PUBLIC, approved_by=self.staff, approved_at=timezone.now(),
            ),
        )
        self.rejected(
            "item_image_valid_preview",
            lambda: ItemImage.objects.filter(pk=lost.pk).update(
                public_derivative=f"derivative/{uuid4().hex}.jpg", preview_token=uuid4(),
            ),
        )

    def test_position_uniqueness_is_enforced_in_database(self):
        self.raw_image(position=0, found_item=self.item)
        self.raw_image(position=0, lost_report=self.report)
        self.rejected("item_image_unique_found_position", lambda: self.raw_image(position=0, found_item=self.item))
        self.rejected("item_image_unique_lost_position", lambda: self.raw_image(position=0, lost_report=self.report))

    def test_direct_delete_requires_tombstone_and_cannot_be_revived(self):
        image = self.raw_image(position=0, lost_report=self.report)
        queryset = ItemImage.objects.filter(pk=image.pk)
        self.rejected("item_image_deletion_requested", queryset.delete)
        queryset.update(deletion_requested_at=timezone.now())
        self.rejected("item_image_immutable_links", lambda: queryset.update(deletion_requested_at=None))


class ImageConcurrencyTests(ImageFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()
        self.use_private_storage()

    def test_concurrent_uploads_append_at_distinct_positions(self):
        start = Barrier(2)

        def upload():
            try:
                start.wait(timeout=5)
                return self.lost_upload().position
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(upload) for _ in range(2)]
            self.assertCountEqual([future.result(timeout=10) for future in futures], [0, 1])
        self.assertEqual(len(list(self.root.glob("original/*.png"))), 2)
