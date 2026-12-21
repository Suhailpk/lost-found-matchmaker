from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from operations.holds import item_held, lock_linked_reports, report_held
from organizations.authorization import lock_organization_for_child_write

from .authorization import assigned_found_items
from .image_access import owner_images, staff_images
from .image_content import sanitized_preview, validated_original
from .image_storage import private_file_transaction
from .lost_reports import _lock_owned_report, _require_editable
from .models import FoundItem, ItemImage, LostReport
from .publication import publication_photo_changed
from .services import _lock_assigned_locations, _lock_staff_membership


def _lock_found_parent(actor, membership, item_id):
    item = assigned_found_items(actor, membership.organization_id).select_for_update(no_key=True).get(pk=item_id)
    _lock_assigned_locations(actor, membership, [item.custody_location_id])
    return item


def _lock_staff_image(actor, organization_id, image_id, *, include_pending=False):
    membership = _lock_staff_membership(actor, organization_id)
    scope = staff_images(actor, organization_id, include_pending=include_pending)
    item_id = scope.values_list("found_item_id", flat=True).get(pk=image_id)
    item = _lock_found_parent(actor, membership, item_id)
    return scope.select_for_update(no_key=True).get(pk=image_id, found_item=item), item


def _require_editable_found_images(item):
    if item.status not in (FoundItem.Status.HELD, FoundItem.Status.LISTED):
        raise ValidationError("Upload and moderation require a held or listed found item.")


def _next_position(parent, position):
    if position is None:
        last = parent.images.aggregate(last=Max("position"))["last"]
        position = 0 if last is None else last + 1
    if type(position) is not int or not 0 <= position <= 2**31 - 1:
        raise ValidationError({"position": "Supply a non-negative image position."})
    if parent.images.filter(position=position).exists():
        raise ValidationError({"position": "That position already has an image."})
    return position


def add_found_image(*, actor, organization_id, item_id, source, position=None):
    with private_file_transaction(ItemImage) as save_file:
        membership = _lock_staff_membership(actor, organization_id)
        item = _lock_found_parent(actor, membership, item_id)
        _require_editable_found_images(item)
        position = _next_position(item, position)
        data, extension = validated_original(source)
        original = save_file("original", "original", extension, data)
        return ItemImage.objects.create(found_item=item, position=position, original=original)


def add_lost_image(*, actor, report_id, source, position=None):
    with private_file_transaction(ItemImage) as save_file:
        report = _lock_owned_report(actor, report_id)
        _require_editable(report)
        position = _next_position(report, position)
        data, extension = validated_original(source)
        original = save_file("original", "original", extension, data)
        return ItemImage.objects.create(lost_report=report, position=position, original=original)


def prepare_found_image_preview(*, actor, organization_id, image_id):
    with private_file_transaction(ItemImage) as save_file:
        image, item = _lock_staff_image(actor, organization_id, image_id)
        _require_editable_found_images(item)
        if not image.public_derivative:
            with image.original.open("rb") as original:
                preview = sanitized_preview(original)
            image.public_derivative = save_file("public_derivative", "derivative", "jpg", preview)
            image.preview_token = uuid4()
            image.save(update_fields=["public_derivative", "preview_token", "updated_at"])
        return image


@transaction.atomic
def approve_found_image(*, actor, organization_id, image_id, preview_token):
    """Approve the exact sanitized preview after staff have checked its visible content."""
    image, item = _lock_staff_image(actor, organization_id, image_id)
    _require_editable_found_images(item)
    if not image.public_derivative or image.preview_token != preview_token:
        raise ValidationError("Review the current sanitized preview before approving this image.")
    if not image.public_derivative.storage.exists(image.public_derivative.name):
        raise ValidationError("The sanitized preview is unavailable.")
    if image.visibility != ItemImage.Visibility.PUBLIC:
        publication_photo_changed(actor, item)
        image.visibility = ItemImage.Visibility.PUBLIC
        image.approved_by = actor
        image.approved_at = timezone.now()
        image.save(update_fields=["visibility", "approved_by", "approved_at", "updated_at"])
    return image


def _clear_image_approval(image):
    image.visibility = ItemImage.Visibility.PRIVATE
    image.approved_by = None
    image.approved_at = None
    image.preview_token = uuid4() if image.public_derivative else None


@transaction.atomic
def revoke_found_image(*, actor, organization_id, image_id):
    image, item = _lock_staff_image(actor, organization_id, image_id)
    if image.visibility == ItemImage.Visibility.PUBLIC:
        publication_photo_changed(actor, item)
    _clear_image_approval(image)
    image.save(update_fields=["visibility", "approved_by", "approved_at", "preview_token", "updated_at"])
    return image


def _mark_for_deletion(image, *, retention=False):
    if image.deletion_requested_at is None:
        _clear_image_approval(image)
        image.deletion_requested_at = timezone.now()
        image.retention_requested = retention
        image.save(update_fields=[
            "visibility", "approved_by", "approved_at", "preview_token", "deletion_requested_at",
            "retention_requested", "updated_at",
        ])
    return image


@transaction.atomic
def request_found_image_deletion(*, actor, organization_id, image_id):
    image, item = _lock_staff_image(actor, organization_id, image_id, include_pending=True)
    if image.visibility == ItemImage.Visibility.PUBLIC:
        publication_photo_changed(actor, item)
    return _mark_for_deletion(image)


@transaction.atomic
def request_lost_image_deletion(*, actor, image_id):
    scope = owner_images(actor, include_pending=True)
    report_id = scope.values_list("lost_report_id", flat=True).get(pk=image_id)
    report = _lock_owned_report(actor, report_id)
    image = scope.select_for_update(no_key=True).get(pk=image_id, lost_report=report)
    return _mark_for_deletion(image)


@transaction.atomic(durable=True)
def purge_requested_image(image_id, *, retention_now=None):
    """Run only after the deletion request committed. A missing file is already removed."""
    parent = ItemImage.objects.filter(pk=image_id).values_list(
        "found_item_id", "found_item__organization_id", "lost_report_id",
    ).first()
    if parent is None:
        return False
    item_id, organization_id, report_id = parent
    if item_id is not None:
        lock_organization_for_child_write(organization_id)
        FoundItem.objects.select_for_update(no_key=True).get(pk=item_id)
        lock_linked_reports(item_id)
        held = item_held(item_id)
    else:
        report = LostReport.objects.select_for_update(no_key=True).filter(pk=report_id).first()
        held = report is None or report_held(report_id)
    if held:
        return False
    image = ItemImage.objects.select_for_update(no_key=True).filter(pk=image_id).first()
    if image is None:
        return False
    if image.deletion_requested_at is None:
        raise ValidationError("Request image deletion before purging its files.")
    if image.retention_requested:
        from operations.retention import found_photo_candidates, lost_report_candidates

        if retention_now is None:
            return False
        if item_id is not None and not found_photo_candidates(retention_now).filter(pk=image.pk).exists():
            return False
        if report_id is not None and not lost_report_candidates(retention_now).filter(pk=report_id).exists():
            return False
    for media in (image.public_derivative, image.original):
        if media:
            try:
                media.storage.delete(media.name)
            except FileNotFoundError:
                pass
    from matching.models import ItemEmbedding

    # Delete derived embeddings inside the hold-checked parent lock before removing protected ItemImage.
    ItemEmbedding.objects.filter(image_id=image.pk).delete()
    image.delete()
    return True
