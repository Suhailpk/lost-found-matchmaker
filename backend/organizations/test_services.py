from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic, sleep
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase

from audit.events import Action
from audit.models import AuditLog

from . import services
from .authorization import has_active_assignment, is_organization_admin
from .models import Location, Organization, OrganizationMembership, StaffLocationAssignment


class OrganizationCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = Organization.objects.create(name="First", slug="first", status=Organization.Status.ACTIVE)
        cls.other = Organization.objects.create(name="Other", slug="other", status=Organization.Status.ACTIVE)
        cls.operator = get_user_model().objects.create_user("platform", "platform@example.test")
        cls.operator.user_permissions.add(Permission.objects.get(
            content_type__app_label="audit", codename="manage_platform_organizations",
        ))
        cls.admin = get_user_model().objects.create_user("admin", "admin@example.test")
        cls.staff = get_user_model().objects.create_user("staff", "staff@example.test")
        cls.organization.memberships.create(user=cls.admin, role=OrganizationMembership.Role.ADMIN)
        cls.membership = cls.organization.memberships.create(user=cls.staff, role=OrganizationMembership.Role.STAFF)
        cls.other.memberships.create(user=cls.admin, role=OrganizationMembership.Role.STAFF)
        cls.location = cls.organization.locations.create(code="desk", name="Desk")
        cls.other_location = cls.other.locations.create(code="desk", name="Desk")

    def events(self, action):
        return AuditLog.objects.filter(organization=self.organization, action=action)

    def test_platform_provisions_pending_organization_with_explicit_admin(self):
        organization = services.create_organization(
            actor=self.operator, name="New", slug="new", initial_admin_user_id=self.staff.pk,
        )
        self.assertEqual(organization.status, Organization.Status.PENDING)
        self.assertEqual(organization.memberships.get().user, self.staff)
        self.assertFalse(organization.public_catalog_enabled)
        self.assertEqual(list(AuditLog.objects.filter(organization=organization).order_by("pk").values_list(
            "action", flat=True,
        )), [Action.ORGANIZATION_CREATED, Action.MEMBERSHIP_CREATED])
        services.change_organization_status(actor=self.operator, organization_id=organization.pk,
                                            status=Organization.Status.ACTIVE)
        self.assertTrue(is_organization_admin(self.staff, organization.pk))

    def test_superuser_without_explicit_grant_cannot_provision(self):
        self.admin.is_superuser = True
        self.admin.save(update_fields=["is_superuser"])
        with self.assertRaises(PermissionDenied):
            services.create_organization(
                actor=self.admin, name="New", slug="new", initial_admin_user_id=self.admin.pk,
            )
        self.assertFalse(AuditLog.objects.exists())

    def test_explicit_recovery_of_legacy_membership(self):
        self.other.memberships.filter(user=self.admin).update(is_active=False)
        recovered = services.bootstrap_organization_admin(
            actor=self.operator, organization_id=self.other.pk, user_id=self.admin.pk,
        )
        self.assertTrue(recovered.is_active)
        self.assertEqual(recovered.role, OrganizationMembership.Role.ADMIN)
        self.assertEqual(AuditLog.objects.filter(organization=self.other).count(), 2)
        with self.assertRaises(PermissionDenied):
            services.bootstrap_organization_admin(
                actor=self.operator, organization_id=self.other.pk, user_id=self.staff.pk,
            )

    def test_system_suspension_and_human_reactivation(self):
        for _ in range(2):
            services.suspend_organization_for_policy(organization_id=self.organization.pk)
        event = self.events(Action.ORGANIZATION_SUSPENDED).get()
        self.assertIsNone(event.actor)
        self.assertEqual(event.metadata, {"source": "automated_policy"})
        services.change_organization_status(actor=self.operator, organization_id=self.organization.pk,
                                            status=Organization.Status.ACTIVE)
        self.assertEqual(self.events(Action.ORGANIZATION_ACTIVATED).get().actor, self.operator)

    def test_archived_organization_cannot_be_reactivated(self):
        services.change_organization_status(actor=self.operator, organization_id=self.organization.pk,
                                            status=Organization.Status.ARCHIVED)
        with self.assertRaises(ValidationError):
            services.change_organization_status(actor=self.operator, organization_id=self.organization.pk,
                                                status=Organization.Status.ACTIVE)
        self.assertEqual(self.events(Action.ORGANIZATION_ARCHIVED).count(), 1)
        self.assertFalse(self.events(Action.ORGANIZATION_ACTIVATED).exists())

    def test_catalog_changes_are_audited_and_repeated_values_are_no_ops(self):
        for _ in range(2):
            services.set_public_catalog(actor=self.admin, organization_id=self.organization.pk, enabled=True)
        self.organization.refresh_from_db()
        self.assertTrue(self.organization.public_catalog_enabled)
        self.assertEqual(self.events(Action.ORGANIZATION_CATALOG_CHANGED).get().metadata, {"enabled": True})

    def test_location_management_audits_flags_without_names_or_text(self):
        location = services.create_location(actor=self.admin, organization_id=self.organization.pk,
                                            name="Annex", code="annex")
        same_location = services.create_location(actor=self.admin, organization_id=self.organization.pk,
                                                 name="Annex", code="annex")
        self.assertEqual(same_location.pk, location.pk)
        services.update_location(actor=self.admin, organization_id=self.organization.pk, location_id=location.pk,
                                 name="Revised", public_label="")
        services.set_location_active(actor=self.admin, organization_id=self.organization.pk,
                                     location_id=location.pk, is_active=False)
        services.set_location_active(actor=self.admin, organization_id=self.organization.pk,
                                     location_id=location.pk, is_active=True)
        self.assertEqual(self.events(Action.LOCATION_CREATED).get().subject_id, location.pk)
        self.assertEqual(self.events(Action.LOCATION_UPDATED).get().metadata,
                         {"name_changed": True, "public_label_changed": False})
        self.assertEqual(self.events(Action.LOCATION_DEACTIVATED).count(), 1)
        self.assertEqual(self.events(Action.LOCATION_ACTIVATED).count(), 1)

    def test_membership_creation_is_audited_and_duplicate_retry_is_a_no_op(self):
        for _ in range(2):
            membership = services.create_membership(
                actor=self.admin, organization_id=self.organization.pk, user_id=self.operator.pk,
                role=OrganizationMembership.Role.STAFF,
            )
        event = self.events(Action.MEMBERSHIP_CREATED).get()
        self.assertEqual(event.subject_id, membership.pk)
        self.assertEqual(event.metadata, {"role": "staff"})

    def test_membership_role_change_audits_old_and_new_role(self):
        services.change_membership_role(
            actor=self.admin, organization_id=self.organization.pk, membership_id=self.membership.pk,
            role=OrganizationMembership.Role.ADMIN,
        )
        self.assertEqual(self.events(Action.MEMBERSHIP_ROLE_CHANGED).get().metadata,
                         {"previous_role": "staff", "role": "org_admin"})

    def test_membership_revocation_and_reactivation_preserve_history(self):
        assignment = services.create_assignment(
            actor=self.admin, organization_id=self.organization.pk, membership_id=self.membership.pk,
            location_id=self.location.pk,
        )
        services.set_membership_active(actor=self.admin, organization_id=self.organization.pk,
                                       membership_id=self.membership.pk, is_active=False)
        self.assertFalse(has_active_assignment(self.staff, self.organization.pk, self.location.pk))
        self.assertEqual(self.events(Action.MEMBERSHIP_DEACTIVATED).get().subject_id, self.membership.pk)
        services.set_membership_active(actor=self.admin, organization_id=self.organization.pk,
                                       membership_id=self.membership.pk, is_active=True)
        self.assertTrue(has_active_assignment(self.staff, self.organization.pk, self.location.pk))
        self.assertEqual(self.events(Action.ASSIGNMENT_CREATED).get().subject_id, assignment.pk)
        self.assertEqual(self.events(Action.MEMBERSHIP_ACTIVATED).count(), 1)

    def test_assignment_creation_and_activation_events(self):
        for _ in range(2):
            assignment = services.create_assignment(
                actor=self.admin, organization_id=self.organization.pk, membership_id=self.membership.pk,
                location_id=self.location.pk,
            )
        self.assertEqual(self.events(Action.ASSIGNMENT_CREATED).get().subject_id, assignment.pk)
        for active in [False, True]:
            services.set_assignment_active(actor=self.admin, organization_id=self.organization.pk,
                                           assignment_id=assignment.pk, is_active=active)
        self.assertEqual(self.events(Action.ASSIGNMENT_DEACTIVATED).get().subject_id, assignment.pk)
        self.assertEqual(self.events(Action.ASSIGNMENT_ACTIVATED).get().subject_id, assignment.pk)

    def test_staff_cannot_promote_self_or_modify_a_different_organization(self):
        with self.assertRaises(PermissionDenied):
            services.change_membership_role(
                actor=self.staff, organization_id=self.organization.pk, membership_id=self.membership.pk,
                role=OrganizationMembership.Role.ADMIN,
            )
        with self.assertRaises(PermissionDenied):
            services.set_public_catalog(actor=self.admin, organization_id=self.other.pk, enabled=True)
        self.assertFalse(AuditLog.objects.exists())

    def test_cross_scope_target_and_invalid_business_change_produce_no_event(self):
        with self.assertRaises(Location.DoesNotExist):
            services.create_assignment(
                actor=self.admin, organization_id=self.organization.pk, membership_id=self.membership.pk,
                location_id=self.other_location.pk,
            )
        with self.assertRaises(ValidationError):
            services.create_location(actor=self.admin, organization_id=self.organization.pk, code="desk", name="Clash")
        self.assertFalse(StaffLocationAssignment.objects.exists())
        self.assertFalse(AuditLog.objects.exists())

    def test_audit_failure_rolls_back_command_and_multi_event_bootstrap(self):
        with patch("organizations.services.record_event", side_effect=ValidationError("Audit write failed")):
            with self.assertRaises(ValidationError):
                services.create_membership(
                    actor=self.admin, organization_id=self.organization.pk, user_id=self.operator.pk,
                    role=OrganizationMembership.Role.STAFF,
                )
        self.assertFalse(self.organization.memberships.filter(user=self.operator).exists())
        with self.assertRaises(get_user_model().DoesNotExist):
            services.create_organization(
                actor=self.operator, name="Unprovisioned", slug="unprovisioned", initial_admin_user_id=-1,
            )
        self.assertFalse(Organization.objects.filter(slug="unprovisioned").exists())
        self.assertFalse(AuditLog.objects.exists())


class OrganizationCommandConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="First", slug="first", status=Organization.Status.ACTIVE)
        self.admins = [get_user_model().objects.create_user(f"admin-{i}", f"admin-{i}@example.test") for i in range(2)]
        self.memberships = [
            self.organization.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN)
            for admin in self.admins
        ]

    def test_concurrent_duplicate_membership_creates_one_audit_event(self):
        target = get_user_model().objects.create_user("new-staff", "new-staff@example.test")
        barrier = Barrier(2)

        def create(actor):
            try:
                barrier.wait(timeout=5)
                return services.create_membership(
                    actor=actor, organization_id=self.organization.pk, user_id=target.pk,
                    role=OrganizationMembership.Role.STAFF,
                ).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, self.admins))
        self.assertEqual(results[0], results[1])
        self.assertEqual(AuditLog.objects.filter(action=Action.MEMBERSHIP_CREATED, subject_id=results[0]).count(), 1)

    def test_command_rechecks_membership_after_waiting_for_revocation(self):
        started = Event()
        backend_pid = []

        def create_location():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pid.append(cursor.fetchone()[0])
                started.set()
                services.create_location(
                    actor=self.admins[1], organization_id=self.organization.pk, code="denied", name="Denied",
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                services.set_membership_active(
                    actor=self.admins[0], organization_id=self.organization.pk,
                    membership_id=self.memberships[1].pk, is_active=False,
                )
                future = pool.submit(create_location)
                self.assertTrue(started.wait(timeout=5))
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", [backend_pid[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("The location command did not wait for the membership lock")
            with self.assertRaises(PermissionDenied):
                future.result(timeout=5)

        self.assertFalse(Location.objects.filter(organization=self.organization, code="denied").exists())
        self.assertFalse(AuditLog.objects.filter(action=Action.LOCATION_CREATED).exists())
