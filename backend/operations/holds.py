from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from audit.events import Action
from audit.services import platform_permission_users, record_event
from claims.models import Claim
from inventory.models import FoundItem, LostReport
from organizations.services import _lock_admin_context

from .models import DisputeHold


OWNER_HOLD_PERMISSION = "manage_owner_dispute_holds"


def active_holds():
    return DisputeHold.objects.filter(released_at__isnull=True)


def linked_reports(item_id):
    return LostReport.objects.filter(
        pk__in=Claim.objects.filter(found_item_id=item_id, lost_report__isnull=False).values("lost_report_id"),
    )


def lock_linked_reports(item_id):
    list(linked_reports(item_id).select_for_update(no_key=True).order_by("pk").values_list("pk", flat=True))


def item_held(item_id):
    return active_holds().filter(
        Q(found_item_id=item_id) | Q(lost_report__in=linked_reports(item_id)),
    ).exists()


def report_held(report_id):
    return active_holds().filter(
        Q(lost_report_id=report_id)
        | Q(found_item_id__in=Claim.objects.filter(lost_report_id=report_id).values("found_item_id")),
    ).exists()


def _release(hold, actor):
    if hold.released_at is not None:
        return False
    hold.released_at = timezone.now()
    hold.released_by = actor
    hold.save(update_fields=["released_at", "released_by"])
    return True


@transaction.atomic
def set_item_hold(*, actor, organization_id, item_public_id, release_id=None):
    _lock_admin_context(actor, organization_id)
    item = FoundItem.objects.select_for_update(no_key=True).get(
        organization_id=organization_id, public_id=item_public_id,
    )
    lock_linked_reports(item.pk)
    if release_id is None:
        hold = DisputeHold.objects.create(found_item=item, created_by=actor)
        action = Action.DISPUTE_HOLD_CREATED
    else:
        hold = item.dispute_holds.get(public_id=release_id)
        if not _release(hold, actor):
            return hold
        action = Action.DISPUTE_HOLD_RELEASED
    record_event(organization_id=organization_id, actor=actor, action=action, subject=item, metadata={"hold_id": hold.pk})
    return hold


@transaction.atomic
def set_owner_report_hold(*, actor, report_public_id, release_id=None):
    if not platform_permission_users(actor, OWNER_HOLD_PERMISSION).exists():
        raise PermissionDenied
    report = LostReport.objects.select_for_update(no_key=True).get(public_id=report_public_id)
    if release_id is None:
        return DisputeHold.objects.create(lost_report=report, created_by=actor)
    hold = report.dispute_holds.get(public_id=release_id)
    _release(hold, actor)
    return hold
