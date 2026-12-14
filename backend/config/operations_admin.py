from django.contrib import admin
from django.core.exceptions import PermissionDenied

from organizations.authorization import has_active_membership


TENANT_SESSION_KEY = "operations_organization"


def selected_organization(request):
    organization_id = request.session.get(TENANT_SESSION_KEY)
    if has_active_membership(request.user, organization_id):
        return organization_id
    return None


class ReadOnlyOperationsAdmin(admin.ModelAdmin):
    actions = None
    show_full_result_count = False

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return bool(request.user.is_active and request.user.is_staff and selected_organization(request))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def lookup_allowed(self, lookup, value, request):
        # Related lookup parameters can disclose attributes excluded from the screen.
        return False

    def to_field_allowed(self, request, to_field):
        return False

    def history_view(self, request, object_id, extra_context=None):
        # Django's generic admin history exposes internal account names.
        raise PermissionDenied


class OperationsAdmin(ReadOnlyOperationsAdmin):
    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and (
            obj is None or obj.organization_id == selected_organization(request)
        )
