from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from audit.services import record_event
from inventory.authorization import public_found_items
from inventory.lost_reports import open_lost_report, select_lost_report_location
from inventory.models import FoundItem, LostReport
from inventory.services import accept_found_report, submit_found_report

from . import handover, verification
from .models import Claim, ClaimEvidence, Handover, VerificationRisk
from .test_verification import VerificationFixtures


class PickupFixtures(VerificationFixtures):
    def schedule(self, claim, **changes):
        defaults = dict(actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk)
        return handover.schedule_handover(**(defaults | changes))

    def cancel(self, attempt, **changes):
        defaults = dict(actor=self.staff, organization_id=self.organization.pk, handover_id=attempt.pk)
        return handover.cancel_handover(**(defaults | changes))

    def complete(self, attempt, **changes):
        defaults = dict(
            actor=self.staff, organization_id=self.organization.pk, handover_id=attempt.pk,
            confirmed_recipient_id=self.owner.pk, acknowledged=True, observed_risk=VerificationRisk.ORDINARY,
        )
        return handover.complete_handover(**(defaults | changes))

    def approved_with_link(self):
        select_lost_report_location(actor=self.owner, report_id=self.own_report.pk, location_id=self.custody.pk)
        open_lost_report(actor=self.owner, report_id=self.own_report.pk)
        claim = self.submit(lost_report_id=self.own_report.pk)
        self.add_evidence(claim, statement="Synthetic ownership evidence")
        self.start(claim)
        return self.approve(claim)


class HandoverTests(PickupFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_release_fulfills_winner_expires_competitor_and_resolves_only_linked_report(self):
        competitor = self.review(claimant=self.competitor)
        claim = self.approved_with_link()
        attempt = self.schedule(claim)
        completed = self.complete(attempt, resolve_linked_report=True)
        self.assertEqual(self.complete(attempt).confirmation_reference, completed.confirmation_reference)
        self.assertEqual(completed.completed_by, self.staff)
        self.assertRegex(completed.confirmation_reference, r"^[0-9a-f]{32}$")
        for instance, expected in [
            (claim, Claim.Status.FULFILLED), (competitor, Claim.Status.EXPIRED),
            (self.item, FoundItem.Status.RETURNED), (self.own_report, LostReport.Status.RESOLVED),
            (self.other_report, LostReport.Status.DRAFT),
        ]:
            instance.refresh_from_db()
            self.assertEqual(instance.status, expected)
        self.assertFalse(public_found_items().filter(pk=self.item.pk).exists())
        event = AuditLog.objects.get(action=Action.HANDOVER_COMPLETED)
        self.assertEqual(event.subject_id, attempt.pk)
        self.assertEqual(event.metadata, {"found_item_id": self.item.pk})

    def test_verified_receipt_and_recovery_credit_are_distinct(self):
        report = submit_found_report(
            reporter=self.competitor, organization_id=self.organization.pk, intake_location_id=self.custody.pk,
            category_id=self.category.pk, description_en="Synthetic wallet", found_location_id=self.custody.pk,
        )
        self.item = accept_found_report(
            actor=self.staff, organization_id=self.organization.pk, report_id=report.pk,
            received_at=timezone.now(), description_en="Synthetic wallet",
        )
        FoundItem.objects.filter(pk=self.item.pk).update(status=FoundItem.Status.LISTED)
        attempt = self.schedule(self.approve(self.review()))
        self.complete(attempt)
        receipt = AuditLog.objects.get(action=Action.FOUND_REPORT_ACCEPTED)
        recovery = AuditLog.objects.get(action=Action.HANDOVER_COMPLETED)
        self.assertEqual(receipt.subject_id, report.pk)
        self.assertEqual(receipt.metadata, {"found_item_id": self.item.pk, "finder_id": self.competitor.pk})
        self.assertEqual(recovery.metadata, receipt.metadata | {"source_report_id": report.pk})
        self.assertLess(receipt.pk, recovery.pk)

    def test_cancel_without_clearing_can_reschedule_but_old_attempt_cannot_release_or_revoke(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        with self.assertRaises(ValidationError):
            self.schedule(claim)
        self.assertEqual(self.cancel(attempt).status, Handover.Status.CANCELLED)
        self.assertEqual(self.cancel(attempt).status, Handover.Status.CANCELLED)
        current = self.schedule(claim)
        with self.assertRaises(ValidationError):
            self.cancel(attempt, clear_approval=True)
        with self.assertRaises(ValidationError):
            self.complete(attempt)
        self.complete(current)
        self.assertEqual(AuditLog.objects.filter(action=Action.HANDOVER_CANCELLED).count(), 1)

    def test_cancel_with_revocation_keeps_historical_approval_and_holds_item(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        self.cancel(attempt, clear_approval=True, notes="Synthetic private review note")
        self.cancel(attempt, clear_approval=True)
        claim.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((claim.status, claim.approved_by), (Claim.Status.CANCELLED, self.staff))
        self.assertIsNotNone(claim.approved_at)
        self.assertEqual(self.item.status, FoundItem.Status.HELD)
        self.assertEqual(AuditLog.objects.filter(action=Action.CLAIM_APPROVAL_REVOKED).count(), 1)
        self.assertFalse(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).exists())

    def test_direct_approval_revocation_cancels_pickup(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        verification.revoke_claim_approval(actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Handover.Status.CANCELLED)
        self.assertTrue(AuditLog.objects.filter(action=Action.HANDOVER_CANCELLED, subject_id=attempt.pk).exists())

    def test_release_requires_current_custody_scope_and_cannot_use_stale_pickup(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        for actor, org in [(self.unassigned, self.organization), (self.other_staff, self.other_org)]:
            with self.subTest(actor=actor), self.assertRaises(Handover.DoesNotExist):
                self.complete(attempt, actor=actor, organization_id=org.pk)
        self.assignment.is_active = False
        self.assignment.save(update_fields=["is_active"])
        with self.assertRaises(Handover.DoesNotExist):
            self.complete(attempt)
        self.assignment.is_active = True
        self.assignment.save(update_fields=["is_active"])
        self.assignment.membership.is_active = False
        self.assignment.membership.save(update_fields=["is_active"])
        with self.assertRaises(Handover.DoesNotExist):
            self.complete(attempt)
        self.assignment.membership.is_active = True
        self.assignment.membership.save(update_fields=["is_active"])
        FoundItem.objects.filter(pk=self.item.pk).update(custody_location=self.destination)
        with self.assertRaises(Handover.DoesNotExist):
            self.complete(attempt)
        with self.assertRaisesMessage(ValidationError, "stale custody"):
            self.complete(attempt, actor=self.destination_staff)
        self.cancel(attempt, actor=self.destination_staff)
        new_attempt = self.schedule(claim, actor=self.destination_staff)
        self.assertEqual(new_attempt.location, self.destination)
        self.complete(new_attempt, actor=self.destination_staff)

    def test_recipient_acknowledgement_and_reference_privacy(self):
        claim = self.approve(self.review())
        self.assign(self.owner, self.custody)
        attempt = self.schedule(claim)
        with self.assertRaises(Claim.DoesNotExist):
            self.schedule(claim, actor=self.owner)
        for invalid in ({"confirmed_recipient_id": self.competitor.pk}, {"acknowledged": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                self.complete(attempt, **invalid)
        self.complete(attempt)
        for details in (
            handover.claimant_handovers(self.owner).get(),
            handover.assigned_handovers(self.staff, self.organization.pk).get(),
        ):
            self.assertNotIn("confirmation_reference", details)
        self.assertFalse(handover.claimant_handovers(self.competitor).exists())
        self.assertFalse(handover.assigned_handovers(self.other_staff, self.other_org.pk).exists())

    def test_post_approval_escalation_requires_fresh_authorized_independent_proof(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        with self.assertRaisesMessage(ValidationError, "Record the elevated risk"):
            self.complete(attempt, observed_risk=VerificationRisk.ELEVATED)
        verification.escalate_claim_risk(actor=self.staff, organization_id=self.organization.pk, claim_id=claim.pk)
        with self.assertRaisesMessage(ValidationError, "requires independent verification"):
            self.complete(attempt)
        with self.assertRaises(PermissionDenied):
            self.verify_independently(claim, actor=self.staff)
        self.verify_independently(claim)
        self.second_assignment.is_active = False
        self.second_assignment.save(update_fields=["is_active"])
        with self.assertRaises(PermissionDenied):
            self.complete(attempt)
        self.second_assignment.is_active = True
        self.second_assignment.save(update_fields=["is_active"])
        self.complete(attempt, observed_risk=VerificationRisk.ELEVATED)

    def test_late_evidence_invalidates_release_even_with_previous_independent_proof(self):
        claim = self.review(risk_level=VerificationRisk.ELEVATED)
        self.verify_independently(claim)
        attempt = self.schedule(self.approve(claim))
        ClaimEvidence.objects.create(claim=claim, statement="Synthetic later evidence")
        with self.assertRaisesMessage(ValidationError, "evidence changed after approval"):
            self.complete(attempt)
        self.assertFalse(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).exists())

    def test_audit_failure_rolls_back_pickup_claims_item_and_report(self):
        competitor = self.submit(actor=self.competitor)
        claim = self.approved_with_link()
        attempt = self.schedule(claim)
        with patch("claims.handover.record_event", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaises(RuntimeError):
                self.complete(attempt, resolve_linked_report=True)
        for instance, expected in [
            (attempt, Handover.Status.SCHEDULED), (claim, Claim.Status.APPROVED),
            (competitor, Claim.Status.SUBMITTED), (self.item, FoundItem.Status.RESERVED),
            (self.own_report, LostReport.Status.OPEN),
        ]:
            instance.refresh_from_db()
            self.assertEqual(instance.status, expected)
        self.assertEqual(attempt.confirmation_reference, "")
        self.assertFalse(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).exists())

    def test_database_blocks_wrong_tenant_and_wrong_claim_item(self):
        claim = self.approve(self.review())
        params = dict(
            claim=claim, found_item=self.item, organization=self.organization, location=self.custody,
            scheduled_for=timezone.now(),
        )
        other_item = FoundItem.objects.create(
            organization=self.organization, custody_location=self.custody, category=self.category,
            description_en="Synthetic other item", found_location=self.custody, received_by=self.staff, received_at=timezone.now(),
        )
        for change, constraint in [
            ({"location": self.other_location}, "handover_location_org_fk"),
            ({"found_item": other_item}, "handover_claim_item_org_fk"),
        ]:
            with self.subTest(change=change), self.assertRaisesMessage(IntegrityError, constraint), transaction.atomic():
                Handover.objects.bulk_create([Handover(**(params | change))])

    def test_database_blocks_duplicate_attempt_release_and_terminal_edits(self):
        claim = self.approve(self.review())
        attempt = self.schedule(claim)
        params = dict(
            claim=claim, found_item=self.item, organization=self.organization, location=self.custody,
            scheduled_for=timezone.now(),
        )
        with self.assertRaisesMessage(IntegrityError, "handover_one_scheduled_per_item"), transaction.atomic():
            Handover.objects.create(**params)
        attempted_update = dict(
            status=Handover.Status.COMPLETED, completed_at=timezone.now(), confirmation_reference=uuid4().hex,
        )
        with self.assertRaisesMessage(IntegrityError, "claimant cannot complete"), transaction.atomic():
            Handover.objects.filter(pk=attempt.pk).update(completed_by=self.owner, **attempted_update)
        completed = self.complete(attempt)
        other = Handover.objects.create(**params)
        with self.assertRaisesMessage(IntegrityError, "handover_one_completed_per_item"), transaction.atomic():
            Handover.objects.filter(pk=other.pk).update(
                completed_by=self.staff, **(attempted_update | {"completed_at": timezone.now()}),
            )
        with self.assertRaisesMessage(DatabaseError, "terminal handover"), transaction.atomic():
            Handover.objects.filter(pk=completed.pk).update(status=Handover.Status.CANCELLED)
        with self.assertRaisesMessage(DatabaseError, "cannot be deleted"), transaction.atomic():
            Handover.objects.filter(pk=completed.pk).delete()
        with self.assertRaisesMessage(IntegrityError, "audit_one_handover_recovery"), transaction.atomic():
            record_event(
                organization_id=self.organization.pk, actor=self.staff, action=Action.HANDOVER_COMPLETED,
                subject=completed, metadata={"found_item_id": self.item.pk},
            )


class HandoverConcurrencyTests(PickupFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()

    def test_concurrent_completion_returns_same_reference_and_one_recovery_event(self):
        attempt = self.schedule(self.approve(self.review()))
        barrier = Barrier(2)

        def release(actor):
            try:
                barrier.wait(timeout=10)
                return self.complete(attempt, actor=actor).confirmation_reference
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(release, self.staff)
            second = executor.submit(release, self.reviewer_two)
            self.assertEqual(first.result(timeout=20), second.result(timeout=20))
        self.assertEqual(Handover.objects.filter(status=Handover.Status.COMPLETED).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=Action.HANDOVER_COMPLETED).count(), 1)
