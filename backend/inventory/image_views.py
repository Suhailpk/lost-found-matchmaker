from pathlib import PurePosixPath

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from organizations.models import Organization

from .image_access import owner_images, public_images, staff_images


def _file_response(media, *, original=False):
    if not media:
        raise Http404
    try:
        stream = media.open("rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    extension = PurePosixPath(media.name).suffix
    response = FileResponse(
        stream, content_type="image/png" if extension == ".png" else "image/jpeg",
        filename=f"item-image{extension}", as_attachment=original,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@never_cache
@require_safe
def lost_image_original(request, image_id):
    image = get_object_or_404(owner_images(request.user), public_id=image_id)
    return _file_response(image.original, original=True)


@never_cache
@require_safe
def found_image_file(request, organization_id, image_id, variant):
    if variant not in ("original", "preview") or not request.user.is_authenticated:
        raise Http404
    organization = get_object_or_404(Organization, public_id=organization_id)
    image = get_object_or_404(staff_images(request.user, organization.pk), public_id=image_id)
    if variant == "original":
        return _file_response(image.original, original=True)
    response = _file_response(image.public_derivative)
    response["X-Image-Preview-Token"] = str(image.preview_token)
    return response


@never_cache
@require_safe
def public_item_image(request, publication_id, image_id):
    image = get_object_or_404(
        public_images(), public_id=image_id, found_item__publication_review__revision=publication_id,
    )
    return _file_response(image.public_derivative)
