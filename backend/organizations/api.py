from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.middleware.csrf import get_token
from django.urls import path
from rest_framework import serializers as s
from rest_framework.response import Response

from audit.services import (
    MANAGE_PLATFORM_ORGANIZATIONS, VIEW_PLATFORM_AUDIT, organization_audit_events, platform_audit_events,
    platform_permission_users,
)
from config.api import Boolean, endpoint, page, payload, representation

from . import services
from .authorization import admin_memberships, member_organizations
from .models import Location, Organization, OrganizationMembership, StaffLocationAssignment


def organization_data(org):
    return representation(org, "public_id", "name", "slug", "status", "public_catalog_enabled")


def location_data(location):
    return representation(location, "public_id", "name", "code", "public_label", "is_active")


def admin_tenant(actor, organization_id):
    return Organization.objects.only("pk").get(
        Exists(admin_memberships(actor, OuterRef("pk"))), public_id=organization_id,
    )


def user_name():
    return s.CharField(max_length=150)


def active_user_pk(name):
    return get_user_model().objects.only("pk").get(username=name, is_active=True).pk


@endpoint("GET")
def csrf(request):
    return Response({"csrf_token": get_token(request)})


@endpoint("GET")
def organizations(request):
    return page(request, member_organizations(request.user), organization_data)


@endpoint("PUT")
def catalog_settings(request, organization_id):
    org = admin_tenant(request.user, organization_id)
    args = payload(request, enabled=Boolean())
    return Response(organization_data(services.set_public_catalog(actor=request.user, organization_id=org.pk, **args)))


@endpoint("GET", "POST")
def locations(request, organization_id):
    org = admin_tenant(request.user, organization_id)
    if request.method in ("GET", "HEAD"):
        return page(request, Location.objects.filter(organization=org), location_data)
    args = payload(request, code=s.SlugField(max_length=48), name=s.CharField(max_length=160),
                   public_label=s.CharField(max_length=160, allow_blank=True, default=""))
    result = services.create_location(actor=request.user, organization_id=org.pk, **args)
    return Response(location_data(result), status=201)


@endpoint("PUT")
def location_command(request, organization_id, location_id, operation):
    org = admin_tenant(request.user, organization_id)
    location = Location.objects.only("pk").get(public_id=location_id, organization=org)
    options = {"actor": request.user, "organization_id": org.pk, "location_id": location.pk}
    if operation == "details":
        args = payload(request, name=s.CharField(max_length=160), public_label=s.CharField(max_length=160, allow_blank=True))
        result = services.update_location(**options, **args)
    elif operation == "active":
        result = services.set_location_active(**options, **payload(request, is_active=Boolean()))
    else:
        raise Http404
    return Response(location_data(result))


def membership_data(row):
    return representation(row, "role", "is_active") | {"username": row.user.get_username()}


@endpoint("GET", "POST")
def memberships(request, organization_id):
    org = admin_tenant(request.user, organization_id)
    if request.method in ("GET", "HEAD"):
        return page(request, OrganizationMembership.objects.filter(organization=org).select_related("user"), membership_data)
    args = payload(request, username=user_name(), role=s.ChoiceField(choices=OrganizationMembership.Role))
    user_id = active_user_pk(args.pop("username"))
    result = services.create_membership(actor=request.user, organization_id=org.pk, user_id=user_id, **args)
    return Response(membership_data(result), status=201)


@endpoint("POST")
def membership_command(request, organization_id, operation):
    org = admin_tenant(request.user, organization_id)
    operations = {
        "role": (services.change_membership_role, {"role": s.ChoiceField(choices=OrganizationMembership.Role)}),
        "active": (services.set_membership_active, {"is_active": Boolean()}),
    }
    if operation not in operations:
        raise Http404
    command, fields = operations[operation]
    args = payload(request, username=user_name(), **fields)
    membership = OrganizationMembership.objects.only("pk").get(organization=org, user__username=args.pop("username"))
    return Response(membership_data(command(
        actor=request.user, organization_id=org.pk, membership_id=membership.pk, **args,
    )))


def assignment_data(row):
    return {
        "username": row.membership.user.get_username(), "location": row.location.public_id, "is_active": row.is_active,
    }


@endpoint("GET", "POST", "PUT")
def assignments(request, organization_id):
    org = admin_tenant(request.user, organization_id)
    scoped = StaffLocationAssignment.objects.filter(organization=org).select_related("location", "membership__user")
    if request.method in ("GET", "HEAD"):
        return page(request, scoped, assignment_data)
    args = payload(request, username=user_name(), location=s.UUIDField(), **(
        {"is_active": Boolean()} if request.method == "PUT" else {}
    ))
    context = {"actor": request.user, "organization_id": org.pk}
    location = Location.objects.only("pk").get(organization=org, public_id=args.pop("location"))
    membership = OrganizationMembership.objects.only("pk").get(organization=org, user__username=args.pop("username"))
    if request.method == "PUT":
        assignment = StaffLocationAssignment.objects.only("pk").get(organization=org, location=location, membership=membership)
        result = services.set_assignment_active(**context, assignment_id=assignment.pk, **args)
    else:
        result = services.create_assignment(**context, location_id=location.pk, membership_id=membership.pk)
    return Response(assignment_data(result), status=201 if request.method == "POST" else 200)


def audit_data(event):
    return representation(event, "action", "subject_type", "created_at")


@endpoint("GET")
def tenant_audit(request, organization_id):
    org = admin_tenant(request.user, organization_id)
    return page(request, organization_audit_events(request.user, org.pk), audit_data, order=("-created_at", "-pk"))


def require_platform_permission(actor, permission):
    if not platform_permission_users(actor, permission).exists():
        raise Http404


@endpoint("POST")
def provision(request):
    require_platform_permission(request.user, MANAGE_PLATFORM_ORGANIZATIONS)
    args = payload(request, name=s.CharField(max_length=160), slug=s.SlugField(max_length=80),
                   initial_admin=user_name())
    result = services.create_organization(
        actor=request.user, initial_admin_user_id=active_user_pk(args.pop("initial_admin")), **args,
    )
    return Response(organization_data(result), status=201)


@endpoint("POST")
def platform_organization_command(request, organization_id, operation):
    require_platform_permission(request.user, MANAGE_PLATFORM_ORGANIZATIONS)
    org = Organization.objects.only("pk").get(public_id=organization_id)
    context = {"actor": request.user, "organization_id": org.pk}
    if operation == "status":
        args = payload(request, status=s.ChoiceField(choices=Organization.Status))
        return Response(organization_data(services.change_organization_status(**context, **args)))
    if operation == "bootstrap-admin":
        args = payload(request, username=user_name())
        membership = services.bootstrap_organization_admin(**context, user_id=active_user_pk(args["username"]))
        return Response(membership_data(membership))
    raise Http404


@endpoint("GET")
def platform_audit(request, organization_id):
    require_platform_permission(request.user, VIEW_PLATFORM_AUDIT)
    org = Organization.objects.only("pk").get(public_id=organization_id)
    return page(request, platform_audit_events(request.user, org.pk), audit_data, order=("-created_at", "-pk"))


admin_urls = [
    path("catalog/", catalog_settings),
    path("locations/", locations),
    path("locations/<uuid:location_id>/<str:operation>/", location_command),
    path("memberships/", memberships),
    path("memberships/<str:operation>/", membership_command),
    path("assignments/", assignments),
    path("audit/", tenant_audit),
]

urlpatterns = [
    path("csrf/", csrf),
    path("organizations/", organizations),
    path("platform/organizations/", provision),
    path("platform/organizations/<uuid:organization_id>/audit/", platform_audit),
    path("platform/organizations/<uuid:organization_id>/<str:operation>/", platform_organization_command),
]
