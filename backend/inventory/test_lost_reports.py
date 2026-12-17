from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from audit.models import AuditLog
from organizations.models import Location, Organization, OrganizationMembership, StaffLocationAssignment

from . import lost_reports
from .authorization import own_lost_report_locations, own_lost_reports
from .models import Category, LostReport, LostReportLocation


class LostReportFixtures:
    @classmethod
    def create_fixtures(cls):
        cls.first_org = Organization.objects.create(
            name="Railway", slug="railway", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.second_org = Organization.objects.create(
            name="Airport", slug="airport", status=Organization.Status.ACTIVE, public_catalog_enabled=True,
        )
        cls.first = cls.first_org.locations.create(code="desk", name="Railway desk")
        cls.second = cls.second_org.locations.create(code="desk", name="Airport desk")
        cls.category = Category.objects.create(code="bag", name_en="Bag", name_ml="ബാഗ്")
        cls.owner = get_user_model().objects.create_user("owner", "owner@example.test")

    def draft(self, **changes):
        defaults = {"actor": self.owner, "category_id": self.category.pk, "description_ml": "എന്റെ ബാഗ്"}
        return lost_reports.create_lost_report(**(defaults | changes))

    def select(self, report, location, **changes):
        defaults = {"actor": self.owner, "report_id": report.pk, "location_id": location.pk}
        return lost_reports.select_lost_report_location(**(defaults | changes))

    def open(self, report):
        return lost_reports.open_lost_report(actor=self.owner, report_id=report.pk)

    def opened_with_locations(self):
        report = self.draft()
        self.select(report, self.first)
        self.select(report, self.second)
        return self.open(report)


class LostReportWorkflowTests(LostReportFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def test_draft_accepts_malayalam_and_no_locations(self):
        report = self.draft()
        self.assertEqual(report.status, LostReport.Status.DRAFT)
        self.assertEqual(report.description_ml, "എന്റെ ബാഗ്")
        self.assertFalse(report.locations.exists())
        self.assertFalse(AuditLog.objects.exists())

    def test_reports_are_private_even_to_staff_assigned_at_every_selected_location(self):
        report = self.opened_with_locations()
        staff = get_user_model().objects.create_user("staff", "staff@example.test", is_staff=True, is_superuser=True)
        for location in (self.first, self.second):
            membership = location.organization.memberships.create(user=staff, role=OrganizationMembership.Role.ADMIN)
            StaffLocationAssignment.objects.create(
                organization=location.organization, membership=membership, location=location,
            )

        self.assertEqual(list(own_lost_reports(self.owner)), [report])
        self.assertEqual(own_lost_report_locations(self.owner).count(), 2)
        self.assertFalse(own_lost_reports(staff).exists())
        self.assertFalse(own_lost_report_locations(staff).exists())
        self.assertFalse(own_lost_reports(AnonymousUser()).exists())
        self.assertFalse(own_lost_report_locations(AnonymousUser()).exists())
        for command, kwargs in [
            (lost_reports.update_lost_report, {"description_en": "Attempted edit"}),
            (lost_reports.select_lost_report_location, {"location_id": self.first.pk}),
            (lost_reports.remove_lost_report_location, {"location_id": self.first.pk}),
            (lost_reports.open_lost_report, {}),
            (lost_reports.withdraw_lost_report, {}),
            (lost_reports.resolve_lost_report, {}),
        ]:
            with self.subTest(command=command.__name__), self.assertRaises(LostReport.DoesNotExist):
                command(actor=staff, report_id=report.pk, **kwargs)

    def test_inactive_account_cannot_create_read_or_mutate_using_stale_user_object(self):
        report = self.draft()
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assertFalse(own_lost_reports(self.owner).exists())
        with self.assertRaises(PermissionDenied):
            self.draft()
        with self.assertRaises(LostReport.DoesNotExist):
            self.select(report, self.first)

    def test_one_report_can_open_with_distinct_locations_across_organizations(self):
        report = self.draft()
        first_link = self.select(report, self.first, location_hint=" Close to the desk ")
        self.assertEqual(self.select(report, self.first, location_hint="Close to the desk").pk, first_link.pk)
        other_link = self.select(report, self.second)
        updated = self.select(report, self.first, location_hint="Different private hint")
        report = self.open(report)
        self.assertEqual(report.status, LostReport.Status.OPEN)
        self.assertCountEqual(report.locations.all(), [self.first, self.second])
        self.assertEqual(report.location_links.count(), 2)
        self.assertEqual(updated.pk, first_link.pk)
        self.assertEqual(updated.location_hint, "Different private hint")
        self.assertNotEqual(first_link.pk, other_link.pk)
        self.assertFalse(AuditLog.objects.exists())

    def test_location_selection_requires_active_participating_organization_and_site(self):
        report = self.draft()
        for organization_status, catalog, site_active in [
            (Organization.Status.ACTIVE, False, True),
            (Organization.Status.SUSPENDED, True, True),
            (Organization.Status.ACTIVE, True, False),
        ]:
            with self.subTest(status=organization_status, catalog=catalog, site_active=site_active):
                Organization.objects.filter(pk=self.first_org.pk).update(
                    status=organization_status, public_catalog_enabled=catalog,
                )
                Location.objects.filter(pk=self.first.pk).update(is_active=site_active)
                with self.assertRaises(ValidationError):
                    self.select(report, self.first)
        self.assertFalse(report.location_links.exists())

    def test_open_requires_live_selection_and_active_category(self):
        report = self.draft()
        with self.assertRaises(ValidationError):
            self.open(report)
        self.select(report, self.first)
        Organization.objects.filter(pk=self.first_org.pk).update(public_catalog_enabled=False)
        with self.assertRaises(ValidationError):
            self.open(report)
        self.select(report, self.second)
        Category.objects.filter(pk=self.category.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            self.open(report)
        report.refresh_from_db()
        self.assertEqual(report.status, LostReport.Status.DRAFT)

    def test_last_eligible_selection_cannot_be_removed_from_an_open_report(self):
        report = self.opened_with_locations()
        Location.objects.filter(pk=self.second.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            lost_reports.remove_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.first.pk)
        lost_reports.remove_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.second.pk)
        self.assertEqual(list(report.locations.all()), [self.first])

    def test_later_catalog_opt_out_keeps_selection_and_owner_can_restore_eligibility(self):
        report = self.draft()
        self.select(report, self.first)
        self.open(report)
        Organization.objects.filter(pk=self.first_org.pk).update(public_catalog_enabled=False)
        self.assertEqual(list(report.locations.all()), [self.first])
        self.assertFalse(lost_reports.eligible_lost_report_locations().filter(pk=self.first.pk).exists())
        with self.assertRaises(ValidationError):
            lost_reports.update_lost_report(actor=self.owner, report_id=report.pk, description_en="Updated")
        self.select(report, self.second)
        updated = lost_reports.update_lost_report(
            actor=self.owner, report_id=report.pk, description_en="Updated", description_ml="പുതിയ വിവരണം",
        )
        self.assertEqual(updated.description_en, "Updated")
        self.assertEqual(updated.description_ml, "പുതിയ വിവരണം")
        self.assertEqual(updated.status, LostReport.Status.OPEN)

    def test_owner_can_remove_all_draft_locations_and_withdraw(self):
        report = self.draft()
        self.select(report, self.first)
        lost_reports.remove_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.first.pk)
        self.assertFalse(report.locations.exists())
        withdrawn = lost_reports.withdraw_lost_report(actor=self.owner, report_id=report.pk)
        self.assertEqual(withdrawn.status, LostReport.Status.WITHDRAWN)
        with self.assertRaises(ValidationError):
            self.open(report)
        with self.assertRaises(ValidationError):
            self.select(report, self.first)

    def test_only_open_reports_can_resolve_and_terminal_reports_cannot_be_edited(self):
        report = self.draft()
        with self.assertRaises(ValidationError):
            lost_reports.resolve_lost_report(actor=self.owner, report_id=report.pk)
        self.select(report, self.first)
        self.open(report)
        closed = lost_reports.resolve_lost_report(actor=self.owner, report_id=report.pk)
        self.assertEqual(closed.status, LostReport.Status.RESOLVED)
        with self.assertRaises(ValidationError):
            lost_reports.withdraw_lost_report(actor=self.owner, report_id=report.pk)
        with self.assertRaises(ValidationError):
            lost_reports.remove_lost_report_location(actor=self.owner, report_id=report.pk, location_id=self.first.pk)
        self.assertTrue(report.locations.exists())

    def test_description_and_loss_dates_are_validated_on_create_and_edit(self):
        today = timezone.localdate()
        for changes in [
            {"description_ml": "  ", "description_en": " "},
            {"description_en": "a" * 4001},
            {"lost_from": today + timedelta(days=1)},
            {"lost_until": today + timedelta(days=1)},
            {"lost_from": today, "lost_until": today - timedelta(days=1)},
        ]:
            with self.subTest(changes=list(changes)), self.assertRaises(ValidationError):
                self.draft(**changes)
        report = self.draft(lost_from=today - timedelta(days=1), lost_until=today)
        with self.assertRaises(ValidationError):
            lost_reports.update_lost_report(
                actor=self.owner, report_id=report.pk, description_en="Bag", lost_until=today + timedelta(days=1),
            )
        report.refresh_from_db()
        self.assertEqual(report.lost_until, today)


class LostReportDatabaseTests(LostReportFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.create_fixtures()

    def assert_rejected(self, constraint, write):
        with self.assertRaises(IntegrityError) as failure, transaction.atomic():
            write()
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        self.assertEqual(failure.exception.__cause__.diag.constraint_name, constraint)

    def test_database_rejects_opening_without_a_location(self):
        report = self.draft()
        self.assert_rejected(
            "lost_report_requires_location",
            lambda: LostReport.objects.filter(pk=report.pk).update(status=LostReport.Status.OPEN),
        )

    def test_database_rejects_deleting_or_reparenting_last_link(self):
        report = self.draft()
        link = self.select(report, self.first)
        self.open(report)
        other_report = self.draft()
        self.assert_rejected("lost_report_requires_location", lambda: report.location_links.all().delete())
        self.assert_rejected(
            "lost_report_requires_location",
            lambda: LostReportLocation.objects.filter(pk=link.pk).update(lost_report=other_report),
        )
        self.assertEqual(list(report.locations.all()), [self.first])

    def test_database_allows_replacing_all_links_in_one_transaction(self):
        report = self.draft()
        self.select(report, self.first)
        self.open(report)
        with transaction.atomic():
            report.location_links.all().delete()
            LostReportLocation.objects.create(lost_report=report, location=self.second)
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        self.assertEqual(list(report.locations.all()), [self.second])

    def test_database_checks_uniqueness_and_report_fields_even_on_querysets(self):
        report = self.draft()
        self.select(report, self.first)
        self.assert_rejected(
            "lost_report_location_unique_pair",
            lambda: LostReportLocation.objects.create(lost_report=report, location=self.first),
        )
        today = timezone.localdate()
        for changes, constraint in [
            ({"description_ml": "\t\n", "description_en": " "}, "lost_report_has_description"),
            ({"status": "invalid"}, "lost_report_valid_status"),
            ({"lost_from": today, "lost_until": today - timedelta(days=1)}, "lost_report_dates_ordered"),
        ]:
            with self.subTest(constraint=constraint):
                self.assert_rejected(constraint, lambda: LostReport.objects.filter(pk=report.pk).update(**changes))


class ConcurrentLostReportTests(LostReportFixtures, TransactionTestCase):
    def setUp(self):
        self.create_fixtures()
        self.report = self.opened_with_locations()

    def test_concurrent_owner_removals_leave_one_location(self):
        barrier = Barrier(2)

        def remove(location):
            try:
                barrier.wait(timeout=5)
                lost_reports.remove_lost_report_location(actor=self.owner, report_id=self.report.pk, location_id=location.pk)
                return "removed"
            except ValidationError:
                return "blocked"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(remove, [self.first, self.second]), ["removed", "blocked"])
        self.assertEqual(self.report.location_links.count(), 1)

    def _concurrent_sql_removals(self, isolation):
        barrier = Barrier(2)

        def remove(location):
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(isolation)
                    cursor.execute(
                        "DELETE FROM inventory_lostreportlocation WHERE lost_report_id = %s AND location_id = %s",
                        [self.report.pk, location.pk],
                    )
                    barrier.wait(timeout=5)
                return "removed"
            except DatabaseError as failure:
                return failure.__cause__.sqlstate
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(remove, [self.first, self.second]))
        self.assertEqual(self.report.location_links.count(), 1)
        return results

    def test_concurrent_direct_sql_removals_cannot_commit_empty_open_report(self):
        self.assertCountEqual(
            self._concurrent_sql_removals("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"),
            ["removed", "23514"],
        )

    def test_stale_repeatable_read_snapshot_cannot_bypass_database_guard(self):
        self.assertCountEqual(
            self._concurrent_sql_removals("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"),
            ["removed", "40001"],
        )
