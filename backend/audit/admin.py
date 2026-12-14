from django.contrib import admin

from config.operations_admin import OperationsAdmin, selected_organization
from organizations.authorization import is_organization_admin

from .models import AuditLog
from .services import organization_audit_events


@admin.register(AuditLog)
class AuditLogAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("action", "subject_type", "created_at")

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and is_organization_admin(
            request.user, selected_organization(request),
        )

    def get_queryset(self, request):
        return organization_audit_events(request.user, selected_organization(request))
