from organizations.models import Organization

from .authorization import assigned_found_items, own_lost_reports
from .models import FoundItem, ItemImage


def owner_images(actor, *, include_pending=False):
    images = ItemImage.objects.filter(lost_report__in=own_lost_reports(actor))
    return images if include_pending else images.filter(deletion_requested_at__isnull=True)


def staff_images(actor, organization_id, *, include_pending=False):
    images = ItemImage.objects.filter(found_item__in=assigned_found_items(actor, organization_id))
    return images if include_pending else images.filter(deletion_requested_at__isnull=True)


def public_images():
    return ItemImage.objects.filter(
        found_item__status=FoundItem.Status.LISTED,
        found_item__organization__status=Organization.Status.ACTIVE,
        found_item__organization__public_catalog_enabled=True,
        found_item__custody_location__is_active=True,
        visibility=ItemImage.Visibility.PUBLIC, deletion_requested_at__isnull=True,
    ).exclude(public_derivative="")
