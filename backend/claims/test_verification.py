from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from inventory.authorization import public_found_items
from inventory.image_services import add_found_image, approve_found_image, prepare_found_image_preview
from inventory.models import FoundItem
from organizations.models import Organization, OrganizationMembership

from . import services, verification
from .models import Claim, VerificationDecision, VerificationLog, VerificationRisk
from .tests import ClaimFixtures, synthetic_png


class VerificationFixtures(ClaimFixtures):
    @classmethod
    def create_fixtures(cls):
        super().create_fixtures()
        cls.reviewer_two = type(cls.owner).objects.create_user("second-reviewer", "second-reviewer@example.test")
        cls.second_assignment = cls.assign(cls.reviewer_two, cls.custody)

    def start(self, claim, *, actor=None, risk_level=VerificationRisk.ORDINARY):
        return verification.start_claim_review(
            actor=actor or self.staff, organization_id=self.organization.pk, claim_id=claim.pk, risk_level=risk_level,
        )

    def verify_independently(self, claim, *, actor=None, notes=""):
        return verification.independently_verify_claim(
            actor=actor or self.reviewer_two, organization_id=self.organization.pk, claim_id=claim.pk, notes=notes,
        )

    def approve(self, claim, *, actor=None, notes=""):
        return verification.approve_claim(
            actor=actor or self.staff, organization_id=self.organization.pk, claim_id=claim.pk, notes=notes,
        )

    def review(self, *, actor=None, claimant=None, risk_level=VerificationRisk.ORDINARY):
        claimant = claimant or self.owner
        claim = self.submit(actor=claimant)
        self.add_evidence(claim, actor=claimant, statement="Synthetic proof")
        return self.start(claim, actor=actor, risk_level=risk_level)


class VerificationWorkflowTests(VerificationFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_review_start_records_primary_and_risk_without_reserving(self):
        claim = self.submit()
        self.start(claim, risk_level=VerificationRisk.ELEVATED)
        self.start(claim, risk_level=VerificationRisk.ELEVATED)
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(claim.status, Claim.Status.UNDER_REVIEW)
        self.assertEqual(claim.primary_reviewer, self.staff)
        self.assertEqual(claim.verification_risk, VerificationRisk.ELEVATED)
        self.assertEqual(self.item.status, FoundItem.Status.LISTED)
        self.assertEqual(AuditLog.objects.get(action=Action.CLAIM_REVIEW_STARTED).metadata, {"risk_level": "elevated"})

    def test_evidence_requests_are_visible_to_claimant_without_reviewer_notes(self):
        claim = self.review()
        request = verification.request_claim_evidence(
            actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk,
            notes="Private staff rationale",
        )
        self.assertEqual(request.decision, VerificationDecision.EVIDENCE_REQUESTED)
        self.assertEqual(request.notes, "Private staff rationale")
        result = verification.claimant_evidence_requests(self.owner, claim.pk).get()
        self.assertEqual(set(result), {"id", "created_at"})
        self.assertFalse(verification.claimant_evidence_requests(self.competitor, claim.pk).exists())
        self.assertEqual(
            verification.assigned_verification_log(self.staff, self.organization.pk, claim.pk).get()["notes"],
            "Private staff rationale",
        )
        self.assertFalse(verification.assigned_verification_log(self.other_staff, self.other_org.pk, claim.pk).exists())
        audit = AuditLog.objects.get(action=Action.CLAIM_EVIDENCE_REQUESTED)
        self.assertEqual(audit.metadata, {"risk_level": "ordinary"})
        self.assertNotIn("Private staff rationale", str(audit.metadata))

    def test_ordinary_approval_reserves_item_and_keeps_other_claim_pending(self):
        claim = self.review()
        competitor = self.submit(actor=self.competitor)
        approved = self.approve(claim, notes="Private review rationale")
        self.item.refresh_from_db()
        competitor.refresh_from_db()
        log = VerificationLog.objects.get(claim=claim, decision=VerificationDecision.VERIFIED)
        self.assertEqual((approved.status, approved.approved_by), (Claim.Status.APPROVED, self.staff))
        self.assertIsNotNone(approved.approved_at)
        self.assertEqual(self.item.status, FoundItem.Status.RESERVED)
        self.assertEqual(competitor.status, Claim.Status.SUBMITTED)
        self.assertEqual(log.actor, self.staff)
        self.assertEqual(AuditLog.objects.get(action=Action.CLAIM_APPROVED).metadata, {"risk_level": "ordinary"})
        self.assertFalse(public_found_items().filter(pk=self.item.pk).exists())
        with self.assertRaises(FoundItem.DoesNotExist):
            self.submit(actor=self.reviewer_two)

    def test_existing_public_derivative_stops_serving_when_item_is_reserved(self):
        claim = self.review()
        with TemporaryDirectory() as photo_root, override_settings(PRIVATE_ITEM_IMAGE_ROOT=Path(photo_root)):
            image = add_found_image(
                actor=self.staff, organization_id=self.organization.pk, item_id=self.item.pk,
                source=BytesIO(synthetic_png()),
            )
            image = prepare_found_image_preview(actor=self.staff, organization_id=self.organization.pk, image_id=image.pk)
            approve_found_image(
                actor=self.staff, organization_id=self.organization.pk, image_id=image.pk,
                preview_token=image.preview_token,
            )
            review = self.publish_fixture(self.item, self.organization, self.staff, self.unassigned)
            url = reverse("public-item-image", args=[review.revision, image.public_id])
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(b"".join(response.streaming_content))
            self.approve(claim)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_positive_verification_requires_evidence_and_approval_of_listed_item(self):
        claim = self.start(self.submit())
        with self.assertRaisesMessage(ValidationError, "requires claimant evidence"):
            self.approve(claim)
        self.add_evidence(claim, statement="Synthetic proof")
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD)
        with self.assertRaisesMessage(ValidationError, "unreserved listed item"):
            self.approve(claim)
        self.assertFalse(VerificationLog.objects.filter(claim=claim).exists())

    def test_elevated_approval_requires_distinct_current_independent_reviewer(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        with self.assertRaisesMessage(ValidationError, "requires independent verification"):
            self.approve(claim)
        with self.assertRaises(PermissionDenied):
            self.verify_independently(claim, actor=self.staff)
        proof = self.verify_independently(claim)
        with self.assertRaises(PermissionDenied):
            self.approve(claim, actor=self.reviewer_two)
        approved = self.approve(claim)
        self.assertEqual(proof.actor, self.reviewer_two)
        self.assertEqual(approved.approved_by, self.staff)
        self.assertEqual(VerificationLog.objects.filter(claim=claim).count(), 2)

    def test_escalation_keeps_elevated_risk_until_independent_verification(self):
        claim = self.review()
        verification.escalate_claim_risk(actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk)
        with self.assertRaises(ValidationError):
            self.start(claim, risk_level=VerificationRisk.ORDINARY)
        with self.assertRaisesMessage(ValidationError, "requires independent verification"):
            self.approve(claim)
        self.verify_independently(claim)
        self.assertEqual(self.approve(claim).verification_risk, VerificationRisk.ELEVATED)
        self.assertEqual(AuditLog.objects.get(action=Action.CLAIM_RISK_ESCALATED).metadata, {"risk_level": "elevated"})

    def test_evidence_request_and_new_evidence_each_invalidate_prior_independent_verification(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        self.verify_independently(claim)
        verification.request_claim_evidence(actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk)
        with self.assertRaisesMessage(ValidationError, "fresh independent verification"):
            self.approve(claim)
        self.verify_independently(claim)
        self.add_evidence(claim, statement="New synthetic evidence")
        with self.assertRaisesMessage(ValidationError, "fresh independent verification"):
            self.approve(claim)
        self.verify_independently(claim)
        self.assertEqual(self.approve(claim).status, Claim.Status.APPROVED)

    def test_independent_reviewer_must_remain_authorized_at_approval(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        self.verify_independently(claim)
        self.second_assignment.is_active = False
        self.second_assignment.save(update_fields=["is_active"])
        with self.assertRaises(PermissionDenied):
            self.approve(claim)
        self.second_assignment.is_active = True
        self.second_assignment.save(update_fields=["is_active"])
        self.second_assignment.membership.is_active = False
        self.second_assignment.membership.save(update_fields=["is_active"])
        with self.assertRaisesMessage(ValidationError, "currently authorized reviewer"):
            self.approve(claim)
        self.assertFalse(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).exists())

    def test_claimant_cannot_review_or_independently_verify_even_if_assigned(self):
        self.assign(self.owner, self.custody)
        claim = self.submit()
        with self.assertRaises(Claim.DoesNotExist):
            self.start(claim, actor=self.owner)
        self.start(claim, risk_level=VerificationRisk.ELEVATED)
        self.add_evidence(claim, statement="Synthetic proof")
        with self.assertRaises(Claim.DoesNotExist):
            self.verify_independently(claim, actor=self.owner)

    def test_staff_scope_requires_selected_organization_current_location_and_active_membership(self):
        claim = self.review()
        with self.assertRaises(Claim.DoesNotExist):
            verification.approve_claim(actor=self.other_staff, organization_id=self.other_org.pk, claim_id=claim.pk)
        with self.assertRaises(Claim.DoesNotExist):
            self.approve(claim, actor=self.unassigned)
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.HELD, custody_location=self.destination)
        with self.assertRaises(Claim.DoesNotExist):
            self.approve(claim)
        FoundItem.objects.filter(pk=self.item.pk).update(custody_location=self.custody)
        self.publish_fixture(self.item, self.organization, self.staff, self.unassigned)
        OrganizationMembership.objects.filter(pk=self.assignment.membership_id).update(is_active=False)
        with self.assertRaises(Claim.DoesNotExist):
            self.approve(claim)
        OrganizationMembership.objects.filter(pk=self.assignment.membership_id).update(is_active=True)
        Organization.objects.filter(pk=self.organization.pk).update(status=Organization.Status.SUSPENDED)
        with self.assertRaises(Claim.DoesNotExist):
            self.approve(claim)

    def test_reject_claim_logs_failure_without_changing_item(self):
        claim = self.review()
        result = verification.reject_claim(
            actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk, notes="Private rationale",
        )
        self.item.refresh_from_db()
        self.assertEqual(result.status, Claim.Status.REJECTED)
        self.assertEqual(self.item.status, FoundItem.Status.LISTED)
        self.assertEqual(VerificationLog.objects.get(claim=claim).decision, VerificationDecision.FAILED)
        self.assertEqual(AuditLog.objects.get(action=Action.CLAIM_REJECTED).metadata, {"risk_level": "ordinary"})

    def test_assigned_staff_revocation_cancels_claim_and_returns_item_to_held(self):
        approved = self.approve(self.review())
        for _ in range(2):
            cancelled = verification.revoke_claim_approval(
                actor=self.reviewer_two, organization_id=self.organization.pk, claim_id=approved.pk,
            )
        self.item.refresh_from_db()
        self.assertEqual(cancelled.status, Claim.Status.CANCELLED)
        self.assertEqual(cancelled.approved_by, approved.approved_by)
        self.assertEqual(cancelled.approved_at, approved.approved_at)
        self.assertEqual(self.item.status, FoundItem.Status.HELD)
        self.assertFalse(public_found_items().filter(pk=self.item.pk).exists())
        self.assertEqual(
            set(VerificationLog.objects.filter(claim=approved).values_list("decision", flat=True)),
            {VerificationDecision.VERIFIED, VerificationDecision.REVOKED},
        )
        self.assertEqual(AuditLog.objects.get(action=Action.CLAIM_APPROVAL_REVOKED).actor, self.reviewer_two)

    def test_audit_failure_rolls_back_verification_claim_and_item(self):
        claim = self.review()
        with patch("claims.verification.record_event", side_effect=IntegrityError("Fixture audit failure")):
            with self.assertRaises(IntegrityError):
                self.approve(claim)
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((claim.status, self.item.status), (Claim.Status.UNDER_REVIEW, FoundItem.Status.LISTED))
        self.assertFalse(claim.verification_logs.exists())
        self.assertFalse(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).exists())

    def test_late_reservation_failure_rolls_back_prior_writes(self):
        claim = self.review()
        with patch("inventory.models.FoundItem.save", side_effect=IntegrityError("Fixture reservation failure")):
            with self.assertRaises(IntegrityError):
                self.approve(claim)
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((claim.status, self.item.status), (Claim.Status.UNDER_REVIEW, FoundItem.Status.LISTED))
        self.assertFalse(claim.verification_logs.exists())
        self.assertFalse(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).exists())


class VerificationDatabaseTests(VerificationFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_direct_insert_cannot_use_claimant_or_primary_as_independent_verifier(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        for actor in [self.staff, self.owner]:
            with self.subTest(actor=actor):
                with self.assertRaises(IntegrityError) as failure, transaction.atomic():
                    VerificationLog.objects.create(
                        claim=claim, actor=actor, decision=VerificationDecision.INDEPENDENT_VERIFIED,
                        risk_level=VerificationRisk.ELEVATED,
                    )
                self.assertEqual(failure.exception.__cause__.diag.constraint_name, "verification_actor_matches_role")

    def test_verification_log_is_immutable_through_orm_and_direct_sql(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        log = self.verify_independently(claim)
        log.notes = "Changed notes"
        with self.assertRaises(PermissionDenied):
            log.save()
        with self.assertRaises(PermissionDenied):
            VerificationLog.objects.filter(pk=log.pk).update(notes="Changed notes")
        with self.assertRaises(PermissionDenied):
            VerificationLog.objects.filter(pk=log.pk).delete()
        for sql in [
            "UPDATE claims_verificationlog SET notes = '' WHERE id = %s",
            "DELETE FROM claims_verificationlog WHERE id = %s",
        ]:
            with self.assertRaises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, [log.pk])
            self.assertEqual(failure.exception.__cause__.sqlstate, "42501")

    def test_audit_trigger_rejects_claim_events_for_wrong_organization(self):
        claim = self.review()
        with self.assertRaises(IntegrityError) as failure, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO audit_auditlog
                    (organization_id, actor_id, action, subject_type, subject_id, metadata, created_at)
                VALUES (%s, %s, 'claim.approved', 'claim', %s, '{"risk_level":"ordinary"}'::jsonb, now())
                """,
                [self.other_org.pk, self.staff.pk, claim.pk],
            )
        self.assertEqual(failure.exception.__cause__.diag.constraint_name, "audit_subject_same_organization")

    def test_postgresql_rejects_second_approved_claim_for_same_item(self):
        winner = self.review()
        competitor = self.submit(actor=self.competitor)
        self.approve(winner)
        with self.assertRaises(IntegrityError) as failure, transaction.atomic():
            Claim.objects.filter(pk=competitor.pk).update(
                status=Claim.Status.APPROVED, approved_by=self.reviewer_two, approved_at=timezone.now(),
            )
        self.assertEqual(failure.exception.__cause__.diag.constraint_name, "claim_one_approved_per_item")


class ConcurrentApprovalTests(VerificationFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()

    def test_two_concurrent_competing_approvals_commit_only_one_reservation(self):
        first = self.review()
        second = self.review(actor=self.reviewer_two, claimant=self.competitor)
        start = Barrier(2)

        def approve(actor, claim):
            try:
                start.wait(timeout=5)
                return self.approve(claim, actor=actor).status
            except ValidationError:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first_result = pool.submit(approve, self.staff, first)
            second_result = pool.submit(approve, self.reviewer_two, second)
            self.assertCountEqual([first_result.result(timeout=10), second_result.result(timeout=10)],
                                  [Claim.Status.APPROVED, "conflict"])
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, FoundItem.Status.RESERVED)
        self.assertCountEqual(self.item.claims.values_list("status", flat=True),
                              [Claim.Status.APPROVED, Claim.Status.UNDER_REVIEW])
        self.assertEqual(VerificationLog.objects.filter(decision=VerificationDecision.VERIFIED).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=Action.CLAIM_APPROVED).count(), 1)
