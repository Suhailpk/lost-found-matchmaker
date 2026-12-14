from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.models import Exists, OuterRef

from .models import Location, Organization, OrganizationMembership


def _active_memberships(user, organization_id):
    if not user.is_authenticated or user.pk is None or organization_id is None:
        return OrganizationMembership.objects.none()

    return OrganizationMembership.objects.filter(
        user_id=user.pk,
        user__is_active=True,
        organization_id=organization_id,
        organization__status=Organization.Status.ACTIVE,
        is_active=True,
    )


def member_organizations(user):
    return Organization.objects.filter(Exists(_active_memberships(user, OuterRef("pk"))))


def has_active_membership(user, organization_id):
    return _active_memberships(user, organization_id).exists()


def admin_memberships(user, organization_id):
    return _active_memberships(user, organization_id).filter(
        role=OrganizationMembership.Role.ADMIN,
    )


def is_organization_admin(user, organization_id):
    return admin_memberships(user, organization_id).exists()


def authorized_locations(user, organization_id):
    """Return locations usable by this user in the explicitly selected organization."""
    return Location.objects.filter(
        organization_id=organization_id,
        is_active=True,
        staff_assignments__is_active=True,
        staff_assignments__membership__in=_active_memberships(user, organization_id),
    )


def has_active_assignment(user, organization_id, location_id):
    return authorized_locations(user, organization_id).filter(pk=location_id).exists()


def lock_organization_for_child_write(organization_id):
    """Lock the tenant against lifecycle edits for the duration of an atomic command."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM organizations_organization WHERE id = %s FOR SHARE",
            [organization_id],
        )
        if cursor.fetchone() is None:
            raise PermissionDenied("Organization access is required.")
