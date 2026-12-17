from django.contrib import admin

from config.operations_admin import OperationsAdmin, selected_organization

from .authorization import _assigned_claims
from .models import Claim, Handover


@admin.register(Claim)
class ClaimAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "created_at")

    def get_queryset(self, request):
        return _assigned_claims(request.user, selected_organization(request))


@admin.register(Handover)
class HandoverAdmin(OperationsAdmin):
    fields = readonly_fields = list_display = ("public_id", "status", "scheduled_for", "completed_at")

    def get_queryset(self, request):
        organization_id = selected_organization(request)
        return super().get_queryset(request).filter(
            organization_id=organization_id, claim__in=_assigned_claims(request.user, organization_id),
        )
