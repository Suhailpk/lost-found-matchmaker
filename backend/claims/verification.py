from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from audit.events import Action
from audit.services import record_event
from inventory.authorization import assigned_found_items
from inventory.models import FoundItem
from inventory.services import _lock_assigned_locations
from organizations.authorization import has_active_membership, lock_organization_for_child_write
from organizations.models import OrganizationMembership

from .authorization import _assigned_claims, claimant_claims
from .models import CLAIM_ACTIVE_STATUSES, Claim, Handover, VerificationDecision, VerificationLog, VerificationRisk


def _latest_independent_proof(claim_id):
    return VerificationLog.objects.filter(
        claim_id=claim_id, decision=VerificationDecision.INDEPENDENT_VERIFIED,
    ).order_by("-pk").first()


def _lock_review(actor, organization_id, claim_id, *, check_independent=False, lock_competitors=False):
    if not actor.is_authenticated:
        raise PermissionDenied("An active organization membership is required.")
    lock_organization_for_child_write(organization_id)
    item_id = _assigned_claims(actor, organization_id).values_list("found_item_id", flat=True).get(pk=claim_id)
    proof = _latest_independent_proof(claim_id) if check_independent else None
    user_ids = [actor.pk] if proof is None else [actor.pk, proof.actor_id]
    # Lock both memberships before the item. Recheck the proof after taking the claim lock.
    memberships = {
        membership.user_id: membership
        for membership in OrganizationMembership.objects.select_for_update(no_key=True)
        .filter(organization_id=organization_id, user_id__in=user_ids).order_by("pk")
    }
    membership = memberships.get(actor.pk)
    if membership is None or not has_active_membership(actor, organization_id):
        raise PermissionDenied("An active organization membership is required.")

    item = assigned_found_items(actor, organization_id).select_for_update(no_key=True).get(pk=item_id)
    _lock_assigned_locations(actor, membership, [item.custody_location_id])
    scoped_claim = _assigned_claims(actor, organization_id).filter(pk=claim_id, found_item=item)
    if lock_competitors:
        # Owner withdrawal/evidence locks an individual claim. A release locks the
        # winner and live competitors in PK order before locking its pickup attempt.
        list(
            item.claims.select_for_update(no_key=True)
            .filter(Q(pk=claim_id) | Q(status__in=CLAIM_ACTIVE_STATUSES)).order_by("pk")
        )
        claim = scoped_claim.get()
    else:
        claim = scoped_claim.select_for_update(no_key=True).get()
    return claim, item, memberships


def _record_review_event(actor, claim, action):
    record_event(
        organization_id=claim.organization_id, actor=actor, action=action, subject=claim,
        metadata={"risk_level": claim.verification_risk},
    )


def _append_decision(actor, claim, decision, action, notes):
    notes = notes.strip()
    if len(notes) > 4000 or "\x00" in notes:
        raise ValidationError({"notes": "Use up to 4,000 characters without null bytes."})
    entry = VerificationLog.objects.create(
        claim=claim, actor=actor, decision=decision, risk_level=claim.verification_risk, notes=notes,
    )
    _record_review_event(actor, claim, action)
    return entry


def _require_primary_review(claim, actor):
    if claim.status != Claim.Status.UNDER_REVIEW:
        raise ValidationError("The claim must be under review.")
    if claim.primary_reviewer_id != actor.pk:
        raise PermissionDenied("The recorded primary reviewer must perform this step.")


def _require_evidence(claim):
    if not claim.evidence.exists():
        raise ValidationError("Ownership verification requires claimant evidence.")


@transaction.atomic
def start_claim_review(*, actor, organization_id, claim_id, risk_level):
    if risk_level not in VerificationRisk.values:
        raise ValidationError({"risk_level": "Choose ordinary or elevated risk."})
    claim, _, _ = _lock_review(actor, organization_id, claim_id)
    if claim.status not in (Claim.Status.SUBMITTED, Claim.Status.UNDER_REVIEW):
        raise ValidationError("Only a submitted claim can enter review.")
    if claim.primary_reviewer_id is not None:
        _require_primary_review(claim, actor)
        if claim.verification_risk != risk_level:
            raise ValidationError("Use the risk escalation command for an existing review.")
        return claim
    claim.primary_reviewer = actor
    claim.verification_risk = risk_level
    claim.status = Claim.Status.UNDER_REVIEW
    claim.save(update_fields=["primary_reviewer", "verification_risk", "status", "updated_at"])
    _record_review_event(actor, claim, Action.CLAIM_REVIEW_STARTED)
    return claim


@transaction.atomic
def escalate_claim_risk(*, actor, organization_id, claim_id):
    claim, _, _ = _lock_review(actor, organization_id, claim_id)
    if claim.status != Claim.Status.APPROVED:
        _require_primary_review(claim, actor)
    if claim.verification_risk != VerificationRisk.ELEVATED:
        claim.verification_risk = VerificationRisk.ELEVATED
        claim.save(update_fields=["verification_risk", "updated_at"])
        _record_review_event(actor, claim, Action.CLAIM_RISK_ESCALATED)
    return claim


@transaction.atomic
def request_claim_evidence(*, actor, organization_id, claim_id, notes=""):
    claim, _, _ = _lock_review(actor, organization_id, claim_id)
    _require_primary_review(claim, actor)
    return _append_decision(
        actor, claim, VerificationDecision.EVIDENCE_REQUESTED, Action.CLAIM_EVIDENCE_REQUESTED, notes,
    )


@transaction.atomic
def independently_verify_claim(*, actor, organization_id, claim_id, notes=""):
    claim, _, _ = _lock_review(actor, organization_id, claim_id)
    if (
        claim.status not in (Claim.Status.UNDER_REVIEW, Claim.Status.APPROVED)
        or claim.verification_risk != VerificationRisk.ELEVATED
    ):
        raise ValidationError("Independent verification requires an elevated claim under review or awaiting release.")
    if claim.primary_reviewer_id is None or claim.primary_reviewer_id == actor.pk:
        raise PermissionDenied("A different authorized reviewer must verify this claim independently.")
    _require_evidence(claim)
    return _append_decision(
        actor, claim, VerificationDecision.INDEPENDENT_VERIFIED, Action.CLAIM_INDEPENDENTLY_VERIFIED, notes,
    )


def _require_current_independent_proof(claim, item, memberships):
    proof = _latest_independent_proof(claim.pk)
    if proof is None or proof.actor_id in (claim.primary_reviewer_id, claim.claimant_id):
        raise ValidationError("Elevated risk requires independent verification before approval.")
    if (
        claim.verification_logs.filter(pk__gt=proof.pk, decision=VerificationDecision.EVIDENCE_REQUESTED).exists()
        or claim.evidence.filter(created_at__gte=proof.created_at).exists()
    ):
        raise ValidationError("Obtain fresh independent verification after evidence changes or requests.")

    membership = memberships.get(proof.actor_id)
    if membership is None or not has_active_membership(proof.actor, claim.organization_id):
        raise ValidationError("Obtain independent verification from a currently authorized reviewer.")
    _lock_assigned_locations(proof.actor, membership, [item.custody_location_id])


@transaction.atomic
def approve_claim(*, actor, organization_id, claim_id, notes=""):
    claim, item, memberships = _lock_review(actor, organization_id, claim_id, check_independent=True)
    _require_primary_review(claim, actor)
    if item.status != FoundItem.Status.LISTED or item.claims.filter(status=Claim.Status.APPROVED).exists():
        raise ValidationError("Only an unreserved listed item can be reserved for a claim.")
    _require_evidence(claim)
    if claim.verification_risk == VerificationRisk.ELEVATED:
        _require_current_independent_proof(claim, item, memberships)

    _append_decision(actor, claim, VerificationDecision.VERIFIED, Action.CLAIM_APPROVED, notes)
    claim.status = Claim.Status.APPROVED
    claim.approved_by = actor
    claim.approved_at = timezone.now()
    try:
        with transaction.atomic():
            claim.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    except IntegrityError as exc:
        diagnostic = getattr(exc.__cause__, "diag", None)
        if getattr(diagnostic, "constraint_name", None) == "claim_one_approved_per_item":
            raise ValidationError("Another claim already holds this item's reservation.") from exc
        raise
    item.status = FoundItem.Status.RESERVED
    item.save(update_fields=["status", "updated_at"])
    return claim


@transaction.atomic
def reject_claim(*, actor, organization_id, claim_id, notes=""):
    claim, _, _ = _lock_review(actor, organization_id, claim_id)
    _require_primary_review(claim, actor)
    _append_decision(actor, claim, VerificationDecision.FAILED, Action.CLAIM_REJECTED, notes)
    claim.status = Claim.Status.REJECTED
    claim.save(update_fields=["status", "updated_at"])
    return claim


def _cancel_scheduled_pickup(actor, claim):
    attempt = claim.handovers.select_for_update(no_key=True).filter(status=Handover.Status.SCHEDULED).first()
    if attempt is not None:
        attempt.status = Handover.Status.CANCELLED
        attempt.save(update_fields=["status", "updated_at"])
        record_event(
            organization_id=attempt.organization_id, actor=actor, action=Action.HANDOVER_CANCELLED, subject=attempt,
        )
    return attempt


def _revoke_locked_approval(actor, claim, item, notes):
    if claim.status == Claim.Status.CANCELLED:
        return claim
    if claim.status != Claim.Status.APPROVED or item.status != FoundItem.Status.RESERVED:
        raise ValidationError("Only an approved claim with a reserved item can be revoked.")
    _cancel_scheduled_pickup(actor, claim)
    _append_decision(actor, claim, VerificationDecision.REVOKED, Action.CLAIM_APPROVAL_REVOKED, notes)
    claim.status = Claim.Status.CANCELLED
    claim.save(update_fields=["status", "updated_at"])
    item.status = FoundItem.Status.HELD
    item.save(update_fields=["status", "updated_at"])
    return claim


@transaction.atomic
def revoke_claim_approval(*, actor, organization_id, claim_id, notes=""):
    """Cancel an approved claim, its reservation and any scheduled pickup."""
    claim, item, _ = _lock_review(actor, organization_id, claim_id)
    return _revoke_locked_approval(actor, claim, item, notes)


def assigned_verification_log(actor, organization_id, claim_id):
    return VerificationLog.objects.filter(
        claim__in=_assigned_claims(actor, organization_id).filter(pk=claim_id),
    ).values("id", "actor_id", "decision", "risk_level", "notes", "created_at").order_by("created_at", "id")


def claimant_evidence_requests(actor, claim_id):
    return VerificationLog.objects.filter(
        claim__in=claimant_claims(actor).filter(pk=claim_id), decision=VerificationDecision.EVIDENCE_REQUESTED,
    ).values("id", "created_at").order_by("created_at", "id")
