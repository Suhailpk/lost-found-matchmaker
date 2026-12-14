from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, Event
from time import monotonic, sleep
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from audit.events import Action
from audit.models import AuditLog
from organizations.models import Location, Organization, OrganizationMembership, StaffLocationAssignment

from . import services
from .authorization import assigned_found_items, assigned_found_reports, assigned_private_details, own_found_reports
from .models import Category, FoundItem, FoundReport, ItemPrivateDetail


class IntakeFixtures:
    @classmethod
    def create_fixtures(cls):
        cls.organization = Organization.objects.create(name="Station", slug="station", status=Organization.Status.ACTIVE)
        cls.other = Organization.objects.create(name="Airport", slug="airport", status=Organization.Status.ACTIVE)
        cls.intake = cls.organization.locations.create(code="intake", name="Intake")
        cls.storage = cls.organization.locations.create(code="storage", name="Storage")
        cls.discovery = cls.organization.locations.create(code="platform", name="Platform")
        cls.other_location = cls.other.locations.create(code="intake", name="Intake")
        cls.category = Category.objects.create(code="bag", name_en="Bag", name_ml="ബാഗ്")
        cls.reporter = get_user_model().objects.create_user("finder", "finder@example.test")
        cls.actor = get_user_model().objects.create_user("custodian", "custodian@example.test")
        cls.second_actor = get_user_model().objects.create_user("relief", "relief@example.test")
        cls.membership = cls.assign(cls.actor, cls.intake, cls.storage)
        cls.assign(cls.second_actor, cls.intake)

    @classmethod
    def assign(cls, user, *locations):
        membership = cls.organization.memberships.create(user=user, role=OrganizationMembership.Role.STAFF)
        for location in locations:
            StaffLocationAssignment.objects.create(organization=cls.organization, membership=membership, location=location)
        return membership

    def submit(self, **kwargs):
        defaults = {
            "reporter": self.reporter, "organization_id": self.organization.pk,
            "intake_location_id": self.intake.pk, "category_id": self.category.pk,
            "description_ml": "കണ്ടെത്തിയ ബാഗ്", "found_location_id": self.discovery.pk,
            "found_location_hint": "Private platform detail",
        }
        return services.submit_found_report(**(defaults | kwargs))

    def receive(self, **kwargs):
        defaults = {
            "actor": self.actor, "organization_id": self.organization.pk, "custody_location_id": self.intake.pk,
            "category_id": self.category.pk, "description_en": "A bag", "received_at": timezone.now(),
        }
        return services.receive_found_item(**(defaults | kwargs))

    def accept(self, report, **kwargs):
        defaults = {
            "actor": self.actor, "organization_id": self.organization.pk, "report_id": report.pk,
            "received_at": timezone.now(), "description_en": "Staff description",
        }
        return services.accept_found_report(**(defaults | kwargs))

    def transfer(self, item, **kwargs):
        defaults = {
            "actor": self.actor, "organization_id": self.organization.pk, "item_id": item.pk,
            "destination_location_id": self.storage.pk,
        }
        return services.transfer_custody(**(defaults | kwargs))


class IntakeTests(IntakeFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_public_submission_is_private_and_does_not_create_custody(self):
        report = self.submit()
        self.assertEqual(report.status, FoundReport.Status.PENDING)
        self.assertIsNone(report.received_at)
        self.assertFalse(FoundItem.objects.exists())
        self.assertEqual(list(own_found_reports(self.reporter, self.organization.pk)), [report])
        self.assertFalse(own_found_reports(self.actor, self.organization.pk).exists())
        self.assertFalse(own_found_reports(AnonymousUser(), self.organization.pk).exists())
        self.assertFalse(own_found_reports(self.reporter, self.other.pk).exists())
        self.assertEqual(list(assigned_found_reports(self.actor, self.organization.pk)), [report])
        self.assertFalse(assigned_found_reports(self.reporter, self.organization.pk).exists())
        self.assertEqual(AuditLog.objects.get(action=Action.FOUND_REPORT_SUBMITTED).metadata, {})

    def test_inactive_or_foreign_intake_locations_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.submit(intake_location_id=self.other_location.pk)
        Location.objects.filter(pk=self.intake.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            self.submit()
        self.assertFalse(FoundReport.objects.exists())

    def test_suspended_organization_and_inactive_category_reject_submissions(self):
        Category.objects.filter(pk=self.category.pk).update(is_active=False)
        with self.assertRaises(Category.DoesNotExist):
            self.submit()
        Organization.objects.filter(pk=self.organization.pk).update(status=Organization.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            self.submit()
        self.assertFalse(AuditLog.objects.exists())

    def test_accept_records_receipt_once_and_keeps_finder_text_separate(self):
        report = self.submit()
        receipt_time = timezone.now()
        item = self.accept(report, received_at=receipt_time)
        retry = self.accept(report, actor=self.second_actor)
        report.refresh_from_db()
        self.assertEqual(retry.pk, item.pk)
        self.assertEqual(FoundItem.objects.count(), 1)
        self.assertEqual(report.status, FoundReport.Status.ACCEPTED)
        self.assertEqual(report.received_at, receipt_time)
        self.assertEqual(report.reviewed_by, self.actor)
        self.assertEqual(item.received_by, self.actor)
        self.assertEqual(item.custody_location, self.intake)
        self.assertEqual(item.found_location, self.discovery)
        self.assertEqual(item.status, FoundItem.Status.HELD)
        self.assertEqual(item.description_ml, "")
        self.assertEqual(item.description_en, "Staff description")
        event = AuditLog.objects.get(action=Action.FOUND_REPORT_ACCEPTED)
        self.assertEqual(event.metadata, {"found_item_id": item.pk, "finder_id": self.reporter.pk})

    def test_acceptance_retry_checks_current_custody_assignment(self):
        report = self.submit()
        item = self.accept(report)
        self.transfer(item)
        with self.assertRaises(PermissionDenied):
            self.accept(report, actor=self.second_actor)

    def test_cannot_review_own_report_even_when_assigned(self):
        self.assign(self.reporter, self.intake)
        report = self.submit()
        with self.assertRaises(PermissionDenied):
            self.accept(report, actor=self.reporter)
        self.assertFalse(FoundItem.objects.exists())

    def test_accept_requires_staff_description_and_valid_receipt(self):
        report = self.submit()
        for kwargs in [
            {"description_en": " "},
            {"received_at": datetime(2026, 1, 1)},
            {"received_at": timezone.now() + timedelta(days=1)},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                self.accept(report, **kwargs)
        report.refresh_from_db()
        self.assertEqual(report.status, FoundReport.Status.PENDING)
        self.assertFalse(FoundItem.objects.exists())

    def test_rejection_is_terminal_audited_and_stores_no_receipt(self):
        report = self.submit()
        for _ in range(2):
            rejected = services.reject_found_report(
                actor=self.actor, organization_id=self.organization.pk, report_id=report.pk,
                reason=FoundReport.RejectionReason.DROP_OFF_FAILED,
            )
        self.assertIsNone(rejected.received_at)
        self.assertEqual(AuditLog.objects.get(action=Action.FOUND_REPORT_REJECTED).metadata, {"reason": "drop_off_failed"})
        with self.assertRaises(ValidationError):
            self.accept(report)
        self.assertFalse(FoundItem.objects.exists())

    def test_admin_without_location_assignment_cannot_receive_or_review(self):
        OrganizationMembership.objects.filter(pk=self.membership.pk).update(role=OrganizationMembership.Role.ADMIN)
        self.membership.location_assignments.update(is_active=False)
        report = self.submit()
        with self.assertRaises(PermissionDenied):
            self.receive()
        with self.assertRaises(FoundReport.DoesNotExist):
            self.accept(report)
        self.assertFalse(FoundItem.objects.exists())

    def test_direct_intake_creates_held_item_and_receipt_audit(self):
        item = self.receive()
        self.assertIsNone(item.source_report)
        self.assertEqual(item.received_by, self.actor)
        self.assertEqual(item.status, FoundItem.Status.HELD)
        self.assertEqual(item.found_location_hint, "unknown")
        self.assertEqual(AuditLog.objects.get(action=Action.FOUND_ITEM_RECEIVED).metadata,
                         {"custody_location_id": self.intake.pk})

    def test_transfer_keeps_discovery_and_receipt_and_audits_both_sites(self):
        item = self.receive(found_location_id=self.discovery.pk)
        for _ in range(2):
            moved = self.transfer(item)
        self.assertEqual(moved.custody_location, self.storage)
        self.assertEqual(moved.found_location, self.discovery)
        self.assertEqual(moved.received_at, item.received_at)
        self.assertEqual(
            AuditLog.objects.get(action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED).metadata,
            {"from_location_id": self.intake.pk, "to_location_id": self.storage.pk},
        )
        self.assertFalse(assigned_found_items(self.second_actor, self.organization.pk).exists())

    def test_transfer_requires_both_active_assignments_in_selected_organization(self):
        item = self.receive()
        with self.assertRaises(PermissionDenied):
            self.transfer(item, actor=self.second_actor)
        with self.assertRaises(PermissionDenied):
            self.transfer(item, destination_location_id=self.other_location.pk)
        Location.objects.filter(pk=self.storage.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.transfer(item)
        item.refresh_from_db()
        self.assertEqual(item.custody_location, self.intake)
        self.assertFalse(AuditLog.objects.filter(action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED).exists())

    def test_private_detail_uses_separate_scoped_queryset_and_redacted_audit(self):
        report = self.submit()
        item = self.accept(report)
        kwargs = {
            "actor": self.actor, "organization_id": self.organization.pk, "item_id": item.pk,
            "serial_number": "PRIVATE-SERIAL", "verification_notes": "Private clue",
        }
        first = services.set_item_private_detail(**kwargs)
        second = services.set_item_private_detail(**kwargs)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.serial_number, "PRIVATE-SERIAL")
        self.assertEqual(list(assigned_private_details(self.actor, self.organization.pk)), [first])
        self.assertFalse(assigned_private_details(self.reporter, self.organization.pk).exists())
        self.assertFalse(assigned_private_details(self.actor, self.other.pk).exists())
        self.assertEqual(AuditLog.objects.get(action=Action.FOUND_ITEM_PRIVATE_DETAIL_CHANGED).metadata, {})
        self.transfer(item)
        self.assertFalse(assigned_private_details(self.second_actor, self.organization.pk).exists())

    def test_audit_failure_rolls_back_report_acceptance_and_item(self):
        report = self.submit()
        with patch("inventory.services.record_event", side_effect=ValidationError("Audit failure")):
            with self.assertRaises(ValidationError):
                self.accept(report)
        report.refresh_from_db()
        self.assertEqual(report.status, FoundReport.Status.PENDING)
        self.assertIsNone(report.received_at)
        self.assertFalse(FoundItem.objects.exists())

    def test_audit_failure_rolls_back_transfer(self):
        item = self.receive()
        with patch("inventory.services.record_event", side_effect=ValidationError("Audit failure")):
            with self.assertRaises(ValidationError):
                self.transfer(item)
        item.refresh_from_db()
        self.assertEqual(item.custody_location, self.intake)
        self.assertFalse(AuditLog.objects.filter(action=Action.FOUND_ITEM_CUSTODY_TRANSFERRED).exists())


class IntakeDatabaseTests(IntakeFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def assert_rejected(self, constraint, write):
        with self.assertRaises(IntegrityError) as failure, transaction.atomic():
            write()
        self.assertEqual(failure.exception.__cause__.diag.constraint_name, constraint)

    def test_composite_fks_reject_foreign_discovery_intake_and_custody(self):
        report = self.submit()
        item = self.receive()
        for model, pk, update, constraint in [
            (FoundReport, report.pk, {"intake_location": self.other_location}, "found_report_intake_same_org"),
            (FoundReport, report.pk, {"found_location": self.other_location}, "found_report_discovery_same_org"),
            (FoundItem, item.pk, {"found_location": self.other_location}, "found_item_discovery_same_org"),
            (FoundItem, item.pk, {"custody_location": self.other_location}, "found_item_custody_same_org"),
        ]:
            with self.subTest(constraint=constraint):
                self.assert_rejected(constraint, lambda: model.objects.filter(pk=pk).update(**update))

    def test_database_rejects_source_link_without_matching_accepted_receipt(self):
        report = self.submit()
        item = self.receive()
        self.assert_rejected(
            "found_item_source_receipt",
            lambda: FoundItem.objects.filter(pk=item.pk).update(source_report=report),
        )
        accepted = self.accept(report)
        self.assert_rejected(
            "found_item_source_receipt",
            lambda: FoundItem.objects.filter(pk=accepted.pk).update(received_by=self.second_actor),
        )
        item = self.receive()
        self.assert_rejected(
            "inventory_founditem_source_report_id_key",
            lambda: FoundItem.objects.filter(pk=item.pk).update(
                source_report=report, received_by=accepted.received_by, received_at=accepted.received_at,
            ),
        )

    def test_database_rejects_invalid_report_decision_and_blank_description(self):
        report = self.submit()
        for payload, constraint in [
            ({"status": FoundReport.Status.ACCEPTED}, "found_report_valid_decision"),
            ({"description_ml": "\n\t ", "description_en": ""}, "found_report_has_description"),
            ({
                "status": FoundReport.Status.ACCEPTED, "reviewed_by": self.reporter,
                "reviewed_at": timezone.now(), "received_at": report.created_at,
            }, "found_report_valid_decision"),
        ]:
            with self.subTest(payload=payload):
                self.assert_rejected(constraint, lambda: FoundReport.objects.filter(pk=report.pk).update(**payload))

    def test_raw_inventory_audit_validates_tenant_and_identifier_metadata(self):
        item = self.receive()

        def insert(organization_id, payload):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO audit_auditlog
                        (organization_id, actor_id, action, subject_type, subject_id, metadata, created_at)
                    VALUES (%s, %s, 'found_item.received', 'found_item', %s, %s::jsonb, CURRENT_TIMESTAMP)
                    """,
                    [organization_id, self.actor.pk, item.pk, payload],
                )

        self.assert_rejected(
            "audit_subject_same_organization",
            lambda: insert(self.other.pk, '{"custody_location_id":1}'),
        )
        for payload in [
            '{"custody_location_id":"1"}', '{"custody_location_id":true}', '{"custody_location_id":0}',
            '{"custody_location_id":1.5}', '{"custody_location_id":9223372036854775808}',
            '{"custody_location_id":1,"secret":"private"}',
        ]:
            with self.subTest(payload=payload):
                self.assert_rejected("audit_event_schema", lambda: insert(self.organization.pk, payload))


class ConcurrentIntakeTests(IntakeFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()

    def test_parallel_accepts_from_two_custodians_create_one_item_and_event(self):
        report = self.submit()
        barrier = Barrier(2)

        def accept(actor):
            try:
                barrier.wait(timeout=5)
                return self.accept(report, actor=actor).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first_id, second_id = list(pool.map(accept, [self.actor, self.second_actor]))
        self.assertEqual(first_id, second_id)
        self.assertEqual(FoundItem.objects.filter(source_report=report).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=Action.FOUND_REPORT_ACCEPTED, subject_id=report.pk).count(), 1)

    def test_acceptance_waits_for_membership_revocation_and_then_denies(self):
        report = self.submit()
        started = Event()
        backend_pid = []

        def accept():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pid.append(cursor.fetchone()[0])
                started.set()
                self.accept(report)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                OrganizationMembership.objects.filter(pk=self.membership.pk).update(is_active=False)
                future = pool.submit(accept)
                self.assertTrue(started.wait(timeout=5))
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", backend_pid)
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("Acceptance did not wait for the membership lock")
            with self.assertRaises(PermissionDenied):
                future.result(timeout=5)

        report.refresh_from_db()
        self.assertEqual(report.status, FoundReport.Status.PENDING)
        self.assertFalse(FoundItem.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action=Action.FOUND_REPORT_ACCEPTED).exists())
