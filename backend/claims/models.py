from uuid import uuid4

from django.conf import settings
from django.db import models

from .evidence_storage import StoredEvidenceField, private_evidence_storage


class ClaimStatus(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"
    EXPIRED = "expired", "Expired"
    CANCELLED = "cancelled", "Cancelled"
    FULFILLED = "fulfilled", "Fulfilled"


CLAIM_ACTIVE_STATUSES = (ClaimStatus.SUBMITTED, ClaimStatus.UNDER_REVIEW, ClaimStatus.APPROVED)
CLAIM_EVIDENCE_STATUSES = (ClaimStatus.SUBMITTED, ClaimStatus.UNDER_REVIEW)
UNIQUE_ACTIVE_CLAIM = "claim_one_active_per_claimant_item"

_NO_APPROVAL = models.Q(approved_by__isnull=True, approved_at__isnull=True)
_RECORDED_APPROVAL = models.Q(
    approved_by__isnull=False, approved_at__isnull=False, approved_at__gte=models.F("created_at"),
) & ~models.Q(approved_by=models.F("claimant"))


class Claim(models.Model):
    Status = ClaimStatus

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    found_item = models.ForeignKey("inventory.FoundItem", on_delete=models.PROTECT, related_name="claims", db_index=False)
    claimant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ownership_claims", db_index=False,
    )
    lost_report = models.ForeignKey(
        "inventory.LostReport", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    status = models.CharField(max_length=16, choices=ClaimStatus, default=ClaimStatus.SUBMITTED)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="approved_claims",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=ClaimStatus.values), name="claim_valid_status"),
            models.UniqueConstraint(
                fields=["found_item", "claimant"], condition=models.Q(status__in=CLAIM_ACTIVE_STATUSES),
                name=UNIQUE_ACTIVE_CLAIM,
            ),
            models.UniqueConstraint(
                fields=["found_item"], condition=models.Q(status=ClaimStatus.APPROVED),
                name="claim_one_approved_per_item",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=ClaimStatus.CANCELLED) & (_NO_APPROVAL | _RECORDED_APPROVAL)
                    | models.Q(status__in=[ClaimStatus.APPROVED, ClaimStatus.FULFILLED]) & _RECORDED_APPROVAL
                    | ~models.Q(status__in=[ClaimStatus.CANCELLED, ClaimStatus.APPROVED, ClaimStatus.FULFILLED])
                    & _NO_APPROVAL
                ),
                name="claim_valid_approval",
            ),
        ]
        indexes = [
            models.Index(fields=["found_item", "status", "-created_at"], name="claim_item_status_queue"),
            models.Index(fields=["claimant", "-created_at"], name="claim_claimant_timeline"),
        ]


class ClaimEvidence(models.Model):
    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    claim = models.ForeignKey(Claim, on_delete=models.PROTECT, related_name="evidence")
    statement = models.TextField(blank=True, default="")
    attachment = StoredEvidenceField(max_length=255, blank=True, default="", storage=private_evidence_storage)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(statement__regex=r"[^[:space:]]") | ~models.Q(attachment=""),
                name="claim_evidence_has_content",
            ),
            models.CheckConstraint(
                condition=models.Q(attachment="") | models.Q(attachment__regex=r"^evidence/[0-9a-f]{32}\.(jpg|png)$"),
                name="claim_evidence_valid_key",
            ),
            models.UniqueConstraint(
                fields=["attachment"], condition=~models.Q(attachment=""), name="claim_evidence_unique_attachment",
            ),
        ]
