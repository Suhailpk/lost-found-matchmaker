from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from .authorization import (
    authorized_locations,
    has_active_assignment,
    has_active_membership,
    is_organization_admin,
)
from .models import Location, Organization, OrganizationMembership, StaffLocationAssignment


class OrganizationIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = Organization.objects.create(name="First", slug="first")
        cls.second = Organization.objects.create(name="Second", slug="second")
        cls.first_location = Location.objects.create(organization=cls.first, code="main", name="Main")
        cls.second_location = Location.objects.create(
            organization=cls.second, code="main", name="Main",
        )
        cls.user = get_user_model().objects.create_user("operator", "operator@example.test")
        cls.membership = OrganizationMembership.objects.create(
            organization=cls.first, user=cls.user, role=OrganizationMembership.Role.STAFF,
        )

    def assert_constraint_rejects(self, name, write):
        with self.assertRaises(IntegrityError) as error, transaction.atomic():
            write()
        self.assertEqual(error.exception.__cause__.diag.constraint_name, name)

    def test_organization_defaults_and_identifiers(self):
        organization = Organization.objects.get(pk=self.first.pk)
        self.assertEqual(organization.status, Organization.Status.PENDING)
        self.assertFalse(organization.public_catalog_enabled)
        self.assertIsInstance(organization.public_id, UUID)
        self.assertNotEqual(organization.public_id, self.second.public_id)
        self.assertTrue(timezone.is_aware(organization.created_at))
        self.assertTrue(timezone.is_aware(organization.updated_at))

    def test_duplicate_organization_slug_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Organization.objects.create(name="Duplicate", slug=self.first.slug)

    def test_invalid_status_is_rejected_on_update(self):
        self.assert_constraint_rejects(
            "org_valid_status",
            lambda: Organization.objects.filter(pk=self.first.pk).update(status="invalid"),
        )

    def test_noncanonical_slug_and_location_code_are_rejected(self):
        self.assert_constraint_rejects(
            "org_canonical_slug",
            lambda: Organization.objects.create(name="Uppercase", slug="UPPER"),
        )
        self.assert_constraint_rejects(
            "location_canonical_code",
            lambda: Location.objects.create(organization=self.first, code="UPPER", name="Upper"),
        )

    def test_multiple_locations_in_one_organization(self):
        second = self.first.locations.create(code="annex", name="Annex")
        self.assertCountEqual(self.first.locations.all(), [self.first_location, second])

    def test_duplicate_location_code_in_one_organization_is_rejected(self):
        self.assert_constraint_rejects(
            "location_unique_org_code",
            lambda: self.first.locations.create(code="main", name="Duplicate"),
        )

    def test_same_location_code_in_different_organizations_is_allowed(self):
        self.assertCountEqual(
            Location.objects.filter(code="main"), [self.first_location, self.second_location],
        )

    def test_one_user_can_have_independent_memberships(self):
        other_membership = OrganizationMembership.objects.create(
            organization=self.second, user=self.user, role=OrganizationMembership.Role.ADMIN,
        )
        self.assertTrue(self.membership.is_active)
        self.assertEqual(self.membership.role, OrganizationMembership.Role.STAFF)
        self.assertEqual(other_membership.role, OrganizationMembership.Role.ADMIN)
        self.assertCountEqual(
            self.user.organization_memberships.all(), [self.membership, other_membership],
        )

    def test_duplicate_membership_is_rejected_even_when_revoked(self):
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        self.assert_constraint_rejects(
            "membership_unique_org_user",
            lambda: self.first.memberships.create(user=self.user, role=OrganizationMembership.Role.ADMIN),
        )

    def test_invalid_role_is_rejected_on_update(self):
        self.assert_constraint_rejects(
            "membership_valid_role",
            lambda: OrganizationMembership.objects.filter(pk=self.membership.pk).update(role="manager"),
        )

    def test_duplicate_assignment_is_rejected_even_when_inactive(self):
        assignment = StaffLocationAssignment.objects.create(
            organization=self.first, membership=self.membership, location=self.first_location,
            is_active=False,
        )
        self.assert_constraint_rejects(
            "assignment_unique_membership_location",
            lambda: StaffLocationAssignment.objects.create(
                organization=assignment.organization,
                membership=assignment.membership,
                location=assignment.location,
            ),
        )

    def test_orm_create_rejects_different_location_organization(self):
        self.assert_constraint_rejects(
            "assignment_location_same_org",
            lambda: StaffLocationAssignment.objects.create(
                organization=self.first, membership=self.membership, location=self.second_location,
            ),
        )

    def test_bulk_create_rejects_different_membership_organization(self):
        self.assert_constraint_rejects(
            "assignment_membership_same_org",
            lambda: StaffLocationAssignment.objects.bulk_create([
                StaffLocationAssignment(
                    organization=self.second, membership=self.membership, location=self.second_location,
                ),
            ]),
        )

    def test_raw_insert_cannot_bypass_either_composite_fk(self):
        def insert(organization_id):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO organizations_stafflocationassignment
                        (organization_id, membership_id, location_id, is_active, created_at, updated_at)
                    VALUES (%s, %s, %s, true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                    """,
                    (organization_id, self.membership.pk, self.second_location.pk),
                )

        for organization, constraint in [
            (self.first, "assignment_location_same_org"),
            (self.second, "assignment_membership_same_org"),
        ]:
            with self.subTest(constraint=constraint):
                self.assert_constraint_rejects(constraint, lambda: insert(organization.pk))

    def test_update_cannot_move_assigned_location_across_organizations(self):
        annex = self.first.locations.create(code="annex", name="Annex")
        StaffLocationAssignment.objects.create(
            organization=self.first, membership=self.membership, location=annex,
        )
        self.assert_constraint_rejects(
            "assignment_location_same_org",
            lambda: Location.objects.filter(pk=annex.pk).update(organization=self.second),
        )

    def test_membership_with_assignments_is_protected_from_deletion(self):
        StaffLocationAssignment.objects.create(
            organization=self.first, membership=self.membership, location=self.first_location,
        )
        with self.assertRaises(ProtectedError):
            self.membership.delete()


class OrganizationAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = Organization.objects.create(
            name="First", slug="first", status=Organization.Status.ACTIVE,
        )
        cls.second = Organization.objects.create(
            name="Second", slug="second", status=Organization.Status.ACTIVE,
        )
        cls.admin = get_user_model().objects.create_user("tenant-admin", "admin@example.test")
        cls.membership = cls.first.memberships.create(
            user=cls.admin, role=OrganizationMembership.Role.ADMIN,
        )
        cls.other_membership = cls.second.memberships.create(
            user=cls.admin, role=OrganizationMembership.Role.STAFF,
        )
        cls.first_location = cls.first.locations.create(code="lobby", name="Lobby")
        cls.annex = cls.first.locations.create(code="annex", name="Annex")
        cls.unassigned = cls.first.locations.create(code="store", name="Store")
        cls.second_location = cls.second.locations.create(code="lobby", name="Lobby")
        cls.first_assignment = cls.first.staff_location_assignments.create(
            membership=cls.membership, location=cls.first_location,
        )
        cls.first.staff_location_assignments.create(membership=cls.membership, location=cls.annex)
        cls.second.staff_location_assignments.create(
            membership=cls.other_membership, location=cls.second_location,
        )

    def test_authorized_locations_obey_selected_organization_and_assignments(self):
        self.assertCountEqual(
            authorized_locations(self.admin, self.first.pk), [self.first_location, self.annex],
        )
        self.assertEqual(list(authorized_locations(self.admin, self.second.pk)), [self.second_location])
        self.assertFalse(has_active_assignment(self.admin, self.first.pk, self.unassigned.pk))
        self.assertFalse(has_active_assignment(self.admin, self.first.pk, self.second_location.pk))
        self.assertTrue(has_active_assignment(self.admin, self.second.pk, self.second_location.pk))

    def test_administrator_role_does_not_transfer_to_another_organization(self):
        self.assertTrue(is_organization_admin(self.admin, self.first.pk))
        self.assertTrue(has_active_membership(self.admin, self.second.pk))
        self.assertFalse(is_organization_admin(self.admin, self.second.pk))

    def test_inactive_assignment_denies_that_location(self):
        self.first_assignment.is_active = False
        self.first_assignment.save(update_fields=["is_active"])
        self.assertFalse(has_active_assignment(self.admin, self.first.pk, self.first_location.pk))
        self.assertTrue(has_active_assignment(self.admin, self.first.pk, self.annex.pk))

    def test_inactive_location_denies_operational_access(self):
        self.first_location.is_active = False
        self.first_location.save(update_fields=["is_active"])
        self.assertFalse(has_active_assignment(self.admin, self.first.pk, self.first_location.pk))
        self.assertTrue(has_active_membership(self.admin, self.first.pk))

    def test_revoking_membership_removes_only_its_organization_access(self):
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        self.assertFalse(has_active_membership(self.admin, self.first.pk))
        self.assertFalse(is_organization_admin(self.admin, self.first.pk))
        self.assertFalse(authorized_locations(self.admin, self.first.pk).exists())
        self.assertTrue(has_active_assignment(self.admin, self.second.pk, self.second_location.pk))

    def test_nonactive_organizations_deny_access(self):
        for status in [Organization.Status.PENDING, Organization.Status.SUSPENDED, Organization.Status.ARCHIVED]:
            with self.subTest(status=status):
                Organization.objects.filter(pk=self.first.pk).update(status=status)
                self.assertFalse(has_active_membership(self.admin, self.first.pk))
                self.assertFalse(is_organization_admin(self.admin, self.first.pk))
                self.assertFalse(authorized_locations(self.admin, self.first.pk).exists())
                self.assertTrue(has_active_membership(self.admin, self.second.pk))

    def test_deactivated_account_has_no_access_even_with_stale_user_object(self):
        get_user_model().objects.filter(pk=self.admin.pk).update(is_active=False)
        self.assertFalse(has_active_membership(self.admin, self.first.pk))
        self.assertFalse(is_organization_admin(self.admin, self.first.pk))
        self.assertFalse(authorized_locations(self.admin, self.second.pk).exists())

    def test_django_staff_flag_without_membership_does_not_grant_access(self):
        staff = get_user_model().objects.create_user("django-staff", "staff@example.test", is_staff=True)
        self.assertFalse(has_active_membership(staff, self.first.pk))
        self.assertFalse(is_organization_admin(staff, self.first.pk))
        self.assertFalse(authorized_locations(staff, self.first.pk).exists())

    def test_anonymous_user_and_unselected_organization_get_no_access(self):
        self.assertFalse(has_active_membership(AnonymousUser(), self.first.pk))
        self.assertFalse(is_organization_admin(AnonymousUser(), self.first.pk))
        self.assertFalse(authorized_locations(AnonymousUser(), self.first.pk).exists())
        self.assertFalse(has_active_membership(self.admin, None))
        self.assertFalse(is_organization_admin(self.admin, None))
        self.assertFalse(authorized_locations(self.admin, None).exists())


class AssignmentMigrationTests(TransactionTestCase):
    def test_composite_constraints_can_be_reversed_and_reapplied(self):
        before = [("organizations", "0001_initial")]
        after = [("organizations", "0002_enforce_assignment_tenant")]
        constraints = {"assignment_membership_same_org", "assignment_location_same_org"}
        organization = Organization.objects.create(name="First", slug="first")
        user = get_user_model().objects.create_user("reviewer", "reviewer@example.test")
        location = organization.locations.create(code="desk", name="Desk")
        membership = organization.memberships.create(user=user, role=OrganizationMembership.Role.STAFF)
        assignment = organization.staff_location_assignments.create(location=location, membership=membership)

        def installed_constraints():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT conname FROM pg_constraint
                    WHERE conrelid = 'organizations_stafflocationassignment'::regclass
                      AND contype = 'f' AND convalidated
                    """
                )
                return {name for (name,) in cursor.fetchall()}

        self.assertTrue(constraints <= installed_constraints())
        try:
            MigrationExecutor(connection).migrate(before)
            self.assertFalse(constraints & installed_constraints())
            self.assertTrue(StaffLocationAssignment.objects.filter(pk=assignment.pk).exists())
        finally:
            MigrationExecutor(connection).migrate(after)

        self.assertTrue(constraints <= installed_constraints())
        self.assertTrue(StaffLocationAssignment.objects.filter(pk=assignment.pk).exists())
