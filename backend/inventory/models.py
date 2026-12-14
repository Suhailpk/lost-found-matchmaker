from uuid import uuid4

from django.conf import settings
from django.db import models


_HAS_DESCRIPTION = (
    models.Q(description_en__regex=r"[^[:space:]]")
    | models.Q(description_ml__regex=r"[^[:space:]]")
)
_HAS_DISCOVERY_PLACE = (
    models.Q(found_location__isnull=False)
    | models.Q(found_location_hint__regex=r"[^[:space:]]")
)


class Category(models.Model):
    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    code = models.SlugField(max_length=48, unique=True)
    name_en = models.CharField(max_length=100)
    name_ml = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(code__regex=r"^[a-z0-9_-]+$"), name="category_code_canonical"),
            models.CheckConstraint(condition=models.Q(name_en__regex=r"[^[:space:]]"), name="category_name_nonblank"),
        ]

    def __str__(self):
        return self.name_en


class FoundReport(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    class RejectionReason(models.TextChoices):
        DUPLICATE = "duplicate", "Duplicate"
        INELIGIBLE = "ineligible", "Ineligible"
        DROP_OFF_FAILED = "drop_off_failed", "Drop-off failed"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, db_index=False)
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="found_reports")
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    intake_location = models.ForeignKey(
        "organizations.Location", on_delete=models.PROTECT, related_name="found_report_intake",
    )
    found_location = models.ForeignKey(
        "organizations.Location", on_delete=models.PROTECT, null=True, blank=True,
        related_name="found_reports_discovered",
    )
    found_location_hint = models.CharField(max_length=240, blank=True, default="")
    found_on = models.DateField(null=True, blank=True)
    description_en = models.TextField(blank=True, default="")
    description_ml = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_found_reports",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=32, choices=RejectionReason, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["id", "organization", "reviewed_by", "received_at"], name="found_report_unique_receipt",
            ),
            models.CheckConstraint(condition=_HAS_DESCRIPTION, name="found_report_has_description"),
            models.CheckConstraint(condition=_HAS_DISCOVERY_PLACE, name="found_report_has_discovery_place"),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="pending", reviewed_by__isnull=True, reviewed_at__isnull=True,
                        received_at__isnull=True, rejection_reason="",
                    )
                    | (
                        models.Q(
                            status="accepted", reviewed_by__isnull=False, reviewed_at__isnull=False,
                            received_at__isnull=False, rejection_reason="", reviewed_at__gte=models.F("created_at"),
                            received_at__lte=models.F("reviewed_at"),
                        )
                        & ~models.Q(reviewed_by=models.F("reporter"))
                    )
                    | models.Q(
                        status="rejected", reviewed_by__isnull=False, reviewed_at__isnull=False,
                        reviewed_at__gte=models.F("created_at"), received_at__isnull=True,
                        rejection_reason__in=["duplicate", "ineligible", "drop_off_failed"],
                    )
                ),
                name="found_report_valid_decision",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "intake_location", "status", "-created_at"], name="found_report_intake_queue",
            ),
        ]


class FoundItem(models.Model):
    class Status(models.TextChoices):
        HELD = "held", "Held"
        LISTED = "listed", "Listed"
        RESERVED = "reserved", "Reserved"
        RETURNED = "returned", "Returned"
        RETIRED = "retired", "Retired"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, db_index=False)
    source_report = models.OneToOneField(
        FoundReport, on_delete=models.PROTECT, null=True, blank=True, related_name="found_item",
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    found_location = models.ForeignKey(
        "organizations.Location", on_delete=models.PROTECT, null=True, blank=True,
        related_name="found_items_discovered",
    )
    found_location_hint = models.CharField(max_length=240, blank=True, default="")
    found_on = models.DateField(null=True, blank=True)
    custody_location = models.ForeignKey(
        "organizations.Location", on_delete=models.PROTECT, related_name="found_items_in_custody",
    )
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_found_items")
    received_at = models.DateTimeField()
    description_en = models.TextField(blank=True, default="")
    description_ml = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status, default=Status.HELD)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["id", "organization"], name="found_item_unique_id_org"),
            models.CheckConstraint(condition=_HAS_DESCRIPTION, name="found_item_has_description"),
            models.CheckConstraint(condition=_HAS_DISCOVERY_PLACE, name="found_item_has_discovery_place"),
            models.CheckConstraint(
                condition=models.Q(status__in=["held", "listed", "reserved", "returned", "retired"]),
                name="found_item_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(received_at__lte=models.F("created_at")), name="found_item_receipt_before_creation",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "custody_location", "status", "-created_at"], name="found_item_custody_queue",
            ),
        ]


class ItemPrivateDetail(models.Model):
    found_item = models.OneToOneField(FoundItem, on_delete=models.PROTECT, related_name="private_detail")
    serial_number = models.CharField(max_length=128, blank=True, default="")
    verification_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class LostReport(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        WITHDRAWN = "withdrawn", "Withdrawn"
        EXPIRED = "expired", "Expired"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lost_reports", db_index=False,
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    description_en = models.TextField(blank=True, default="")
    description_ml = models.TextField(blank=True, default="")
    lost_from = models.DateField(null=True, blank=True)
    lost_until = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.DRAFT)
    locations = models.ManyToManyField("organizations.Location", through="LostReportLocation", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=_HAS_DESCRIPTION, name="lost_report_has_description"),
            models.CheckConstraint(
                condition=models.Q(lost_from__isnull=True) | models.Q(lost_until__isnull=True)
                | models.Q(lost_from__lte=models.F("lost_until")),
                name="lost_report_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "open", "resolved", "withdrawn", "expired"]),
                name="lost_report_valid_status",
            ),
        ]
        indexes = [
            models.Index(fields=["owner", "status", "-created_at"], name="lost_report_owner_status"),
        ]


class LostReportLocation(models.Model):
    lost_report = models.ForeignKey(
        LostReport, on_delete=models.PROTECT, related_name="location_links", db_index=False,
    )
    location = models.ForeignKey("organizations.Location", on_delete=models.PROTECT, db_index=False)
    location_hint = models.CharField(max_length=240, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lost_report", "location"], name="lost_report_location_unique_pair"),
        ]
        indexes = [
            models.Index(fields=["location", "lost_report"], name="lost_report_location_reverse"),
        ]
