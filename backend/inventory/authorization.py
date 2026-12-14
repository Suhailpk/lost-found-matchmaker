from django.contrib.auth import get_user_model
from django.db.models import Exists

from organizations.authorization import authorized_locations

from .models import FoundItem, FoundReport, ItemPrivateDetail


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


def assigned_private_details(user, organization_id):
    return ItemPrivateDetail.objects.filter(
        found_item_id__in=assigned_found_items(user, organization_id).values("pk"),
    )
