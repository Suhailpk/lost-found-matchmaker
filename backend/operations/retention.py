from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q, Value
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from audit.models import AuditLog
from claims.models import CLAIM_ACTIVE_STATUSES, Claim, ClaimEvidence, VerificationLog
from inventory import image_services
from inventory.models import FoundItem, ItemImage, LostReport
from organizations.authorization import lock_organization_for_child_write

from .holds import active_holds, item_held, lock_linked_reports, report_held
from .policy import (
    AUDIT_YEARS, EVIDENCE_DAYS, FOUND_PHOTO_DAYS, LOST_REPORT_DAYS, VERIFICATION_YEARS, calendar_cutoff, minimum_days,
)


CLOSED_REPORTS = (LostReport.Status.RESOLVED, LostReport.Status.WITHDRAWN, LostReport.Status.EXPIRED)
CLOSED_ITEMS = (FoundItem.Status.RETURNED, FoundItem.Status.RETIRED)
EVIDENCE_FIELD = "evidence_retention_days"
PHOTO_FIELD = "found_photo_retention_days"


def _due(field, closed_at, now, default, tenant_field):
    duration = Greatest(Coalesce(F(field), Value(default)), Value(minimum_days(tenant_field)))
    return Q(**{f"{closed_at}__lte": Value(now) - duration * Value(timedelta(days=1))})


def due_evidence(now):
    return ClaimEvidence.objects.exclude(claim__status__in=CLAIM_ACTIVE_STATUSES).filter(
        _due(f"claim__organization__{EVIDENCE_FIELD}", "claim__updated_at", now, EVIDENCE_DAYS, EVIDENCE_FIELD),
    )


def visible_evidence(queryset, now):
    item = OuterRef("claim__found_item_id")
    holds = Q(Exists(active_holds().filter(found_item_id=item))) | Q(Exists(
        Claim.objects.filter(found_item_id=item, lost_report__dispute_holds__released_at__isnull=True,
                             lost_report__dispute_holds__isnull=False),
    ))
    return queryset.filter(deletion_requested_at__isnull=True).filter(
        Q(claim__status__in=CLAIM_ACTIVE_STATUSES) | holds
        | ~_due(f"claim__organization__{EVIDENCE_FIELD}", "claim__updated_at", now, EVIDENCE_DAYS, EVIDENCE_FIELD),
    )


def found_photo_candidates(now):
    return ItemImage.objects.filter(found_item__status__in=CLOSED_ITEMS).filter(
        _due(f"found_item__organization__{PHOTO_FIELD}", "found_item__updated_at", now, FOUND_PHOTO_DAYS, PHOTO_FIELD),
    )


def lost_report_candidates(now):
    return LostReport.objects.filter(
        status__in=CLOSED_REPORTS, updated_at__lte=now - timedelta(days=LOST_REPORT_DAYS),
        retention_redacted_at__isnull=True,
    )


def _lock_item(organization_id, item_id):
    lock_organization_for_child_write(organization_id)
    item = FoundItem.objects.select_for_update(no_key=True).get(pk=item_id, organization_id=organization_id)
    lock_linked_reports(item.pk)
    return item


def _delete_storage_field(field):
    if field:
        try:
            field.storage.delete(field.name)
        except FileNotFoundError:
            pass


def _evidence_scope(evidence_id):
    return ClaimEvidence.objects.filter(pk=evidence_id).values_list(
        "claim__organization_id", "claim__found_item_id", "claim_id",
    ).first()


@transaction.atomic(durable=True)
def stage_evidence(evidence_id, now):
    scope = _evidence_scope(evidence_id)
    if scope is None:
        return False
    organization_id, item_id, claim_id = scope
    _lock_item(organization_id, item_id)
    Claim.objects.select_for_update(no_key=True).get(pk=claim_id)
    if item_held(item_id) or not due_evidence(now).filter(pk=evidence_id).exists():
        return False
    ClaimEvidence.objects.filter(pk=evidence_id, deletion_requested_at__isnull=True).update(deletion_requested_at=now)
    return True


@transaction.atomic(durable=True)
def purge_evidence(evidence_id, now):
    scope = _evidence_scope(evidence_id)
    if scope is None:
        return False
    organization_id, item_id, claim_id = scope
    _lock_item(organization_id, item_id)
    Claim.objects.select_for_update(no_key=True).get(pk=claim_id)
    evidence = ClaimEvidence.objects.select_for_update(no_key=True).filter(
        pk=evidence_id, deletion_requested_at__isnull=False,
    ).first()
    if evidence is None or item_held(item_id) or not due_evidence(now).filter(pk=evidence_id).exists():
        return False
    _delete_storage_field(evidence.attachment)
    evidence.delete()
    return True


@transaction.atomic(durable=True)
def stage_found_photo(image_id, now):
    scope = ItemImage.objects.filter(pk=image_id, found_item__isnull=False).values_list(
        "found_item__organization_id", "found_item_id",
    ).first()
    if scope is None:
        return False
    organization_id, item_id = scope
    item = _lock_item(organization_id, item_id)
    image = ItemImage.objects.select_for_update(no_key=True).filter(pk=image_id).first()
    if image is None or item_held(item.pk) or not found_photo_candidates(now).filter(pk=image_id).exists():
        return False
    image_services._mark_for_deletion(image, retention=True)
    return True


@transaction.atomic(durable=True)
def stage_lost_photos(report_id, now):
    report = LostReport.objects.select_for_update(no_key=True).filter(pk=report_id).first()
    if report is None or report_held(report_id) or not lost_report_candidates(now).filter(pk=report_id).exists():
        return False
    for image in report.images.select_for_update(no_key=True).order_by("pk").iterator(chunk_size=100):
        image_services._mark_for_deletion(image, retention=True)
    return True


@transaction.atomic(durable=True)
def finish_lost_report(report_id, now):
    report = LostReport.objects.select_for_update(no_key=True).filter(pk=report_id).first()
    if (report is None or report_held(report_id) or report.images.exists()
            or not lost_report_candidates(now).filter(pk=report_id).exists()):
        return False
    report.location_links.all().delete()
    if Claim.objects.filter(lost_report=report).exists() or report.dispute_holds.exists():
        # Preserve protected references while removing the owner's descriptive data.
        report.description_en = "[retention redacted]"
        report.description_ml = ""
        report.lost_from = report.lost_until = None
        report.retention_redacted_at = now
        report.save(update_fields=[
            "description_en", "description_ml", "lost_from", "lost_until", "retention_redacted_at",
        ])
    else:
        report.delete()
    return True


def retain_closed_report(report_id, now):
    if not stage_lost_photos(report_id, now):
        return False
    images = ItemImage.objects.filter(lost_report_id=report_id).order_by("pk")
    for image_id in images.values_list("pk", flat=True).iterator(chunk_size=100):
        image_services.purge_requested_image(image_id, retention_now=now)
    return finish_lost_report(report_id, now)


def retain_evidence(evidence_id, now):
    return stage_evidence(evidence_id, now) and purge_evidence(evidence_id, now)


def retain_found_photo(image_id, now):
    return stage_found_photo(image_id, now) and image_services.purge_requested_image(image_id, retention_now=now)


def protected_history(now):
    return {
        "verification_due_preserved": VerificationLog.objects.filter(
            created_at__lte=calendar_cutoff(now, VERIFICATION_YEARS),
        ).count(),
        "audit_due_preserved": AuditLog.objects.filter(created_at__lte=calendar_cutoff(now, AUDIT_YEARS)).count(),
    }
