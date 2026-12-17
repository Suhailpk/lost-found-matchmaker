from datetime import datetime
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from audit.events import Action
from audit.services import record_event
from inventory.models import FoundItem, LostReport

from .authorization import _assigned_claims, claimant_claims
from .models import CLAIM_EVIDENCE_STATUSES, Claim, Handover, VerificationDecision, VerificationRisk
from .verification import (
    _cancel_scheduled_pickup,
    _lock_review,
    _require_current_independent_proof,
    _require_evidence,
    _revoke_locked_approval,
)


def _require_reserved_claim(claim, item):
    if claim.status != Claim.Status.APPROVED or item.status != FoundItem.Status.RESERVED:
        raise ValidationError("A pickup requires an approved claim and its reserved item.")


def _lock_attempt(actor, organization_id, handover_id, *, completing=False):
    scope = Handover.objects.filter(organization_id=organization_id, claim__in=_assigned_claims(actor, organization_id))
    claim_id = scope.values_list("claim_id", flat=True).get(pk=handover_id)
    claim, item, memberships = _lock_review(
        actor, organization_id, claim_id, check_independent=completing, lock_competitors=completing,
    )
    attempt = scope.select_for_update(no_key=True).get(pk=handover_id, claim=claim, found_item=item)
    return attempt, claim, item, memberships


@transaction.atomic
def schedule_handover(*, actor, organization_id, claim_id, scheduled_for=None):
    claim, item, _ = _lock_review(actor, organization_id, claim_id)
    _require_reserved_claim(claim, item)
    now = timezone.now()
    if scheduled_for is None:
        scheduled_for = now
    elif not isinstance(scheduled_for, datetime) or timezone.is_naive(scheduled_for) or scheduled_for < now:
        raise ValidationError({"scheduled_for": "Choose a timezone-aware future pickup or immediate pickup."})
    if item.handovers.filter(status=Handover.Status.SCHEDULED).exists():
        raise ValidationError("This item already has a scheduled pickup.")

    attempt = Handover.objects.create(
        organization_id=organization_id, claim=claim, found_item=item,
        location_id=item.custody_location_id, scheduled_for=scheduled_for,
    )
    record_event(organization_id=organization_id, actor=actor, action=Action.HANDOVER_SCHEDULED, subject=attempt)
    return attempt


@transaction.atomic
def cancel_handover(*, actor, organization_id, handover_id, clear_approval=False, notes=""):
    if type(clear_approval) is not bool:
        raise ValidationError("Choose whether cancellation should also clear approval.")
    attempt, claim, item, _ = _lock_attempt(actor, organization_id, handover_id)
    if attempt.status == Handover.Status.CANCELLED:
        if clear_approval and claim.status == Claim.Status.APPROVED:
            raise ValidationError("This pickup is already cancelled. Use claim revocation to clear the current approval.")
        return attempt
    if attempt.status != Handover.Status.SCHEDULED:
        raise ValidationError("Only a scheduled pickup can be cancelled.")
    _require_reserved_claim(claim, item)
    if clear_approval:
        _revoke_locked_approval(actor, claim, item, notes)
        attempt.refresh_from_db()
        return attempt
    return _cancel_scheduled_pickup(actor, claim)


def _require_release_verification(claim, item, memberships, observed_risk):
    if observed_risk not in VerificationRisk.values:
        raise ValidationError("Record the observed release risk before handing over the item.")
    if observed_risk == VerificationRisk.ELEVATED and claim.verification_risk != VerificationRisk.ELEVATED:
        raise ValidationError("Record the elevated risk and obtain independent verification before release.")

    decision = claim.verification_logs.filter(
        decision__in=(VerificationDecision.VERIFIED, VerificationDecision.REVOKED),
    ).order_by("-pk").first()
    if decision is None or decision.decision != VerificationDecision.VERIFIED or decision.actor_id != claim.approved_by_id:
        raise ValidationError("Release requires a current verified approval.")
    _require_evidence(claim)
    if claim.evidence.filter(created_at__gte=decision.created_at).exists():
        raise ValidationError("The claim's evidence changed after approval. Cancel the approval and review the new evidence.")
    if claim.verification_risk == VerificationRisk.ELEVATED:
        _require_current_independent_proof(claim, item, memberships)


@transaction.atomic
def complete_handover(
    *, actor, organization_id, handover_id, confirmed_recipient_id, acknowledged,
    observed_risk, resolve_linked_report=False,
):
    attempt, claim, item, memberships = _lock_attempt(actor, organization_id, handover_id, completing=True)
    if attempt.status == Handover.Status.COMPLETED:
        return attempt
    if attempt.status != Handover.Status.SCHEDULED:
        raise ValidationError("Only a scheduled pickup can release an item.")
    _require_reserved_claim(claim, item)
    if attempt.location_id != item.custody_location_id:
        raise ValidationError("The pickup is at a stale custody location. Cancel it and schedule at the current site.")
    if type(confirmed_recipient_id) is not int or confirmed_recipient_id != claim.claimant_id or acknowledged is not True:
        raise ValidationError("Confirm the approved claimant's identity and acknowledgement before release.")
    if type(resolve_linked_report) is not bool:
        raise ValidationError("Choose whether to resolve the linked lost report.")
    _require_release_verification(claim, item, memberships, observed_risk)

    linked_report = None
    if resolve_linked_report and claim.lost_report_id is not None:
        linked_report = LostReport.objects.select_for_update(no_key=True).filter(
            pk=claim.lost_report_id, owner_id=claim.claimant_id, status=LostReport.Status.OPEN,
        ).first()

    now = timezone.now()
    attempt.status = Handover.Status.COMPLETED
    attempt.completed_by = actor
    attempt.completed_at = now
    attempt.confirmation_reference = uuid4().hex
    attempt.save(update_fields=["status", "completed_by", "completed_at", "confirmation_reference", "updated_at"])
    claim.status = Claim.Status.FULFILLED
    claim.save(update_fields=["status", "updated_at"])
    item.claims.filter(status__in=CLAIM_EVIDENCE_STATUSES).update(status=Claim.Status.EXPIRED, updated_at=now)
    item.status = FoundItem.Status.RETURNED
    item.save(update_fields=["status", "updated_at"])
    if linked_report is not None:
        linked_report.status = LostReport.Status.RESOLVED
        linked_report.save(update_fields=["status", "updated_at"])

    metadata = {"found_item_id": item.pk}
    if item.source_report_id is not None:
        metadata.update(source_report_id=item.source_report_id, finder_id=item.source_report.reporter_id)
    record_event(
        organization_id=organization_id, actor=actor, action=Action.HANDOVER_COMPLETED, subject=attempt,
        metadata=metadata,
    )
    return attempt


def _pickup_details(attempts):
    return attempts.values(
        "id", "public_id", "claim_id", "found_item_id", "location_id", "scheduled_for", "status", "completed_at",
    ).order_by("scheduled_for", "pk")


def assigned_handovers(actor, organization_id):
    return _pickup_details(
        Handover.objects.filter(organization_id=organization_id, claim__in=_assigned_claims(actor, organization_id)),
    )


def claimant_handovers(actor):
    return _pickup_details(Handover.objects.filter(claim__in=claimant_claims(actor)))
