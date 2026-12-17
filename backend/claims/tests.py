from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image

from inventory import publication
from inventory.models import Category, FoundItem, LostReport
from organizations.models import Location, Organization, OrganizationMembership

from . import authorization, services
from .models import UNIQUE_ACTIVE_CLAIM, Claim, ClaimEvidence


def synthetic_png():
    buffer = BytesIO()
    with Image.new("RGB", (3, 4), (11, 88, 120)) as image:
        image.save(buffer, "PNG")
    return buffer.getvalue()


class ClaimFixtures:
    @classmethod
    def create_fixtures(cls):
        cls.organization = Organization.objects.create(
            name="Station", slug="station", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.other_org = Organization.objects.create(
            name="Airport", slug="airport", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.custody = cls.organization.locations.create(code="custody", name="Custody")
        cls.destination = cls.organization.locations.create(code="destination", name="Destination")
        cls.other_location = cls.other_org.locations.create(code="other", name="Other")
        users = get_user_model().objects
        cls.owner = users.create_user("owner", "owner@example.test")
        cls.competitor = users.create_user("competitor", "competitor@example.test")
        cls.staff = users.create_user("staff", "staff@example.test")
        cls.destination_staff = users.create_user("receiver", "receiver@example.test")
        cls.other_staff = users.create_user("other", "other@example.test")
        cls.unassigned = users.create_user("unassigned", "unassigned@example.test")
        cls.assignment = cls.assign(cls.staff, cls.custody)
        cls.assign(cls.destination_staff, cls.destination)
        cls.assign(cls.other_staff, cls.other_location)
        cls.organization.memberships.create(user=cls.unassigned, role=OrganizationMembership.Role.ADMIN)
        cls.category = Category.objects.create(code="wallet", name_en="Wallet")
        cls.item = FoundItem.objects.create(
            organization=cls.organization, custody_location=cls.custody, category=cls.category,
            description_en="Wallet", found_location_hint="Private fixture",
            received_by=cls.staff, received_at=timezone.now(),
        )
        cls.own_report = LostReport.objects.create(owner=cls.owner, category=cls.category, description_en="Private description")
        cls.other_report = LostReport.objects.create(
            owner=cls.competitor, category=cls.category, description_ml="സ്വകാര്യ വിവരണം",
        )
        cls.publish_fixture(cls.item, cls.organization, cls.staff, cls.unassigned)
        cls.item.refresh_from_db()

    @staticmethod
    def publish_fixture(item, organization, staff, admin, *, description_en="Wallet", description_ml=""):
        args = dict(organization_id=organization.pk, item_id=item.public_id)
        review = publication.request_publication(
            actor=staff, description_en=description_en, description_ml=description_ml, reviewed=True, **args,
        )
        if not review.preview_tokens:
            publication.approve_photo_exception(actor=admin, revision=review.revision, reason="privacy", **args)
        return publication.publish(actor=admin, revision=review.revision, sensitive=True, reviewed=True, **args)


    @classmethod
    def assign(cls, staff, location):
        org = location.organization
        membership = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF)
        return org.staff_location_assignments.create(membership=membership, location=location)

    def use_storage(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(PRIVATE_CLAIM_EVIDENCE_ROOT=self.root))

    def submit(self, **changes):
        defaults = {"actor": self.owner, "found_item_id": self.item.pk}
        return services.submit_claim(**(defaults | changes))

    def add_evidence(self, claim, **changes):
        defaults = {"actor": self.owner, "claim_id": claim.pk}
        return services.add_claim_evidence(**(defaults | changes))


class ClaimWorkflowTests(ClaimFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_submit_derives_tenant_and_accepts_only_own_optional_report(self):
        claim = self.submit(lost_report_id=self.own_report.pk)
        competing = self.submit(actor=self.competitor)
        self.assertEqual(claim.organization, self.organization)
        self.assertEqual(claim.claimant, self.owner)
        self.assertEqual(claim.lost_report, self.own_report)
        self.assertEqual(claim.status, Claim.Status.SUBMITTED)
        self.assertIsNone(claim.approved_by)
        self.assertIsNone(competing.lost_report)
        self.assertFalse(self.organization.memberships.filter(user=self.owner).exists())
        with self.assertRaises(LostReport.DoesNotExist):
            self.submit(lost_report_id=self.other_report.pk)
        self.assertEqual(Claim.objects.count(), 2)

    def test_submission_requires_active_account_and_publicly_eligible_found_item(self):
        with self.assertRaises(PermissionDenied):
            self.submit(actor=AnonymousUser())
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.submit()
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=True)

        for model, pk, values in [
            (FoundItem, self.item.pk, {"status": FoundItem.Status.HELD}),
            (FoundItem, self.item.pk, {"status": FoundItem.Status.RESERVED}),
            (Organization, self.organization.pk, {"status": Organization.Status.SUSPENDED}),
            (Organization, self.organization.pk, {"public_catalog_enabled": False}),
            (Location, self.custody.pk, {"is_active": False}),
        ]:
            with self.subTest(values=values), transaction.atomic():
                queryset = model.objects.filter(pk=pk)
                queryset.update(**values)
                with self.assertRaises(FoundItem.DoesNotExist):
                    self.submit()
                transaction.set_rollback(True)
        self.assertFalse(Claim.objects.exists())

    def test_duplicate_active_claim_conflicts_without_changing_existing_claim(self):
        first = self.submit()
        for status in [Claim.Status.SUBMITTED, Claim.Status.UNDER_REVIEW, Claim.Status.APPROVED]:
            with self.subTest(status=status):
                approval = {"approved_by": self.staff, "approved_at": timezone.now()} if status == Claim.Status.APPROVED else {}
                Claim.objects.filter(pk=first.pk).update(status=status, **approval)
                with self.assertRaises(ValidationError) as rejected:
                    self.submit()
                self.assertEqual(rejected.exception.code, "duplicate_active_claim")
        self.assertEqual(Claim.objects.count(), 1)

    def test_withdrawal_preserves_history_and_releases_active_slot(self):
        first = self.submit()
        evidence = self.add_evidence(first, statement="Synthetic detail")
        with self.assertRaises(Claim.DoesNotExist):
            services.withdraw_claim(actor=self.competitor, claim_id=first.pk)
        for _ in range(2):
            withdrawn = services.withdraw_claim(actor=self.owner, claim_id=first.pk)
        self.assertEqual(withdrawn.status, Claim.Status.WITHDRAWN)
        self.assertTrue(first.evidence.filter(pk=evidence.pk).exists())
        with self.assertRaises(ValidationError):
            self.add_evidence(first, statement="Too late")
        replacement = self.submit()
        self.assertNotEqual(first.pk, replacement.pk)

    def test_current_staff_projection_excludes_linked_lost_report(self):
        claim = self.submit(lost_report_id=self.own_report.pk)
        private_row = authorization.claimant_claims(self.owner).get(pk=claim.pk)
        self.assertEqual(private_row.lost_report_id, self.own_report.pk)
        self.assertFalse(authorization.claimant_claims(self.competitor).exists())
        details = authorization.assigned_claims(self.staff, self.organization.pk).get()
        self.assertEqual(details["id"], claim.pk)
        self.assertNotIn("lost_report_id", details)
        self.assertNotIn("lost_report", details)
        self.assertNotIn("Private description", str(details))
        self.assertFalse(authorization.assigned_claims(self.staff, self.other_org.pk).exists())
        self.assertFalse(authorization.assigned_claims(self.other_staff, self.organization.pk).exists())


class ClaimEvidenceTests(ClaimFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def setUp(self):
        self.use_storage()
        self.claim = self.submit(lost_report_id=self.own_report.pk)

    def test_statement_only_attachment_only_and_both_are_supported(self):
        text = self.add_evidence(self.claim, statement="  Synthetic description  ")
        photo = self.add_evidence(self.claim, source=BytesIO(synthetic_png()))
        both = self.add_evidence(self.claim, statement="മേൽവിലാസമില്ലാത്ത തെളിവ്", source=BytesIO(synthetic_png()))
        self.assertEqual(text.statement, "Synthetic description")
        self.assertFalse(text.attachment)
        self.assertEqual(photo.statement, "")
        self.assertRegex(photo.attachment.name, r"^evidence/[0-9a-f]{32}\.png$")
        self.assertTrue(both.attachment)
        self.assertEqual([row["has_attachment"] for row in authorization.claimant_evidence(self.owner, self.claim.pk)],
                         [False, True, True])
        self.assertEqual((self.root / photo.attachment.name).stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileNotFoundError):
            services.open_claimant_attachment(actor=self.owner, claim_id=self.claim.pk, evidence_id=text.public_id)

    def test_non_finder_staff_cannot_append_evidence_and_owners_can_append_under_review(self):
        with self.assertRaises(Claim.DoesNotExist):
            self.add_evidence(self.claim, actor=self.staff, statement="Not the claimant")
        Claim.objects.filter(pk=self.claim.pk).update(status=Claim.Status.UNDER_REVIEW)
        self.assertTrue(self.add_evidence(self.claim, statement="Follow-up from claimant").pk)

    def test_evidence_and_attachment_access_follow_current_custody(self):
        evidence = self.add_evidence(self.claim, statement="One private clue", source=BytesIO(synthetic_png()))
        row = authorization.assigned_evidence(self.staff, self.organization.pk, self.claim.pk).get()
        self.assertEqual(row["statement"], evidence.statement)
        self.assertNotIn("attachment", row)
        self.assertNotIn("lost_report_id", row)
        with services.open_assigned_attachment(
            actor=self.staff, organization_id=self.organization.pk, claim_id=self.claim.pk,
            evidence_id=evidence.public_id,
        ) as file:
            self.assertEqual(file.read(), synthetic_png())
        for actor in [self.other_staff, self.unassigned, self.destination_staff, AnonymousUser()]:
            with self.subTest(actor=actor):
                self.assertFalse(authorization.assigned_evidence(actor, self.organization.pk, self.claim.pk).exists())
                with self.assertRaises(ClaimEvidence.DoesNotExist):
                    services.open_assigned_attachment(
                        actor=actor, organization_id=self.organization.pk, claim_id=self.claim.pk,
                        evidence_id=evidence.public_id,
                    )
        self.assertFalse(authorization.assigned_evidence(self.staff, self.other_org.pk, self.claim.pk).exists())

        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD, custody_location=self.destination)
        self.assertFalse(authorization.assigned_evidence(self.staff, self.organization.pk, self.claim.pk).exists())
        self.assertTrue(authorization.assigned_evidence(self.destination_staff, self.organization.pk, self.claim.pk).exists())
        with services.open_claimant_attachment(
            actor=self.owner, claim_id=self.claim.pk, evidence_id=evidence.public_id,
        ) as file:
            self.assertEqual(file.read(), synthetic_png())
        self.assertFalse(authorization.claimant_evidence(self.competitor, self.claim.pk).exists())

    def test_revoked_staff_membership_and_account_deactivation_deny_access(self):
        evidence = self.add_evidence(self.claim, statement="Synthetic detail")
        self.assignment.membership.is_active = False
        self.assignment.membership.save(update_fields=["is_active"])
        self.assertFalse(authorization.assigned_evidence(self.staff, self.organization.pk, self.claim.pk).exists())
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assertFalse(authorization.claimant_evidence(self.owner, self.claim.pk).exists())
        with self.assertRaises(ClaimEvidence.DoesNotExist):
            services.open_claimant_attachment(actor=self.owner, claim_id=self.claim.pk, evidence_id=evidence.public_id)

    def test_assigned_staff_use_owner_scope_for_their_own_claim(self):
        claim = self.submit(actor=self.staff)
        self.add_evidence(claim, actor=self.staff, statement="Claimant statement")
        self.assertTrue(authorization.claimant_evidence(self.staff, claim.pk).exists())
        self.assertFalse(authorization.assigned_evidence(self.staff, self.organization.pk, claim.pk).exists())

    def test_attachment_cannot_be_accessed_through_a_different_claim_or_media_url(self):
        evidence = self.add_evidence(self.claim, source=BytesIO(synthetic_png()))
        another_claim = self.submit(actor=self.competitor)
        with self.assertRaises(ClaimEvidence.DoesNotExist):
            services.open_claimant_attachment(
                actor=self.competitor, claim_id=another_claim.pk, evidence_id=evidence.public_id,
            )
        with self.assertRaises(ClaimEvidence.DoesNotExist):
            services.open_assigned_attachment(
                actor=self.staff, organization_id=self.organization.pk, claim_id=another_claim.pk,
                evidence_id=evidence.public_id,
            )
        with self.assertRaises(NotImplementedError):
            _ = evidence.attachment.url
        self.assertEqual(self.client.get(f"/media/{evidence.attachment.name}").status_code, 404)
        self.assertEqual(self.client.get(f"/item-images/public/{evidence.public_id}/").status_code, 404)

    def test_blank_statement_or_invalid_upload_does_not_create_row_or_file(self):
        for kwargs in [
            {"statement": " \t "},
            {"statement": "a" * 4001},
            {"statement": "Fixture", "source": BytesIO(b"%PDF-unsupported fixture")},
            {"source": BytesIO(synthetic_png()[:30])},
            {"source": BytesIO(b"x" * (8 * 1024 * 1024 + 1))},
        ]:
            with self.subTest(fields=list(kwargs)), self.assertRaises(ValidationError):
                self.add_evidence(self.claim, **kwargs)
        self.assertFalse(ClaimEvidence.objects.exists())
        self.assertFalse(list(self.root.rglob("*")))

    def test_failed_database_insert_compensates_attachment_write(self):
        with patch("claims.services.ClaimEvidence.objects.create", side_effect=IntegrityError("Fixture failure")):
            with self.assertRaises(IntegrityError):
                self.add_evidence(self.claim, source=BytesIO(synthetic_png()))
        self.assertFalse(ClaimEvidence.objects.exists())
        self.assertFalse(list(self.root.rglob("*.png")))

    def test_model_cannot_store_raw_upload_or_remove_attachment(self):
        with self.assertRaises(ValidationError), transaction.atomic():
            ClaimEvidence.objects.create(
                claim=self.claim, attachment=SimpleUploadedFile("unsafe.png", b"not an image"),
            )
        evidence = self.add_evidence(self.claim, source=BytesIO(synthetic_png()))
        with self.assertRaises(ValidationError):
            evidence.attachment.delete()
        self.assertTrue((self.root / evidence.attachment.name).exists())


class ClaimDatabaseTests(ClaimFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def rejected(self, constraint, operation):
        with self.assertRaises(IntegrityError) as failure, transaction.atomic():
            operation()
        self.assertEqual(failure.exception.__cause__.diag.constraint_name, constraint)

    def test_composite_foreign_keys_reject_wrong_tenant_and_wrong_report_owner(self):
        self.rejected(
            "claim_item_same_organization",
            lambda: Claim.objects.create(found_item=self.item, organization=self.other_org, claimant=self.owner),
        )
        self.rejected(
            "claim_lost_report_owned_by_claimant",
            lambda: Claim.objects.create(
                found_item=self.item, organization=self.organization, claimant=self.owner, lost_report=self.other_report,
            ),
        )

    def test_direct_writes_cannot_duplicate_active_claims_or_reassign_identity(self):
        claim = self.submit()
        self.rejected(
            UNIQUE_ACTIVE_CLAIM,
            lambda: Claim.objects.create(found_item=self.item, organization=self.organization, claimant=self.owner),
        )
        self.rejected(
            "claim_immutable_identity",
            lambda: Claim.objects.filter(pk=claim.pk).update(claimant=self.competitor),
        )

    def test_database_rejects_self_approval_and_approval_without_attribution(self):
        claim = self.submit()
        self.rejected(
            "claim_valid_approval",
            lambda: Claim.objects.filter(pk=claim.pk).update(status=Claim.Status.APPROVED),
        )
        self.rejected(
            "claim_valid_approval",
            lambda: Claim.objects.filter(pk=claim.pk).update(
                status=Claim.Status.APPROVED, approved_by=self.owner, approved_at=timezone.now(),
            ),
        )

    def test_evidence_requires_content_and_cannot_move_to_another_claim(self):
        claim = self.submit()
        other_claim = self.submit(actor=self.competitor)
        self.rejected(
            "claim_evidence_has_content",
            lambda: ClaimEvidence.objects.create(claim=claim, statement="\n\t "),
        )
        self.rejected(
            "claim_evidence_valid_key",
            lambda: ClaimEvidence.objects.create(claim=claim, attachment=f"original/{uuid4().hex}.png"),
        )
        evidence = self.add_evidence(claim, statement="Synthetic evidence")
        self.rejected(
            "claim_evidence_immutable_links",
            lambda: ClaimEvidence.objects.filter(pk=evidence.pk).update(claim=other_claim),
        )


class ConcurrentClaimTests(ClaimFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()

    def _submit_together(self, actors):
        start = Barrier(len(actors))

        def submit(actor):
            try:
                start.wait(timeout=5)
                return self.submit(actor=actor).status
            except ValidationError as error:
                return error.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(actors)) as pool:
            return list(pool.map(submit, actors))

    def test_concurrent_submissions_by_same_claimant_have_one_success(self):
        self.assertCountEqual(
            self._submit_together([self.owner, self.owner]), [Claim.Status.SUBMITTED, "duplicate_active_claim"],
        )
        self.assertEqual(Claim.objects.filter(found_item=self.item, claimant=self.owner).count(), 1)

    def test_concurrent_submissions_by_different_claimants_both_succeed(self):
        self.assertCountEqual(
            self._submit_together([self.owner, self.competitor]), [Claim.Status.SUBMITTED, Claim.Status.SUBMITTED],
        )
        self.assertCountEqual(
            Claim.objects.filter(found_item=self.item).values_list("claimant_id", flat=True),
            [self.owner.pk, self.competitor.pk],
        )
