from django.contrib.auth import get_user_model
from django.db.models import Exists

from organizations.authorization import admin_memberships

from .events import SUBJECT_MODELS
from .models import AuditLog


MANAGE_PLATFORM_ORGANIZATIONS = "manage_platform_organizations"
VIEW_PLATFORM_AUDIT = "view_platform_auditlog"
SUBJECT_TYPES = {model: subject_type for subject_type, model in SUBJECT_MODELS.items()}


def record_event(*, organization_id, actor, action, subject, metadata=None):
    """Append a validated event from an already authorized domain command."""
    return AuditLog.objects.create(
        organization_id=organization_id,
        actor=actor,
        action=action,
        subject_type=SUBJECT_TYPES[type(subject)],
        subject_id=subject.pk,
        metadata={} if metadata is None else metadata,
    )


def platform_permission_users(user, codename):
    """Exceptional access requires a direct grant to the active account."""
    users = get_user_model().objects
    if not user.is_authenticated or user.pk is None:
        return users.none()
    return users.filter(
        pk=user.pk, is_active=True,
        user_permissions__content_type__app_label="audit",
        user_permissions__content_type__model="auditlog", user_permissions__codename=codename,
    )


def organization_audit_events(user, organization_id):
    return AuditLog.objects.filter(
        organization_id=organization_id,
        organization_id__in=admin_memberships(user, organization_id).values("organization_id"),
    ).order_by("-created_at", "-id")


def platform_audit_events(user, organization_id):
    """Review a single tenant via the separately granted platform permission."""
    return AuditLog.objects.filter(
        Exists(platform_permission_users(user, VIEW_PLATFORM_AUDIT)), organization_id=organization_id,
    ).order_by("-created_at", "-id")
