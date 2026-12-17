from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction

from audit.events import Action
from audit.services import record_event
from organizations.models import Organization
from organizations.services import _lock_admin_context


EVIDENCE_DAYS = 30
FOUND_PHOTO_DAYS = 90
LOST_REPORT_DAYS = 90
VERIFICATION_YEARS = 1
AUDIT_YEARS = 2
TENANT_DEFAULTS = {
    "evidence_retention_days": EVIDENCE_DAYS,
    "found_photo_retention_days": FOUND_PHOTO_DAYS,
}


def calendar_cutoff(now, years):
    try:
        return now.replace(year=now.year - years)
    except ValueError:  # February 29 in a non-leap cutoff year.
        return now.replace(year=now.year - years, day=28)


def minimum_days(field):
    default = TENANT_DEFAULTS[field]
    minimum = getattr(settings, "OPERATIONAL_RETENTION_MINIMUM_DAYS", {}).get(field, default)
    if type(minimum) is not int or not 1 <= minimum <= default:
        raise ImproperlyConfigured(f"Invalid operational retention floor for {field}.")
    return minimum


def tenant_days(organization, field):
    default = TENANT_DEFAULTS[field]
    return max(minimum_days(field), getattr(organization, field) or default)



@transaction.atomic
def set_tenant_retention(*, actor, organization_id, evidence_retention_days, found_photo_retention_days):
    _lock_admin_context(actor, organization_id, exclusive=True)
    values = {
        "evidence_retention_days": evidence_retention_days,
        "found_photo_retention_days": found_photo_retention_days,
    }
    for field, value in values.items():
        if value is not None and (type(value) is not int or not minimum_days(field) <= value <= TENANT_DEFAULTS[field]):
            raise ValidationError({field: "Duration is outside the configured platform bounds."})
    organization = Organization.objects.get(pk=organization_id)
    if any(getattr(organization, field) != value for field, value in values.items()):
        for field, value in values.items():
            setattr(organization, field, value)
        organization.save(update_fields=[*values, "updated_at"])
        record_event(
            organization_id=organization_id, actor=actor, action=Action.RETENTION_POLICY_CHANGED, subject=organization,
        )
    return organization
