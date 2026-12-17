from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from audit.events import Action, SuspensionSource
from audit.services import MANAGE_PLATFORM_ORGANIZATIONS, platform_permission_users, record_event
from claims.models import CLAIM_ACTIVE_STATUSES, Claim, Handover
from inventory.models import FoundItem, FoundReport

from .authorization import is_organization_admin, lock_organization_for_child_write
from .models import Location, Organization, OrganizationMembership, StaffLocationAssignment


def _audit(actor, action, subject, **metadata):
    organization_id = subject.pk if isinstance(subject, Organization) else subject.organization_id
    record_event(
        organization_id=organization_id, actor=actor, action=action, subject=subject, metadata=metadata,
    )


def _require_platform_operator(actor):
    if not platform_permission_users(actor, MANAGE_PLATFORM_ORGANIZATIONS).exists():
        raise PermissionDenied("An explicit platform organization grant is required.")


def _require_admin(actor, organization_id):
    if not is_organization_admin(actor, organization_id):
        raise PermissionDenied("An active organization administrator is required.")


def _lock_admin_context(actor, organization_id, membership_id=None, *, exclusive=False):
    # Shared status protection lets different admins work on unrelated records.
    # Lifecycle and catalog writes take the conflicting FOR NO KEY UPDATE lock.
    if exclusive:
        Organization.objects.select_for_update(no_key=True).get(pk=organization_id)
    else:
        lock_organization_for_child_write(organization_id)
    _require_admin(actor, organization_id)

    # When two admins modify each other's membership, both lock by membership PK.
    actor_membership = OrganizationMembership.objects.only("id").get(
        organization_id=organization_id, user_id=actor.pk,
    )
    ids = [actor_membership.pk] if membership_id is None else [actor_membership.pk, membership_id]
    locked = {
        membership.pk: membership
        for membership in OrganizationMembership.objects.select_for_update(no_key=True)
        .filter(organization_id=organization_id, pk__in=ids).order_by("pk")
    }
    _require_admin(actor, organization_id)
    if membership_id is not None:
        if membership_id not in locked:
            raise OrganizationMembership.DoesNotExist
        return locked[membership_id]


def _active_user(user_id):
    return get_user_model().objects.get(pk=user_id, is_active=True)


def _require_boolean(value):
    if type(value) is not bool:
        raise ValidationError("A boolean flag is required.")


def _require_role(role):
    if role not in OrganizationMembership.Role.values:
        raise ValidationError({"role": "Unsupported membership role."})


def _save_changes(instance, **changes):
    for key, value in changes.items():
        setattr(instance, key, value)
    instance.save(update_fields=[*changes, "updated_at"])


def _create_membership(actor, organization_id, user_id, role):
    user = _active_user(user_id)
    membership, created = OrganizationMembership.objects.get_or_create(
        organization_id=organization_id, user=user, defaults={"role": role},
    )
    if membership.role != role:
        raise ValidationError({"role": "Use the role change command for an existing membership."})
    if created:
        _audit(actor, Action.MEMBERSHIP_CREATED, membership, role=role)
    return membership


@transaction.atomic
def create_organization(*, actor, name, slug, initial_admin_user_id):
    """Provision a pending organization with an explicitly designated administrator."""
    _require_platform_operator(actor)
    organization = Organization(name=name.strip(), slug=slug)
    organization.full_clean()
    organization.save(force_insert=True)
    _audit(actor, Action.ORGANIZATION_CREATED, organization)
    _create_membership(actor, organization.pk, initial_admin_user_id, OrganizationMembership.Role.ADMIN)
    return organization


@transaction.atomic
def bootstrap_organization_admin(*, actor, organization_id, user_id):
    """Explicitly recover administration of an existing non-archived organization."""
    _require_platform_operator(actor)
    organization = Organization.objects.select_for_update(no_key=True).get(pk=organization_id)
    if organization.status == Organization.Status.ARCHIVED or organization.memberships.filter(
        role=OrganizationMembership.Role.ADMIN, is_active=True, user__is_active=True,
    ).exists():
        raise PermissionDenied("This organization cannot use administrator bootstrap.")

    user = _active_user(user_id)
    membership = organization.memberships.filter(user=user).first()
    if membership is None:
        return _create_membership(actor, organization.pk, user_id, OrganizationMembership.Role.ADMIN)
    if membership.role != OrganizationMembership.Role.ADMIN:
        previous_role = membership.role
        _save_changes(membership, role=OrganizationMembership.Role.ADMIN)
        _audit(actor, Action.MEMBERSHIP_ROLE_CHANGED, membership, previous_role=previous_role, role=membership.role)
    if not membership.is_active:
        _save_changes(membership, is_active=True)
        _audit(actor, Action.MEMBERSHIP_ACTIVATED, membership)
    return membership


TRANSITIONS = {
    Organization.Status.PENDING: {Organization.Status.ACTIVE, Organization.Status.ARCHIVED},
    Organization.Status.ACTIVE: {Organization.Status.SUSPENDED, Organization.Status.ARCHIVED},
    Organization.Status.SUSPENDED: {Organization.Status.ACTIVE, Organization.Status.ARCHIVED},
    Organization.Status.ARCHIVED: set(),
}
LIFECYCLE_ACTIONS = {
    Organization.Status.ACTIVE: Action.ORGANIZATION_ACTIVATED,
    Organization.Status.SUSPENDED: Action.ORGANIZATION_SUSPENDED,
    Organization.Status.ARCHIVED: Action.ORGANIZATION_ARCHIVED,
}


def _require_closed_operations(organization_id, location_id=None):
    # Call under the tenant lifecycle or site lock also taken by intake and transfers.
    pending = FoundReport.objects.filter(organization_id=organization_id, status=FoundReport.Status.PENDING)
    custody = FoundItem.objects.filter(organization_id=organization_id).exclude(
        status__in=[FoundItem.Status.RETURNED, FoundItem.Status.RETIRED],
    )
    if location_id is not None:
        pending = pending.filter(intake_location_id=location_id)
        custody = custody.filter(custody_location_id=location_id)
    if pending.exists() or custody.exists():
        raise ValidationError("Resolve pending intake and transfer or close outstanding custody first.")
    if location_id is None and (
        Claim.objects.filter(organization_id=organization_id, status__in=CLAIM_ACTIVE_STATUSES).exists()
        or Handover.objects.filter(organization_id=organization_id, status=Handover.Status.SCHEDULED).exists()
    ):
        raise ValidationError("Close outstanding claims and scheduled pickups before archiving.")


def _change_status(organization_id, status, actor, source):
    organization = Organization.objects.select_for_update(no_key=True).get(pk=organization_id)
    previous = organization.status
    if status == previous:
        return organization
    if status not in TRANSITIONS[previous]:
        raise ValidationError({"status": "This organization transition is not allowed."})
    if status == Organization.Status.ACTIVE and not organization.memberships.filter(
        role=OrganizationMembership.Role.ADMIN, is_active=True, user__is_active=True,
    ).exists():
        raise ValidationError({"status": "An active administrator is required before activation."})

    if status == Organization.Status.ARCHIVED:
        _require_closed_operations(organization_id)
    _save_changes(organization, status=status)
    metadata = {"source": source} if status == Organization.Status.SUSPENDED else {"previous_status": previous}
    _audit(actor, LIFECYCLE_ACTIONS[status], organization, **metadata)
    return organization


@transaction.atomic
def change_organization_status(*, actor, organization_id, status):
    _require_platform_operator(actor)
    return _change_status(organization_id, status, actor, SuspensionSource.PLATFORM_OPERATOR)


@transaction.atomic
def suspend_organization_for_policy(*, organization_id):
    """Trusted internal entry point for a platform policy process to suspend a tenant."""
    return _change_status(
        organization_id, Organization.Status.SUSPENDED, None, SuspensionSource.AUTOMATED_POLICY,
    )


@transaction.atomic
def set_public_catalog(*, actor, organization_id, enabled):
    _require_boolean(enabled)
    _lock_admin_context(actor, organization_id, exclusive=True)
    organization = Organization.objects.get(pk=organization_id)
    if organization.public_catalog_enabled != enabled:
        _save_changes(organization, public_catalog_enabled=enabled)
        _audit(actor, Action.ORGANIZATION_CATALOG_CHANGED, organization, enabled=enabled)
    return organization


def _location_for_update(organization_id, location_id):
    return Location.objects.select_for_update(no_key=True).get(pk=location_id, organization_id=organization_id)


@transaction.atomic
def create_location(*, actor, organization_id, code, name, public_label=""):
    _lock_admin_context(actor, organization_id)
    location = Location(organization_id=organization_id, code=code, name=name.strip(), public_label=public_label.strip())
    location.full_clean(validate_unique=False, validate_constraints=False)
    if location.code != location.code.lower():
        raise ValidationError({"code": "Use a lowercase location code."})
    location, created = Location.objects.get_or_create(
        organization_id=organization_id, code=location.code,
        defaults={"name": location.name, "public_label": location.public_label},
    )
    if created:
        _audit(actor, Action.LOCATION_CREATED, location)
    elif location.name != name.strip() or location.public_label != public_label.strip():
        raise ValidationError({"code": "Use the update command for an existing location."})
    return location


@transaction.atomic
def update_location(*, actor, organization_id, location_id, name, public_label):
    _lock_admin_context(actor, organization_id)
    location = _location_for_update(organization_id, location_id)
    name_changed = location.name != name.strip()
    public_label_changed = location.public_label != public_label.strip()
    if name_changed or public_label_changed:
        location.name = name.strip()
        location.public_label = public_label.strip()
        location.full_clean(validate_unique=False, validate_constraints=False)
        _save_changes(location, name=location.name, public_label=location.public_label)
        _audit(
            actor, Action.LOCATION_UPDATED, location,
            name_changed=name_changed, public_label_changed=public_label_changed,
        )
    return location


@transaction.atomic
def set_location_active(*, actor, organization_id, location_id, is_active):
    _require_boolean(is_active)
    _lock_admin_context(actor, organization_id)
    location = _location_for_update(organization_id, location_id)
    if location.is_active != is_active:
        if not is_active:
            _require_closed_operations(organization_id, location_id)
        _save_changes(location, is_active=is_active)
        action = Action.LOCATION_ACTIVATED if is_active else Action.LOCATION_DEACTIVATED
        _audit(actor, action, location)
    return location


@transaction.atomic
def create_membership(*, actor, organization_id, user_id, role):
    _require_role(role)
    _lock_admin_context(actor, organization_id)
    return _create_membership(actor, organization_id, user_id, role)


@transaction.atomic
def change_membership_role(*, actor, organization_id, membership_id, role):
    _require_role(role)
    membership = _lock_admin_context(actor, organization_id, membership_id)
    if membership.role != role:
        if actor.pk == membership.user_id:
            raise PermissionDenied("Use another administrator to change your role.")
        previous_role = membership.role
        _save_changes(membership, role=role)
        _audit(actor, Action.MEMBERSHIP_ROLE_CHANGED, membership, previous_role=previous_role, role=role)
    return membership


@transaction.atomic
def set_membership_active(*, actor, organization_id, membership_id, is_active):
    _require_boolean(is_active)
    membership = _lock_admin_context(actor, organization_id, membership_id)
    if membership.is_active != is_active:
        if actor.pk == membership.user_id:
            raise PermissionDenied("Use another administrator to change your membership status.")
        if is_active:
            _active_user(membership.user_id)
        _save_changes(membership, is_active=is_active)
        action = Action.MEMBERSHIP_ACTIVATED if is_active else Action.MEMBERSHIP_DEACTIVATED
        _audit(actor, action, membership)
    return membership


def _require_active_assignment_parents(membership, location):
    if not membership.is_active or not location.is_active:
        raise ValidationError("An active membership and an active location are required.")
    _active_user(membership.user_id)


@transaction.atomic
def create_assignment(*, actor, organization_id, membership_id, location_id):
    membership = _lock_admin_context(actor, organization_id, membership_id)
    location = _location_for_update(organization_id, location_id)
    _require_active_assignment_parents(membership, location)
    assignment, created = StaffLocationAssignment.objects.get_or_create(
        organization_id=organization_id, membership=membership, location=location,
    )
    if created:
        _audit(actor, Action.ASSIGNMENT_CREATED, assignment)
    return assignment


@transaction.atomic
def set_assignment_active(*, actor, organization_id, assignment_id, is_active):
    _require_boolean(is_active)
    scope = StaffLocationAssignment.objects.filter(organization_id=organization_id)
    _require_admin(actor, organization_id)
    lookup = scope.only("membership_id", "location_id").get(pk=assignment_id)
    membership = _lock_admin_context(actor, organization_id, lookup.membership_id)
    location = _location_for_update(organization_id, lookup.location_id)
    assignment = scope.select_for_update(no_key=True).get(
        pk=assignment_id, membership=membership, location=location,
    )
    if assignment.is_active != is_active:
        if is_active:
            _require_active_assignment_parents(membership, location)
        _save_changes(assignment, is_active=is_active)
        action = Action.ASSIGNMENT_ACTIVATED if is_active else Action.ASSIGNMENT_DEACTIVATED
        _audit(actor, action, assignment)
    return assignment
