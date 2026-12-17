import csv

from django.db import transaction
from django.http import HttpResponse
from django.urls import path
from rest_framework import serializers
from rest_framework.response import Response

from audit.events import Action
from audit.services import record_event
from config.api import endpoint, payload, representation
from inventory.authorization import assigned_found_items
from organizations.api import admin_tenant
from organizations.services import _lock_admin_context

from .holds import set_item_hold, set_owner_report_hold
from .policy import TENANT_DEFAULTS, minimum_days, set_tenant_retention, tenant_days


EXPORT_LIMIT = 1000


@endpoint("GET", "PUT")
def tenant_policy(request, organization_id):
    organization = admin_tenant(request.user, organization_id)
    if request.method == "PUT":
        args = payload(request, **{
            field: serializers.IntegerField(allow_null=True, min_value=minimum_days(field), max_value=maximum)
            for field, maximum in TENANT_DEFAULTS.items()
        })
        organization = set_tenant_retention(actor=request.user, organization_id=organization.pk, **args)
    return Response({
        "configured": representation(organization, *TENANT_DEFAULTS),
        "effective": {field: tenant_days(organization, field) for field in TENANT_DEFAULTS},
        "bounds": {field: [minimum_days(field), maximum] for field, maximum in TENANT_DEFAULTS.items()},
    })


@endpoint("POST")
def tenant_item_hold(request, organization_id, item_id, hold_id=None):
    organization = admin_tenant(request.user, organization_id)
    payload(request)
    hold = set_item_hold(
        actor=request.user, organization_id=organization.pk, item_public_id=item_id, release_id=hold_id,
    )
    return Response(representation(hold, "public_id", "created_at", "released_at"), status=200 if hold_id else 201)


@endpoint("POST")
def platform_report_hold(request, report_id, hold_id=None):
    payload(request)
    hold = set_owner_report_hold(actor=request.user, report_public_id=report_id, release_id=hold_id)
    return Response(representation(hold, "public_id", "created_at", "released_at"), status=200 if hold_id else 201)


def csv_cell(value):
    value = str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@endpoint("POST")
@transaction.atomic
def inventory_export(request, organization_id):
    organization = admin_tenant(request.user, organization_id)
    payload(request)
    _lock_admin_context(request.user, organization.pk)
    # Current assignment is part of this single query. Export only typed fields.
    rows = list(assigned_found_items(request.user, organization.pk).order_by("pk").values_list(
        "public_id", "status", "received_at",
    )[:EXPORT_LIMIT + 1])
    if len(rows) > EXPORT_LIMIT:
        raise serializers.ValidationError({"detail": "Inventory exceeds the synchronous export limit."})
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="inventory.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    writer = csv.writer(response)
    writer.writerow(("public_id", "status", "received_at"))
    for public_id, status, received_at in rows:
        writer.writerow([csv_cell(value) for value in (public_id, status, received_at.isoformat())])
    record_event(
        organization_id=organization.pk, actor=request.user, action=Action.INVENTORY_EXPORTED, subject=organization,
    )
    return response


tenant_urls = [
    path("retention/", tenant_policy),
    path("items/<uuid:item_id>/dispute-holds/", tenant_item_hold),
    path("items/<uuid:item_id>/dispute-holds/<uuid:hold_id>/release/", tenant_item_hold),
    path("inventory-export/", inventory_export),
]

platform_urls = [
    path("platform/lost-reports/<uuid:report_id>/dispute-holds/", platform_report_hold),
    path("platform/lost-reports/<uuid:report_id>/dispute-holds/<uuid:hold_id>/release/", platform_report_hold),
]
