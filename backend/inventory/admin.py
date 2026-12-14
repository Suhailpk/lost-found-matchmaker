from django.contrib import admin

from config.operations_admin import OperationsAdmin, selected_organization

from .authorization import assigned_found_items, assigned_found_reports
from .models import FoundItem, FoundReport


@admin.register(FoundReport)
class FoundReportAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "created_at")

    def get_queryset(self, request):
        return assigned_found_reports(request.user, selected_organization(request))


@admin.register(FoundItem)
class FoundItemAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "received_at")

    def get_queryset(self, request):
        return assigned_found_items(request.user, selected_organization(request))
