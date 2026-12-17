from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from rest_framework import serializers as s
from rest_framework.response import Response

from config.api import Boolean, endpoint, page, payload, representation
from organizations.authorization import member_organizations

from . import publication
from .image_views import _file_response
from .models import ItemImage, PublicationReview


def review_data(review):
    return representation(
        review, "revision", "state", "sensitive", "description_en", "description_ml", "location_label", "exception_reason",
    ) | {
        "item": review.item.public_id, "approved_preview_count": len(review.preview_tokens),
        "previews": review_previews(review),
    }


def _approved_photos():
    return ItemImage.objects.filter(
        visibility=ItemImage.Visibility.PUBLIC, deletion_requested_at__isnull=True,
    ).only("found_item", "public_id", "preview_token").order_by("position")


def review_previews(review):
    item = review.item
    photos = getattr(item, "review_photos", None)
    if photos is None:
        photos = _approved_photos().filter(found_item=item)
    tokens = set(review.preview_tokens)
    return [
        reverse("publication-review-preview", args=[item.organization.public_id, item.public_id, photo.public_id])
        for photo in photos if photo.preview_token in tokens
    ]


@never_cache
@require_safe
def review_preview(request, organization_id, item_id, image_id):
    org = get_object_or_404(member_organizations(request.user), public_id=organization_id)
    item = get_object_or_404(
        publication.publication_scope(request.user, org.pk), public_id=item_id, custody_location__is_active=True,
    )
    review = get_object_or_404(PublicationReview, item=item, state__in=("pending", "published"))
    image = get_object_or_404(
        ItemImage, found_item=item, public_id=image_id, visibility=ItemImage.Visibility.PUBLIC,
        deletion_requested_at__isnull=True, preview_token__in=review.preview_tokens,
    )
    return _file_response(image.public_derivative)


def _organization(actor, organization_id):
    return member_organizations(actor).only("pk").get(public_id=organization_id)


@endpoint("GET")
def pending_reviews(request, organization_id):
    org = _organization(request.user, organization_id)
    return page(request, PublicationReview.objects.filter(
        item__in=publication.publication_scope(request.user, org.pk).filter(status="held"),
        state=PublicationReview.State.PENDING,
    ).select_related("item__organization").prefetch_related(
        Prefetch("item__images", queryset=_approved_photos(), to_attr="review_photos"),
    ), review_data)


@endpoint("GET")
def item_review(request, organization_id, item_id):
    org = _organization(request.user, organization_id)
    review = PublicationReview.objects.select_related("item__organization").get(
        item__in=publication.publication_scope(request.user, org.pk), item__public_id=item_id,
    )
    return Response(review_data(review))


@endpoint("POST")
def item_publication_command(request, organization_id, item_id, operation):
    org = _organization(request.user, organization_id)
    common = {"actor": request.user, "organization_id": org.pk, "item_id": item_id}
    if operation == "request":
        args = payload(
            request, description_en=s.CharField(max_length=240, allow_blank=True, default=""),
            description_ml=s.CharField(max_length=240, allow_blank=True, default=""),
            sensitive=Boolean(default=False), reviewed=Boolean(),
        )
        return Response(review_data(publication.request_publication(**common, **args)))
    if operation in ("publish", "approve"):
        args = payload(request, revision=s.UUIDField(), reviewed=Boolean())
        return Response(review_data(publication.publish(**common, sensitive=operation == "approve", **args)))
    if operation == "reject":
        args = payload(request, revision=s.UUIDField(), reason=s.ChoiceField(choices=publication.MANUAL_REASONS))
        return Response(review_data(publication.reject_publication(**common, **args)))
    if operation == "photo-exception":
        args = payload(request, revision=s.UUIDField(), reason=s.ChoiceField(choices=publication.PHOTO_REASONS))
        return Response(review_data(publication.approve_photo_exception(**common, **args)))
    if operation == "unpublish":
        publication.unpublish(**common, **payload(
            request, revision=s.UUIDField(), reason=s.ChoiceField(choices=publication.MANUAL_REASONS),
        ))
        return Response(status=204)
    raise Http404


urlpatterns = [
    path("publication-reviews/", pending_reviews),
    path("items/<uuid:item_id>/publication/", item_review),
    path("items/<uuid:item_id>/publication/previews/<uuid:image_id>/", review_preview, name="publication-review-preview"),
    path("items/<uuid:item_id>/publication/<str:operation>/", item_publication_command),
]
