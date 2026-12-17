from uuid import uuid4

from django.conf import settings
from django.db import models


class DisputeHold(models.Model):
    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    found_item = models.ForeignKey(
        "inventory.FoundItem", on_delete=models.PROTECT, null=True, blank=True, related_name="dispute_holds",
    )
    lost_report = models.ForeignKey(
        "inventory.LostReport", on_delete=models.PROTECT, null=True, blank=True, related_name="dispute_holds",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(found_item__isnull=False, lost_report__isnull=True)
                | models.Q(found_item__isnull=True, lost_report__isnull=False),
                name="dispute_hold_one_subject",
            ),
            models.CheckConstraint(
                condition=models.Q(released_at__isnull=True, released_by__isnull=True)
                | models.Q(released_at__gte=models.F("created_at"), released_at__isnull=False, released_by__isnull=False),
                name="dispute_hold_valid_release",
            ),
        ]
