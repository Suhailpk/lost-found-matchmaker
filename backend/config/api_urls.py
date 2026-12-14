from django.urls import include, path

from claims import api as claim_api
from inventory import api as inventory_api
from organizations import api as organization_api


urlpatterns = [
    path("", include(organization_api.urlpatterns)),
    path("", include(inventory_api.urlpatterns)),
    path("", include(claim_api.urlpatterns)),
    path("staff/<uuid:organization_id>/", include(inventory_api.staff_urls + claim_api.staff_urls)),
    path("organizations/<uuid:organization_id>/manage/", include(organization_api.admin_urls)),
]
