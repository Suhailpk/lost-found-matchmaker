from django.urls import include, path

from accounts import api as account_api
from claims import api as claim_api
from inventory import api as inventory_api
from inventory import publication_api
from matching import urls as matching_urls
from organizations import api as organization_api
from operations import api as operations_api


urlpatterns = [
    path("auth/", include(account_api.urlpatterns)),
    path("", include(organization_api.urlpatterns)),
    path("", include(inventory_api.urlpatterns)),
    path("", include(claim_api.urlpatterns)),
    path("", include(operations_api.platform_urls)),
    path("matching/", include(matching_urls.urlpatterns)),
    path("staff/<uuid:organization_id>/", include(inventory_api.staff_urls + claim_api.staff_urls + publication_api.urlpatterns)),
    path("organizations/<uuid:organization_id>/manage/", include(organization_api.admin_urls + operations_api.tenant_urls)),
]
