from django.contrib.postgres.fields import ArrayField
from django.db.models import F, Func, UUIDField

from .authorization import assigned_found_items, own_lost_reports, public_found_items
from .models import ItemImage


def owner_images(actor, *, include_pending=False):
    images = ItemImage.objects.filter(lost_report__in=own_lost_reports(actor))
    return images if include_pending else images.filter(deletion_requested_at__isnull=True)


def staff_images(actor, organization_id, *, include_pending=False):
    images = ItemImage.objects.filter(found_item__in=assigned_found_items(actor, organization_id))
    return images if include_pending else images.filter(deletion_requested_at__isnull=True)


def public_images():
    return ItemImage.objects.filter(
        found_item__in=public_found_items(),
        visibility=ItemImage.Visibility.PUBLIC, deletion_requested_at__isnull=True,
        found_item__publication_review__preview_tokens__contains=Func(
            F("preview_token"), template="ARRAY[%(expressions)s]", output_field=ArrayField(UUIDField()),
        ),
    ).exclude(public_derivative="")
