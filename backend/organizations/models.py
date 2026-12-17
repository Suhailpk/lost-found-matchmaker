from uuid import uuid4

from django.conf import settings
from django.db import models


class Organization(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=80, unique=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    public_catalog_enabled = models.BooleanField(default=False)
    evidence_retention_days = models.PositiveSmallIntegerField(null=True, blank=True)
    found_photo_retention_days = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(evidence_retention_days__isnull=True) | models.Q(evidence_retention_days__range=(1, 30)),
                name="org_evidence_retention_range",
            ),
            models.CheckConstraint(
                condition=models.Q(found_photo_retention_days__isnull=True)
                | models.Q(found_photo_retention_days__range=(1, 90)),
                name="org_found_photo_retention_range",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "active", "suspended", "archived"]),
                name="org_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(slug__regex=r"^[a-z0-9_-]+$"),
                name="org_canonical_slug",
            ),
        ]

    def __str__(self):
        return self.name


class Location(models.Model):
    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="locations",
    )
    code = models.SlugField(max_length=48)
    name = models.CharField(max_length=160)
    public_label = models.CharField(max_length=160, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"], name="location_unique_org_code",
            ),
            # PostgreSQL needs a unique key on the exact columns referenced by the composite FK.
            models.UniqueConstraint(
                fields=["id", "organization"], name="location_unique_id_org",
            ),
            models.CheckConstraint(
                condition=models.Q(code__regex=r"^[a-z0-9_-]+$"),
                name="location_canonical_code",
            ),
        ]

    def __str__(self):
        return self.name


class OrganizationMembership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "org_admin", "Organization Admin"
        STAFF = "staff", "Organization Staff"

    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="organization_memberships",
    )
    role = models.CharField(max_length=16, choices=Role)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"], name="membership_unique_org_user",
            ),
            models.UniqueConstraint(
                fields=["id", "organization"], name="membership_unique_id_org",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=["org_admin", "staff"]), name="membership_valid_role",
            ),
        ]


class StaffLocationAssignment(models.Model):
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="staff_location_assignments",
    )
    membership = models.ForeignKey(
        OrganizationMembership, on_delete=models.PROTECT, related_name="location_assignments",
    )
    location = models.ForeignKey(
        Location, on_delete=models.PROTECT, related_name="staff_assignments",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "location"], name="assignment_unique_membership_location",
            ),
        ]
        indexes = [
            models.Index(
                fields=["location"], condition=models.Q(is_active=True), name="assignment_active_location",
            ),
        ]
