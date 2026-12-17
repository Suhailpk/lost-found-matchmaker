from uuid import uuid4

from django.conf import settings
from django.core.exceptions import PermissionDenied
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


class VerificationRisk(models.TextChoices):
    ORDINARY = "ordinary", "Ordinary"
    ELEVATED = "elevated", "Elevated"


class VerificationDecision(models.TextChoices):
    EVIDENCE_REQUESTED = "evidence_requested", "Evidence requested"
    INDEPENDENT_VERIFIED = "independent_verified", "Independently verified"
    VERIFIED = "verified", "Verified"
    FAILED = "failed", "Failed"
    REVOKED = "revoked", "Revoked"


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
    primary_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="primary_claim_reviews",
    )
    verification_risk = models.CharField(max_length=16, choices=VerificationRisk, default=VerificationRisk.ORDINARY)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="approved_claims",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["id", "found_item", "organization"], name="claim_unique_item_org_key",
            ),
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
            models.CheckConstraint(
                condition=models.Q(verification_risk__in=VerificationRisk.values),
                name="claim_valid_verification_risk",
            ),
            models.CheckConstraint(
                condition=models.Q(primary_reviewer__isnull=True) | (
                    ~models.Q(primary_reviewer=models.F("claimant"))
                    & (models.Q(approved_by__isnull=True) | models.Q(approved_by=models.F("primary_reviewer")))
                ),
                name="claim_valid_primary_reviewer",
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
    deletion_requested_at = models.DateTimeField(null=True, blank=True, editable=False)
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


class VerificationLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied("Verification history is append-only.")

    def delete(self):
        raise PermissionDenied("Verification history is append-only.")


class VerificationLog(models.Model):
    Decision = VerificationDecision
    Risk = VerificationRisk

    claim = models.ForeignKey(Claim, on_delete=models.PROTECT, related_name="verification_logs", db_index=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="claim_verifications")
    decision = models.CharField(max_length=24, choices=VerificationDecision)
    risk_level = models.CharField(max_length=16, choices=VerificationRisk, default=VerificationRisk.ORDINARY)
    notes = models.TextField(max_length=4000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = VerificationLogQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(decision__in=VerificationDecision.values), name="verification_valid_decision",
            ),
            models.CheckConstraint(
                condition=models.Q(risk_level__in=VerificationRisk.values), name="verification_valid_risk",
            ),
            models.CheckConstraint(
                condition=~models.Q(decision=VerificationDecision.INDEPENDENT_VERIFIED)
                | models.Q(risk_level=VerificationRisk.ELEVATED),
                name="verification_independent_is_elevated",
            ),
        ]
        indexes = [
            models.Index(fields=["claim", "-created_at", "-id"], name="verification_claim_timeline"),
        ]

    def save(self, *, force_insert=False, force_update=False, using=None, update_fields=None):
        if not self._state.adding or force_update or update_fields is not None:
            raise PermissionDenied("Verification history is append-only.")
        return super().save(force_insert=True, using=using)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Verification history is append-only.")


class Handover(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    claim = models.ForeignKey(Claim, on_delete=models.PROTECT, related_name="handovers")
    found_item = models.ForeignKey("inventory.FoundItem", on_delete=models.PROTECT, related_name="handovers")
    location = models.ForeignKey("organizations.Location", on_delete=models.PROTECT)
    scheduled_for = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status, default=Status.SCHEDULED)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="completed_handovers",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    confirmation_reference = models.CharField(max_length=128, blank=True, default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["found_item"], condition=models.Q(status="scheduled"),
                name="handover_one_scheduled_per_item",
            ),
            models.UniqueConstraint(
                fields=["found_item"], condition=models.Q(status="completed"),
                name="handover_one_completed_per_item",
            ),
            models.UniqueConstraint(
                fields=["confirmation_reference"], condition=models.Q(status="completed"),
                name="handover_unique_confirmation_reference",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=["scheduled", "cancelled"], completed_by__isnull=True,
                        completed_at__isnull=True, confirmation_reference="",
                    )
                    | models.Q(
                        status="completed", completed_by__isnull=False, completed_at__isnull=False,
                        completed_at__gte=models.F("created_at"), confirmation_reference__regex=r"^[a-f0-9]{32}$",
                    )
                ),
                name="handover_valid_completion",
            ),
        ]
