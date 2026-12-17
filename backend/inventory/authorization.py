from django.contrib.auth import get_user_model
from django.db.models import Exists, F, Q

from organizations.authorization import authorized_locations
from organizations.models import Organization

from .models import FoundItem, FoundReport, ItemPrivateDetail, LostReport, LostReportLocation


def own_found_reports(user, organization_id):
    if not user.is_authenticated or user.pk is None:
        return FoundReport.objects.none()
    active_account = get_user_model().objects.filter(pk=user.pk, is_active=True)
    return FoundReport.objects.filter(Exists(active_account), organization_id=organization_id, reporter_id=user.pk)


def assigned_found_reports(user, organization_id):
    return FoundReport.objects.filter(
        organization_id=organization_id,
        intake_location_id__in=authorized_locations(user, organization_id).values("pk"),
    )


def assigned_found_items(user, organization_id):
    return FoundItem.objects.filter(
        organization_id=organization_id,
        custody_location_id__in=authorized_locations(user, organization_id).values("pk"),
    )


def public_found_items():
    return FoundItem.objects.filter(
        status=FoundItem.Status.LISTED,
        organization__status=Organization.Status.ACTIVE,
        organization__public_catalog_enabled=True,
        custody_location__is_active=True, category__is_active=True,
        publication_review__state="published",
        publication_review__custody_location=F("custody_location"),
        publication_review__location_label=F("custody_location__public_label"),
        publication_review__category=F("category"),
    ).filter(Q(publication_review__sensitive=True) | Q(category__publication_admin_required=False))


def assigned_private_details(user, organization_id):
    return ItemPrivateDetail.objects.filter(
        found_item_id__in=assigned_found_items(user, organization_id).values("pk"),
    )


def own_lost_reports(user):
    if not user.is_authenticated or user.pk is None:
        return LostReport.objects.none()
    active_account = get_user_model().objects.filter(pk=user.pk, is_active=True)
    return LostReport.objects.filter(Exists(active_account), owner_id=user.pk)


def own_lost_report_locations(user):
    return LostReportLocation.objects.filter(lost_report__in=own_lost_reports(user))
