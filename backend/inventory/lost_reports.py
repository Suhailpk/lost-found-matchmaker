from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from organizations.models import Location, Organization

from .authorization import own_lost_reports
from .models import Category, LostReport
from .validation import require_active_account, validated_description


EDITABLE_STATUSES = {LostReport.Status.DRAFT, LostReport.Status.OPEN}


def eligible_lost_report_locations():
    return Location.objects.filter(
        is_active=True, organization__status=Organization.Status.ACTIVE,
        organization__public_catalog_enabled=True,
    )


def _lock_owned_report(actor, report_id):
    return own_lost_reports(actor).select_for_update(no_key=True).get(pk=report_id)


def _require_editable(report):
    if report.status not in EDITABLE_STATUSES:
        raise ValidationError("Only draft and open lost reports can be edited.")


def _lost_dates(lost_from, lost_until):
    today = timezone.localdate()
    for key, value in (("lost_from", lost_from), ("lost_until", lost_until)):
        if value is not None and (type(value) is not date or value > today):
            raise ValidationError({key: "Use a calendar date on or before today."})
    if lost_from is not None and lost_until is not None and lost_from > lost_until:
        raise ValidationError({"lost_until": "The latest loss date must be on or after the earliest loss date."})
    return {"lost_from": lost_from, "lost_until": lost_until}


def _eligible_links(report):
    return report.location_links.filter(location__in=eligible_lost_report_locations())


def _set_status(report, status):
    report.status = status
    report.save(update_fields=["status", "updated_at"])
    return report


def create_lost_report(*, actor, category_id, description_en="", description_ml="", lost_from=None, lost_until=None):
    require_active_account(actor)
    return LostReport.objects.create(
        owner=actor, category=Category.objects.get(pk=category_id, is_active=True),
        **validated_description(description_en, description_ml),
        **_lost_dates(lost_from, lost_until),
    )


@transaction.atomic
def update_lost_report(
    *, actor, report_id, description_en="", description_ml="", lost_from=None, lost_until=None, category_id=None,
):
    report = _lock_owned_report(actor, report_id)
    _require_editable(report)
    if report.status == LostReport.Status.OPEN and not _eligible_links(report).exists():
        raise ValidationError("Select an eligible location before editing this open report.")

    fields = validated_description(description_en, description_ml) | _lost_dates(lost_from, lost_until)
    if category_id is not None:
        fields["category_id"] = Category.objects.get(pk=category_id, is_active=True).pk
    for name, value in fields.items():
        setattr(report, name, value)
    report.save(update_fields=[*fields, "updated_at"])
    return report


@transaction.atomic
def select_lost_report_location(*, actor, report_id, location_id, location_hint=""):
    report = _lock_owned_report(actor, report_id)
    _require_editable(report)
    if not eligible_lost_report_locations().filter(pk=location_id).exists():
        raise ValidationError({"location": "Choose an active location in an active participating organization."})
    hint = location_hint.strip()
    if len(hint) > 240:
        raise ValidationError({"location_hint": "The location hint is too long."})

    link, created = report.location_links.get_or_create(location_id=location_id, defaults={"location_hint": hint})
    if not created and link.location_hint != hint:
        link.location_hint = hint
        link.save(update_fields=["location_hint", "updated_at"])
    return link


@transaction.atomic
def remove_lost_report_location(*, actor, report_id, location_id):
    report = _lock_owned_report(actor, report_id)
    _require_editable(report)
    link = report.location_links.filter(location_id=location_id).first()
    if link is None:
        return
    if report.status == LostReport.Status.OPEN and not _eligible_links(report).exclude(pk=link.pk).exists():
        raise ValidationError({"location": "An open lost report must retain an eligible location."})
    link.delete()


@transaction.atomic
def open_lost_report(*, actor, report_id):
    report = _lock_owned_report(actor, report_id)
    if report.status == LostReport.Status.OPEN:
        return report
    if report.status != LostReport.Status.DRAFT:
        raise ValidationError("Only a draft lost report can be opened.")
    if not Category.objects.filter(pk=report.category_id, is_active=True).exists():
        raise ValidationError({"category": "Select an active category before opening the report."})
    if not _eligible_links(report).exists():
        raise ValidationError({"locations": "Choose at least one eligible location before opening the report."})
    return _set_status(report, LostReport.Status.OPEN)


@transaction.atomic
def withdraw_lost_report(*, actor, report_id):
    report = _lock_owned_report(actor, report_id)
    if report.status == LostReport.Status.WITHDRAWN:
        return report
    _require_editable(report)
    return _set_status(report, LostReport.Status.WITHDRAWN)


@transaction.atomic
def resolve_lost_report(*, actor, report_id):
    report = _lock_owned_report(actor, report_id)
    if report.status == LostReport.Status.RESOLVED:
        return report
    if report.status != LostReport.Status.OPEN:
        raise ValidationError("Only an open lost report can be resolved.")
    return _set_status(report, LostReport.Status.RESOLVED)
