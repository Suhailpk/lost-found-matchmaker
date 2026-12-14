from django.contrib import admin
from django.db import connection
from django.urls import path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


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
]
