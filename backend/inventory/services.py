from datetime import date, datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from audit.events import Action
from audit.services import record_event
from organizations.authorization import (
    authorized_locations,
    has_active_membership,
    lock_organization_for_child_write,
)
from organizations.models import Location, Organization, OrganizationMembership, StaffLocationAssignment

from .authorization import assigned_found_items, assigned_found_reports
from .models import Category, FoundItem, FoundReport, ItemPrivateDetail


MAX_DESCRIPTION_LENGTH = 4000
MAX_VERIFICATION_NOTES_LENGTH = 4000


def _active_account(user):
    if not user.is_authenticated or not get_user_model().objects.filter(pk=user.pk, is_active=True).exists():
        raise PermissionDenied("An active account is required.")


def _lock_staff_membership(actor, organization_id):
    if not actor.is_authenticated:
        raise PermissionDenied("An active organization membership is required.")
    lock_organization_for_child_write(organization_id)
    membership = OrganizationMembership.objects.select_for_update(no_key=True).filter(
        organization_id=organization_id, user_id=actor.pk,
    ).first()
    if membership is None or not has_active_membership(actor, organization_id):
        raise PermissionDenied("An active organization membership is required.")
    return membership


def _lock_assigned_locations(actor, membership, location_ids):
    location_ids = set(location_ids)
    organization_id = membership.organization_id
    locations = Location.objects.select_for_update(no_key=True).filter(
        organization_id=organization_id, pk__in=location_ids,
    ).order_by("pk")
    list(locations)
    list(
        StaffLocationAssignment.objects.select_for_update(no_key=True)
        .filter(membership=membership, location_id__in=location_ids).order_by("pk")
    )
    allowed = authorized_locations(actor, organization_id).filter(pk__in=location_ids).values_list("pk", flat=True)
    if set(allowed) != location_ids:
        raise PermissionDenied("An active assignment at each custody location is required.")


def _description(description_en, description_ml):
    english = description_en.strip()
    malayalam = description_ml.strip()
    if not (english or malayalam):
        raise ValidationError("Provide a description in English or Malayalam.")
    if max(len(english), len(malayalam)) > MAX_DESCRIPTION_LENGTH:
        raise ValidationError("A description is too long.")
    return {"description_en": english, "description_ml": malayalam}


def _discovery(organization_id, found_location_id, found_location_hint, found_on, *, latest_day):
    hint = found_location_hint.strip()
    if found_location_id is None and not hint:
        raise ValidationError({"found_location_hint": "Provide a discovery location or description."})
    if found_location_id is not None and not Location.objects.filter(
        organization_id=organization_id, pk=found_location_id,
    ).exists():
        raise ValidationError({"found_location": "Discovery location must belong to the selected organization."})
    if len(hint) > 240:
        raise ValidationError({"found_location_hint": "The discovery description is too long."})
    if found_on is not None and (type(found_on) is not date or found_on > latest_day):
        raise ValidationError({"found_on": "Use a discovery date no later than the intake or receipt date."})
    return {"found_location_id": found_location_id, "found_location_hint": hint, "found_on": found_on}


def _receipt(received_at, now):
    if not isinstance(received_at, datetime) or timezone.is_naive(received_at) or received_at > now:
        raise ValidationError({"received_at": "Provide an actual, timezone-aware receipt time no later than now."})


def _audit(actor, action, subject, **metadata):
    record_event(
        organization_id=subject.organization_id, actor=actor, action=action, subject=subject, metadata=metadata,
    )


@transaction.atomic
def submit_found_report(
    *, reporter, organization_id, intake_location_id, category_id,
    description_en="", description_ml="", found_location_id=None, found_location_hint="", found_on=None,
):
    _active_account(reporter)
    lock_organization_for_child_write(organization_id)
    if not Organization.objects.filter(pk=organization_id, status=Organization.Status.ACTIVE).exists():
        raise PermissionDenied("Intake is only available in active organizations.")
    location = Location.objects.select_for_update(no_key=True).filter(
        organization_id=organization_id, pk=intake_location_id, is_active=True,
    ).first()
    if location is None:
        raise ValidationError({"intake_location": "Choose an active intake location in the selected organization."})

    report = FoundReport.objects.create(
        organization_id=organization_id, reporter=reporter, intake_location=location,
        category=Category.objects.get(pk=category_id, is_active=True),
        **_description(description_en, description_ml),
        **_discovery(
            organization_id, found_location_id, found_location_hint, found_on, latest_day=timezone.localdate(),
        ),
    )
    _audit(reporter, Action.FOUND_REPORT_SUBMITTED, report)
    return report


@transaction.atomic
def receive_found_item(
    *, actor, organization_id, custody_location_id, category_id, received_at,
    description_en="", description_ml="", found_location_id=None, found_location_hint="", found_on=None,
):
    membership = _lock_staff_membership(actor, organization_id)
    _lock_assigned_locations(actor, membership, [custody_location_id])
    _receipt(received_at, timezone.now())
    if found_location_id is None and not found_location_hint.strip():
        found_location_hint = "unknown"
    item = FoundItem.objects.create(
        organization_id=organization_id, custody_location_id=custody_location_id, received_by=actor,
        received_at=received_at, category=Category.objects.get(pk=category_id, is_active=True),
        **_description(description_en, description_ml),
        **_discovery(
            organization_id, found_location_id, found_location_hint, found_on,
            latest_day=timezone.localdate(received_at),
        ),
    )
    _audit(actor, Action.FOUND_ITEM_RECEIVED, item, custody_location_id=custody_location_id)
    return item


@transaction.atomic
def accept_found_report(
    *, actor, organization_id, report_id, received_at, description_en="", description_ml="", category_id=None,
):
    membership = _lock_staff_membership(actor, organization_id)
    report = assigned_found_reports(actor, organization_id).select_for_update(no_key=True).get(pk=report_id)
    if report.reporter_id == actor.pk:
        raise PermissionDenied("A finder cannot accept their own report.")
    if report.status == FoundReport.Status.ACCEPTED:
        item = FoundItem.objects.select_for_update(no_key=True).get(organization_id=organization_id, source_report=report)
        _lock_assigned_locations(actor, membership, [report.intake_location_id, item.custody_location_id])
        return item
    _lock_assigned_locations(actor, membership, [report.intake_location_id])
    if report.status != FoundReport.Status.PENDING:
        raise ValidationError("Only pending reports can be accepted.")

    now = timezone.now()
    _receipt(received_at, now)
    if report.found_on is not None and report.found_on > timezone.localdate(received_at):
        raise ValidationError({"received_at": "Receipt cannot precede discovery."})
    category = Category.objects.get(pk=report.category_id if category_id is None else category_id, is_active=True)
    description = _description(description_en, description_ml)
    report.status = FoundReport.Status.ACCEPTED
    report.reviewed_by = actor
    report.reviewed_at = now
    report.received_at = received_at
    report.save(update_fields=["status", "reviewed_by", "reviewed_at", "received_at", "updated_at"])
    item = FoundItem.objects.create(
        organization_id=organization_id, source_report=report, category=category,
        found_location_id=report.found_location_id, found_location_hint=report.found_location_hint,
        found_on=report.found_on, custody_location_id=report.intake_location_id,
        received_by=actor, received_at=received_at, **description,
    )
    _audit(actor, Action.FOUND_REPORT_ACCEPTED, report, found_item_id=item.pk, finder_id=report.reporter_id)
    return item


@transaction.atomic
def reject_found_report(*, actor, organization_id, report_id, reason):
    membership = _lock_staff_membership(actor, organization_id)
    report = assigned_found_reports(actor, organization_id).select_for_update(no_key=True).get(pk=report_id)
    _lock_assigned_locations(actor, membership, [report.intake_location_id])
    if report.reporter_id == actor.pk:
        raise PermissionDenied("A finder cannot review their own report.")
    if reason not in FoundReport.RejectionReason.values:
        raise ValidationError({"reason": "Choose an approved rejection reason."})
    if report.status == FoundReport.Status.REJECTED and report.rejection_reason == reason:
        return report
    if report.status != FoundReport.Status.PENDING:
        raise ValidationError("Only pending reports can be rejected.")
    report.status = FoundReport.Status.REJECTED
    report.reviewed_by = actor
    report.reviewed_at = timezone.now()
    report.rejection_reason = reason
    report.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
    _audit(actor, Action.FOUND_REPORT_REJECTED, report, reason=reason)
    return report


@transaction.atomic
def transfer_custody(*, actor, organization_id, item_id, destination_location_id):
    membership = _lock_staff_membership(actor, organization_id)
    item = assigned_found_items(actor, organization_id).select_for_update(no_key=True).get(pk=item_id)
    origin_id = item.custody_location_id
    _lock_assigned_locations(actor, membership, [origin_id, destination_location_id])
    if item.status != FoundItem.Status.HELD:
        raise ValidationError("Only held inventory can be transferred in this phase.")
    if origin_id != destination_location_id:
        item.custody_location_id = destination_location_id
        item.save(update_fields=["custody_location", "updated_at"])
        _audit(
            actor, Action.FOUND_ITEM_CUSTODY_TRANSFERRED, item,
            from_location_id=origin_id, to_location_id=destination_location_id,
        )
    return item


@transaction.atomic
def set_item_private_detail(*, actor, organization_id, item_id, serial_number, verification_notes):
    membership = _lock_staff_membership(actor, organization_id)
    item = assigned_found_items(actor, organization_id).select_for_update(no_key=True).get(pk=item_id)
    _lock_assigned_locations(actor, membership, [item.custody_location_id])
    serial_number, verification_notes = serial_number.strip(), verification_notes.strip()
    if len(serial_number) > 128 or len(verification_notes) > MAX_VERIFICATION_NOTES_LENGTH:
        raise ValidationError("Private detail exceeds the supported length.")
    detail, created = ItemPrivateDetail.objects.get_or_create(
        found_item=item, defaults={"serial_number": serial_number, "verification_notes": verification_notes},
    )
    if not created:
        if detail.serial_number == serial_number and detail.verification_notes == verification_notes:
            return detail
        detail.serial_number = serial_number
        detail.verification_notes = verification_notes
        detail.save(update_fields=["serial_number", "verification_notes", "updated_at"])
    _audit(actor, Action.FOUND_ITEM_PRIVATE_DETAIL_CHANGED, item)
    return detail
