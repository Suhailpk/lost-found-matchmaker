from django.contrib import admin
from django.db import connection
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from inventory import image_views


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return Response({"database": "ready", "signed_in": request.user.is_authenticated})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health),
    path("api/v1/", include("config.api_urls")),
    path("item-images/lost/<uuid:image_id>/original/", image_views.lost_image_original, name="lost-image-original"),
    path(
        "item-images/found/<uuid:organization_id>/<uuid:image_id>/<str:variant>/",
        image_views.found_image_file, name="found-image-file",
    ),
    path(
        "item-images/public/<uuid:publication_id>/<uuid:image_id>/", image_views.public_item_image,
        name="public-item-image",
    ),
]
