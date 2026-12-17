from django.contrib.auth import get_user_model
from django.db.models import Exists, Q
from django.utils import timezone

from inventory.authorization import assigned_found_items

from .models import Claim, ClaimEvidence


def claimant_claims(actor):
    if not actor.is_authenticated or actor.pk is None:
        return Claim.objects.none()
    active_account = get_user_model().objects.filter(pk=actor.pk, is_active=True)
    return Claim.objects.filter(Exists(active_account), claimant_id=actor.pk)


def _assigned_claims(actor, organization_id):
    return Claim.objects.filter(
        organization_id=organization_id, found_item__in=assigned_found_items(actor, organization_id),
    ).exclude(claimant_id=actor.pk)


def assigned_claims(actor, organization_id):
    """Staff projection. The claimant's private lost-report link is absent."""
    return _assigned_claims(actor, organization_id).values(
        "id", "public_id", "organization_id", "found_item_id", "claimant_id",
        "status", "created_at", "updated_at",
    )


def _claimant_evidence(actor, claim_id):
    from operations.retention import visible_evidence

    return visible_evidence(ClaimEvidence.objects.filter(claim__in=claimant_claims(actor).filter(pk=claim_id)), timezone.now())


def _assigned_evidence(actor, organization_id, claim_id):
    from operations.retention import visible_evidence

    return visible_evidence(ClaimEvidence.objects.filter(
        claim__in=_assigned_claims(actor, organization_id).filter(pk=claim_id),
    ), timezone.now())


def _evidence_projection(evidence):
    return evidence.annotate(has_attachment=~Q(attachment="")).values(
        "id", "public_id", "claim_id", "statement", "has_attachment", "created_at",
    ).order_by("created_at", "id")


def claimant_evidence(actor, claim_id):
    return _evidence_projection(_claimant_evidence(actor, claim_id))


def assigned_evidence(actor, organization_id, claim_id):
    return _evidence_projection(_assigned_evidence(actor, organization_id, claim_id))
