from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef

from config.operations_admin import OperationsAdmin, ReadOnlyOperationsAdmin, TENANT_SESSION_KEY, selected_organization

from .authorization import admin_memberships, authorized_locations, is_organization_admin, member_organizations
from .models import Location, Organization
from .services import set_public_catalog


@admin.register(Organization)
class OrganizationAdmin(ReadOnlyOperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "name", "slug", "status", "public_catalog_enabled")
    actions = ["select_organization", "enable_catalog", "disable_catalog"]

    def get_queryset(self, request):
        return member_organizations(request.user)

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff and (
            obj is None or self.get_queryset(request).filter(pk=obj.pk).exists()
        )

    def has_manage_catalog_permission(self, request):
        return is_organization_admin(request.user, selected_organization(request))

    @admin.action(description="Select organization for operations")
    def select_organization(self, request, queryset):
        selected = list(queryset.values_list("pk", flat=True)[:2])
        if len(selected) != 1:
            self.message_user(request, "Select one active organization.", messages.ERROR)
            return
        request.session[TENANT_SESSION_KEY] = selected[0]
        self.message_user(request, "Organization selected.")

    def _catalog_command(self, request, queryset, enabled):
        selected = selected_organization(request)
        if list(queryset.values_list("pk", flat=True)[:2]) != [selected]:
            raise PermissionDenied
        set_public_catalog(actor=request.user, organization_id=selected, enabled=enabled)
        self.message_user(request, "Catalog setting saved.")

    @admin.action(permissions=["manage_catalog"], description="Enable catalog for the selected organization")
    def enable_catalog(self, request, queryset):
        self._catalog_command(request, queryset, True)

    @admin.action(permissions=["manage_catalog"], description="Disable catalog for the selected organization")
    def disable_catalog(self, request, queryset):
        self._catalog_command(request, queryset, False)


@admin.register(Location)
class LocationAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "name", "code", "public_label", "is_active")

    def get_queryset(self, request):
        organization_id = selected_organization(request)
        return super().get_queryset(request).filter(organization_id=organization_id).filter(
            Exists(admin_memberships(request.user, organization_id))
            | Exists(authorized_locations(request.user, organization_id).filter(pk=OuterRef("pk"))),
        )
