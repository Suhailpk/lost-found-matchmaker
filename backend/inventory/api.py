from django.db.models import Exists, OuterRef, Prefetch, Q
from django.urls import path, reverse
from rest_framework import serializers as s
from rest_framework.response import Response

from config.api import endpoint, page, payload, representation
from organizations.authorization import authorized_locations, member_organizations
from organizations.models import Location, Organization

from . import authorization as scope, image_access, image_services, lost_reports, services
from .models import Category, FoundReport, ItemImage, LostReportLocation


def descriptions():
    return {
        field: s.CharField(max_length=4000, allow_blank=True, default="")
        for field in ("description_en", "description_ml")
    }


def active_intake():
    return Location.objects.filter(is_active=True, organization__status=Organization.Status.ACTIVE)


def category_pk(public_id):
    return Category.objects.only("pk").get(is_active=True, public_id=public_id).pk


def public_location(location):
    return {
        "public_id": location.public_id, "label": location.public_label, "organization": location.organization.name,
    }


def report_data(report):
    return representation(report, "public_id", "status", "description_en", "description_ml", "created_at") | {
        "category": report.category.public_id,
    }


def lost_data(report):
    links = getattr(report, "selected_links", None)
    if links is None:
        links = report.location_links.select_related("location")
    return report_data(report) | representation(report, "lost_from", "lost_until") | {
        "locations": [
            {"public_id": link.location.public_id, "location_hint": link.location_hint}
            for link in links
        ],
    }


def found_report_data(report):
    return report_data(report) | representation(report, "found_on", "found_location_hint", "rejection_reason") | {
        "intake_location": report.intake_location.public_id,
        "found_location": report.found_location.public_id if report.found_location_id else None,
    }


def staff_item_data(item):
    return report_data(item) | representation(item, "found_on", "found_location_hint", "received_at") | {
        "custody_location": item.custody_location.public_id,
        "found_location": item.found_location.public_id if item.found_location_id else None,
    }


def public_item_data(item):
    return representation(item, "public_id") | representation(
        item.publication_review, "description_en", "description_ml",
    ) | {
        "category": representation(item.category, "public_id", "name_en", "name_ml"),
        "location": {"label": item.publication_review.location_label},
        "previews": [
            reverse("public-item-image", args=[item.publication_review.revision, image.public_id]) for image in item.approved_previews
        ],
    }


@endpoint("GET", public=True)
def categories(request):
    return page(request, Category.objects.filter(is_active=True), lambda row: representation(
        row, "public_id", "name_en", "name_ml",
    ))


@endpoint("GET")
def lost_locations(request):
    return page(request, lost_reports.eligible_lost_report_locations().select_related("organization"), public_location)


@endpoint("GET")
def intake_locations(request):
    return page(request, active_intake().select_related("organization"), lambda location: public_location(location) | {
        "organization_public_id": location.organization.public_id,
    })


def public_items():
    return scope.public_found_items().select_related("category", "publication_review").prefetch_related(
        Prefetch("images", queryset=image_access.public_images().only("public_id", "found_item", "position")
                 .order_by("position", "pk"), to_attr="approved_previews"),
    )


@endpoint("GET", public=True)
def catalog(request, item_id=None):
    items = public_items()
    if item_id is not None:
        return Response(public_item_data(items.get(public_id=item_id)))
    return page(request, items, public_item_data)


def discovery_fields():
    return {
        "found_location": s.UUIDField(required=False, allow_null=True),
        "found_location_hint": s.CharField(max_length=240, allow_blank=True, default=""),
        "found_on": s.DateField(required=False, allow_null=True),
    }


def discovery(args, sites):
    location = args.pop("found_location", None)
    return args | {"found_location_id": sites.only("pk").get(public_id=location).pk if location else None}


@endpoint("GET", "POST")
def owner_found_reports(request, organization_id):
    existing_reports = scope.own_found_reports(request.user, OuterRef("pk"))
    organization = Organization.objects.only("pk").get(
        Q(Exists(active_intake().filter(organization_id=OuterRef("pk")))) | Q(Exists(existing_reports)),
        public_id=organization_id,
    )
    reports = scope.own_found_reports(request.user, organization.pk).select_related(
        "category", "intake_location", "found_location",
    )
    if request.method in ("GET", "HEAD"):
        return page(request, reports, found_report_data)
    args = payload(
        request, intake_location=s.UUIDField(), category=s.UUIDField(), **descriptions(), **discovery_fields(),
    )
    locations = active_intake().filter(organization=organization)
    intake = locations.only("pk").get(public_id=args.pop("intake_location"))
    category = category_pk(args.pop("category"))
    result = services.submit_found_report(
        reporter=request.user, organization_id=organization.pk, intake_location_id=intake.pk,
        category_id=category, **discovery(args, locations),
    )
    return Response(found_report_data(result), status=201)


def lost_fields(*, creating=False):
    return {
        "category": s.UUIDField(required=creating), "lost_from": s.DateField(required=False, allow_null=True),
        "lost_until": s.DateField(required=False, allow_null=True), **descriptions(),
    }


@endpoint("GET", "POST")
def owner_lost_reports(request):
    reports = scope.own_lost_reports(request.user).select_related("category").prefetch_related(
        Prefetch("location_links", queryset=LostReportLocation.objects.select_related("location"), to_attr="selected_links"),
    )
    if request.method in ("GET", "HEAD"):
        return page(request, reports, lost_data)
    args = payload(request, **lost_fields(creating=True))
    report = lost_reports.create_lost_report(
        actor=request.user, category_id=category_pk(args.pop("category")), **args,
    )
    return Response(lost_data(report), status=201)


@endpoint("GET", "PUT")
def owner_lost_report(request, report_id):
    report = scope.own_lost_reports(request.user).select_related("category").get(public_id=report_id)
    if request.method == "PUT":
        args = payload(request, **lost_fields())
        category = args.pop("category", None)
        report = lost_reports.update_lost_report(
            actor=request.user, report_id=report.pk, category_id=category_pk(category) if category else None, **args,
        )
    return Response(lost_data(report))


@endpoint("POST")
def owner_lost_state(request, report_id):
    commands = {
        "open": lost_reports.open_lost_report,
        "withdraw": lost_reports.withdraw_lost_report,
        "resolve": lost_reports.resolve_lost_report,
    }
    action = payload(request, action=s.ChoiceField(choices=commands))["action"]
    report = scope.own_lost_reports(request.user).only("pk").get(public_id=report_id)
    return Response(lost_data(commands[action](actor=request.user, report_id=report.pk)))


@endpoint("PUT", "DELETE")
def owner_lost_location(request, report_id, location_id):
    report = scope.own_lost_reports(request.user).only("pk").get(public_id=report_id)
    if request.method == "PUT":
        location = lost_reports.eligible_lost_report_locations().only("pk").get(public_id=location_id)
        args = payload(request, location_hint=s.CharField(max_length=240, default="", allow_blank=True))
        lost_reports.select_lost_report_location(
            actor=request.user, report_id=report.pk, location_id=location.pk, **args,
        )
    else:
        payload(request)
        link = report.location_links.only("location_id").get(location__public_id=location_id)
        lost_reports.remove_lost_report_location(actor=request.user, report_id=report.pk, location_id=link.location_id)
    return Response(status=204)


def image_data(image):
    return representation(image, "public_id", "position", "visibility")


@endpoint("GET", "POST", multipart=True)
def owner_lost_images(request, report_id):
    report = scope.own_lost_reports(request.user).only("pk").get(public_id=report_id)
    if request.method in ("GET", "HEAD"):
        return page(request, image_access.owner_images(request.user).filter(lost_report=report),
                    lambda image: image_data(image) | {"original": reverse("lost-image-original", args=[image.public_id])})
    args = payload(request, source=s.FileField(), position=s.IntegerField(required=False, min_value=0, max_value=2147483647))
    image = image_services.add_lost_image(actor=request.user, report_id=report.pk, **args)
    return Response(image_data(image), status=201)


@endpoint("DELETE")
def owner_lost_image(request, report_id, image_id):
    payload(request)
    image = image_access.owner_images(request.user, include_pending=True).only("pk").get(
        public_id=image_id, lost_report__public_id=report_id,
    )
    image_services.request_lost_image_deletion(actor=request.user, image_id=image.pk)
    return Response(status=204)


def staff_context(request, organization_id):
    organization = member_organizations(request.user).only("pk").get(public_id=organization_id)
    return organization, authorized_locations(request.user, organization.pk)


@endpoint("GET")
def staff_locations(request, organization_id):
    _, sites = staff_context(request, organization_id)
    return page(request, sites, lambda row: representation(row, "public_id", "name", "code", "public_label"))


@endpoint("GET")
def staff_reports(request, organization_id):
    org, _ = staff_context(request, organization_id)
    return page(request, scope.assigned_found_reports(request.user, org.pk).select_related(
        "category", "intake_location", "found_location",
    ), found_report_data)


@endpoint("POST")
def staff_report_decision(request, organization_id, report_id):
    org, _ = staff_context(request, organization_id)
    report = scope.assigned_found_reports(request.user, org.pk).only("pk").get(public_id=report_id)
    action = request.data.get("action") if isinstance(request.data, dict) else None
    if action == "accept":
        args = payload(
            request, action=s.ChoiceField(choices=["accept"]), received_at=s.DateTimeField(),
            category=s.UUIDField(required=False), **descriptions(),
        )
        args.pop("action")
        category = args.pop("category", None)
        item = services.accept_found_report(
            actor=request.user, organization_id=org.pk, report_id=report.pk,
            category_id=category_pk(category) if category else None, **args,
        )
        return Response(staff_item_data(item))
    args = payload(
        request, action=s.ChoiceField(choices=["reject"]), reason=s.ChoiceField(choices=FoundReport.RejectionReason),
    )
    report = services.reject_found_report(
        actor=request.user, organization_id=org.pk, report_id=report.pk, reason=args["reason"],
    )
    return Response(found_report_data(report))


@endpoint("GET", "POST")
def staff_items(request, organization_id):
    org, sites = staff_context(request, organization_id)
    if request.method in ("GET", "HEAD"):
        return page(request, scope.assigned_found_items(request.user, org.pk).select_related(
            "category", "custody_location", "found_location",
        ), staff_item_data)
    args = payload(
        request, custody_location=s.UUIDField(), category=s.UUIDField(), received_at=s.DateTimeField(),
        **descriptions(), **discovery_fields(),
    )
    custody = sites.only("pk").get(public_id=args.pop("custody_location"))
    category = category_pk(args.pop("category"))
    item = services.receive_found_item(
        actor=request.user, organization_id=org.pk, custody_location_id=custody.pk,
        category_id=category, **discovery(args, active_intake().filter(organization=org)),
    )
    return Response(staff_item_data(item), status=201)


@endpoint("GET")
def staff_item(request, organization_id, item_id):
    org, _ = staff_context(request, organization_id)
    item = scope.assigned_found_items(request.user, org.pk).select_related(
        "category", "custody_location", "found_location",
    ).get(public_id=item_id)
    return Response(staff_item_data(item))


@endpoint("POST")
def staff_transfer(request, organization_id, item_id):
    org, sites = staff_context(request, organization_id)
    item = scope.assigned_found_items(request.user, org.pk).only("pk").get(public_id=item_id)
    args = payload(request, destination=s.UUIDField())
    destination = sites.only("pk").get(public_id=args["destination"])
    result = services.transfer_custody(
        actor=request.user, organization_id=org.pk, item_id=item.pk, destination_location_id=destination.pk,
    )
    return Response(staff_item_data(result))


@endpoint("GET", "PUT")
def staff_private_details(request, organization_id, item_id):
    org, _ = staff_context(request, organization_id)
    item = scope.assigned_found_items(request.user, org.pk).only("pk").get(public_id=item_id)
    if request.method == "PUT":
        args = payload(
            request, serial_number=s.CharField(max_length=128, allow_blank=True),
            verification_notes=s.CharField(max_length=4000, allow_blank=True),
        )
        detail = services.set_item_private_detail(
            actor=request.user, organization_id=org.pk, item_id=item.pk, **args,
        )
    else:
        detail = scope.assigned_private_details(request.user, org.pk).get(found_item=item)
    return Response(representation(detail, "serial_number", "verification_notes"))


@endpoint("GET", "POST", multipart=True)
def staff_item_images(request, organization_id, item_id):
    org, _ = staff_context(request, organization_id)
    item = scope.assigned_found_items(request.user, org.pk).only("pk").get(public_id=item_id)
    if request.method in ("GET", "HEAD"):
        def project(image):
            details = image_data(image) | {
                "original": reverse("found-image-file", args=[organization_id, image.public_id, "original"]),
            }
            if image.public_derivative:
                details["preview"] = reverse("found-image-file", args=[organization_id, image.public_id, "preview"])
            return details
        return page(request, image_access.staff_images(request.user, org.pk).filter(found_item=item), project)
    args = payload(request, source=s.FileField(), position=s.IntegerField(required=False, min_value=0, max_value=2147483647))
    return Response(image_data(image_services.add_found_image(
        actor=request.user, organization_id=org.pk, item_id=item.pk, **args,
    )), status=201)


@endpoint("POST")
def staff_image_command(request, organization_id, image_id, operation):
    commands = {
        "prepare": image_services.prepare_found_image_preview,
        "approve": image_services.approve_found_image,
        "revoke": image_services.revoke_found_image,
        "delete": image_services.request_found_image_deletion,
    }
    if operation not in commands:
        raise ItemImage.DoesNotExist
    org, _ = staff_context(request, organization_id)
    image = image_access.staff_images(request.user, org.pk, include_pending=operation == "delete").only("pk").get(
        public_id=image_id,
    )
    args = payload(request, **({"preview_token": s.UUIDField()} if operation == "approve" else {}))
    commands[operation](actor=request.user, organization_id=org.pk, image_id=image.pk, **args)
    return Response(status=204)


staff_urls = [
    path("assigned-locations/", staff_locations),
    path("found-reports/", staff_reports),
    path("found-reports/<uuid:report_id>/decision/", staff_report_decision),
    path("items/", staff_items),
    path("items/<uuid:item_id>/", staff_item),
    path("items/<uuid:item_id>/transfer/", staff_transfer),
    path("items/<uuid:item_id>/private-details/", staff_private_details),
    path("items/<uuid:item_id>/images/", staff_item_images),
    path("images/<uuid:image_id>/<str:operation>/", staff_image_command),
]

urlpatterns = [
    path("categories/", categories),
    path("catalog/", catalog),
    path("catalog/<uuid:item_id>/", catalog),
    path("locations/intake/", intake_locations),
    path("locations/lost/", lost_locations),
    path("owner/organizations/<uuid:organization_id>/found-reports/", owner_found_reports),
    path("owner/lost-reports/", owner_lost_reports),
    path("owner/lost-reports/<uuid:report_id>/", owner_lost_report),
    path("owner/lost-reports/<uuid:report_id>/state/", owner_lost_state),
    path("owner/lost-reports/<uuid:report_id>/locations/<uuid:location_id>/", owner_lost_location),
    path("owner/lost-reports/<uuid:report_id>/images/", owner_lost_images),
    path("owner/lost-reports/<uuid:report_id>/images/<uuid:image_id>/", owner_lost_image),
]
