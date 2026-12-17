import unicodedata
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, Q

from audit.events import Action
from organizations.authorization import admin_memberships, authorized_locations
from organizations.models import Location, Organization, OrganizationMembership

from .authorization import assigned_found_items
from .models import Category, FoundItem, ItemImage, PublicationReason, PublicationReview
from .services import _audit, _lock_assigned_locations, _lock_staff_membership


MANUAL_REASONS = (PublicationReason.PRIVACY, PublicationReason.INCORRECT_DETAILS, PublicationReason.CUSTODY_REVIEW)
PHOTO_REASONS = (PublicationReason.PRIVACY, PublicationReason.UNSAFE_PHOTO)


def publication_scope(actor, organization_id):
    # Keep both access paths in the query so a delayed read sees revocation.
    return FoundItem.objects.filter(organization_id=organization_id).filter(
        Exists(admin_memberships(actor, organization_id))
        | Q(custody_location__in=authorized_locations(actor, organization_id)),
    )


def _lock_context(actor, organization_id, item_id, *, admin=False, allow_admin=False):
    membership = _lock_staff_membership(actor, organization_id)
    is_admin = membership.role == OrganizationMembership.Role.ADMIN
    if admin and not is_admin:
        raise PermissionDenied
    items = FoundItem.objects.filter(organization_id=organization_id) if is_admin and (admin or allow_admin) else (
        assigned_found_items(actor, organization_id)
    )
    item = items.select_for_update(no_key=True).get(public_id=item_id)
    if is_admin and (admin or allow_admin):
        site = Location.objects.select_for_update(no_key=True).get(pk=item.custody_location_id)
    else:
        _lock_assigned_locations(actor, membership, [item.custody_location_id])
        site = item.custody_location
    return item, site


def _held(item):
    if item.status != FoundItem.Status.HELD:
        raise ValidationError("Only held inventory can enter or complete publication review.")


def _conflict(actor, item):
    from claims.models import CLAIM_ACTIVE_STATUSES

    if item.claims.filter(claimant=actor, status__in=CLAIM_ACTIVE_STATUSES).exists():
        raise PermissionDenied("A claimant cannot manage publication of their own active claim.")
    if item.source_report_id and item.source_report.reporter_id == actor.pk:
        raise PermissionDenied("A finder cannot manage publication of their own submission.")


def _catalog_ready(item, site):
    if not site.is_active or not Organization.objects.filter(
        pk=item.organization_id, status=Organization.Status.ACTIVE, public_catalog_enabled=True,
    ).exists():
        raise ValidationError("An active custody site and an enabled organization catalog are required.")


def _public_text(value):
    value = value.strip()
    if len(value) > 240 or any(
        char not in " .,-'()–" and unicodedata.category(char)[0] not in ("L", "M") for char in value
    ):
        raise ValidationError("Use only a short general description without numbers, links or identifying details.")
    return value


def _public_location_label(label):
    try:
        # Location labels are designated public by organization administrators.
        _public_text(label)
    except ValidationError as error:
        raise ValidationError("Configure an approximate public custody label without address details.") from error
    return label

def _preview_snapshot(item, *, check_storage=False):
    photos = item.images.select_for_update(no_key=True).filter(
        visibility=ItemImage.Visibility.PUBLIC, deletion_requested_at__isnull=True,
    ).exclude(public_derivative="").order_by("pk")
    tokens = []
    for photo in photos:
        if check_storage and not photo.public_derivative.storage.exists(photo.public_derivative.name):
            raise ValidationError("An approved preview is missing. Revoke it or prepare a replacement.")
        tokens.append(photo.preview_token)
    return sorted(tokens)


@transaction.atomic
def request_publication(*, actor, organization_id, item_id, description_en="", description_ml="", sensitive=False,
                        reviewed=False):
    item, site = _lock_context(actor, organization_id, item_id)
    _held(item)
    _conflict(actor, item)
    if reviewed is not True or type(sensitive) is not bool:
        raise ValidationError("Confirm that the public description and previews were reviewed.")
    text_en, text_ml = _public_text(description_en), _public_text(description_ml)
    if not any(char.isalpha() for char in text_en + text_ml):
        raise ValidationError("Provide a public-safe description in English or Malayalam.")
    category = Category.objects.select_for_update(no_key=True).get(pk=item.category_id, is_active=True)
    review = PublicationReview.objects.filter(item=item).first()
    values = {
        "sensitive": sensitive or category.publication_admin_required or bool(review and review.sensitive),
        "category_id": category.pk, "custody_location_id": site.pk, "location_label": _public_location_label(site.public_label),
        "description_en": text_en, "description_ml": text_ml, "preview_tokens": _preview_snapshot(item),
    }
    if review and review.state == PublicationReview.State.PENDING:
        if all(getattr(review, key) == value for key, value in values.items()):
            return review
    values.update(
        state=PublicationReview.State.PENDING, requested_by=actor, decided_by=None, revision=uuid4(),
        exception_by=None, exception_reason="",
    )
    review, _ = PublicationReview.objects.update_or_create(item=item, defaults=values)
    _audit(actor, Action.PUBLICATION_REQUESTED, item, sensitive=review.sensitive)
    return review


def _pending(item, site, revision, *, check_storage=False):
    review = PublicationReview.objects.filter(item=item, revision=revision, state=PublicationReview.State.PENDING).first()
    category = Category.objects.select_for_update(no_key=True).get(pk=item.category_id, is_active=True)
    if (review is None or review.category_id != category.pk or review.custody_location_id != site.pk
            or review.location_label != site.public_label or (category.publication_admin_required and not review.sensitive)
            or review.preview_tokens != _preview_snapshot(item, check_storage=check_storage)):
        raise ValidationError("Request a fresh review of the current description, custody site and approved previews.")
    return review


def _sensitive_decision(actor, review):
    if not review.sensitive:
        raise ValidationError("This action requires a sensitive publication review.")
    if review.requested_by_id == actor.pk:
        raise PermissionDenied("A different organization administrator must decide a sensitive review.")


@transaction.atomic
def approve_photo_exception(*, actor, organization_id, item_id, revision, reason):
    item, site = _lock_context(actor, organization_id, item_id, admin=True)
    _held(item)
    _conflict(actor, item)
    review = _pending(item, site, revision)
    _sensitive_decision(actor, review)
    if review.preview_tokens or reason not in PHOTO_REASONS:
        raise ValidationError("Choose an approved reason for a sensitive review without approved previews.")
    if review.exception_by_id and review.exception_reason == reason:
        return review
    review.exception_by, review.exception_reason = actor, reason
    review.save(update_fields=["exception_by", "exception_reason", "updated_at"])
    _audit(actor, Action.PHOTO_EXCEPTION_APPROVED, item, reason=reason)
    return review


@transaction.atomic
def publish(*, actor, organization_id, item_id, revision, sensitive=False, reviewed=False):
    item, site = _lock_context(actor, organization_id, item_id, admin=sensitive)
    _conflict(actor, item)
    _catalog_ready(item, site)
    if reviewed is not True:
        raise ValidationError("Confirm review of the public description and photographs.")
    if item.status == FoundItem.Status.LISTED:
        review = PublicationReview.objects.get(item=item)
        if review.revision == revision and review.sensitive == sensitive:
            return review
    _held(item)
    review = _pending(item, site, revision, check_storage=True)
    if sensitive:
        _sensitive_decision(actor, review)
    elif review.sensitive:
        raise PermissionDenied("Sensitive items require independent administrator approval.")
    if not review.preview_tokens and not (review.sensitive and review.exception_by_id):
        raise ValidationError("An approved preview photograph is required.")
    action = Action.ITEM_REPUBLISHED if review.ever_published else Action.ITEM_PUBLISHED
    review.state, review.decided_by, review.ever_published = PublicationReview.State.PUBLISHED, actor, True
    review.save(update_fields=["state", "decided_by", "ever_published", "updated_at"])
    item.status = FoundItem.Status.LISTED
    item.save(update_fields=["status", "updated_at"])
    _audit(actor, Action.PUBLICATION_APPROVED, item, sensitive=review.sensitive)
    _audit(actor, action, item)
    return review


@transaction.atomic
def reject_publication(*, actor, organization_id, item_id, revision, reason):
    item, site = _lock_context(actor, organization_id, item_id, admin=True)
    _held(item)
    _conflict(actor, item)
    if reason not in MANUAL_REASONS:
        raise ValidationError("Choose an approved rejection reason.")
    review = _pending(item, site, revision)
    if review.requested_by_id == actor.pk:
        raise PermissionDenied("A different administrator must reject this review.")
    review.state, review.decided_by = PublicationReview.State.REJECTED, actor
    review.save(update_fields=["state", "decided_by", "updated_at"])
    _audit(actor, Action.PUBLICATION_REJECTED, item, reason=reason)
    return review


def _hide_locked_item(actor, item, reason):
    item.status = FoundItem.Status.HELD
    item.save(update_fields=["status", "updated_at"])
    _audit(actor, Action.ITEM_UNPUBLISHED, item, reason=reason)


@transaction.atomic
def unpublish(*, actor, organization_id, item_id, revision, reason):
    item, _ = _lock_context(actor, organization_id, item_id, allow_admin=True)
    _conflict(actor, item)
    if reason not in MANUAL_REASONS:
        raise ValidationError("Choose an approved unpublication reason.")
    if item.status != FoundItem.Status.LISTED or not PublicationReview.objects.filter(
        item=item, revision=revision, state=PublicationReview.State.PUBLISHED,
    ).exists():
        raise ValidationError("Only the current published revision can be unpublished.")
    _hide_locked_item(actor, item, reason)


def publication_photo_changed(actor, item):
    """The image command already holds the custody item lock."""
    if item.status == FoundItem.Status.LISTED:
        _conflict(actor, item)
        _hide_locked_item(actor, item, PublicationReason.IMAGE_CHANGED)
    else:
        PublicationReview.objects.filter(item=item, state=PublicationReview.State.PENDING).update(
            state=PublicationReview.State.INVALIDATED,
        )
