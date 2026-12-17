from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from inventory.authorization import own_lost_reports, public_found_items
from inventory.image_content import validated_original
from inventory.image_storage import private_file_transaction
from inventory.models import FoundItem
from inventory.validation import MAX_DESCRIPTION_LENGTH, require_active_account
from organizations.authorization import lock_organization_for_child_write
from organizations.models import Location

from .authorization import _assigned_evidence, _claimant_evidence, claimant_claims
from .models import CLAIM_EVIDENCE_STATUSES, UNIQUE_ACTIVE_CLAIM, Claim, ClaimEvidence


@transaction.atomic
def submit_claim(*, actor, found_item_id, lost_report_id=None):
    require_active_account(actor)
    organization_id = public_found_items().values_list("organization_id", flat=True).get(pk=found_item_id)
    lock_organization_for_child_write(organization_id)

    item = FoundItem.objects.select_for_update(no_key=True).get(pk=found_item_id, organization_id=organization_id)
    Location.objects.select_for_update(no_key=True).only("pk").get(pk=item.custody_location_id)
    if not public_found_items().filter(pk=item.pk).exists():
        raise FoundItem.DoesNotExist("The item is no longer available for a claim.")
    require_active_account(actor)

    lost_report = None if lost_report_id is None else own_lost_reports(actor).select_for_update(no_key=True).get(pk=lost_report_id, retention_redacted_at__isnull=True)
    try:
        with transaction.atomic():
            return Claim.objects.create(
                organization_id=item.organization_id, found_item=item, claimant=actor,
                lost_report=lost_report,
            )
    except IntegrityError as exc:
        diagnostic = getattr(exc.__cause__, "diag", None)
        if getattr(diagnostic, "constraint_name", None) == UNIQUE_ACTIVE_CLAIM:
            raise ValidationError(
                "You already have an active claim for this item.", code="duplicate_active_claim",
            ) from exc
        raise


@transaction.atomic
def withdraw_claim(*, actor, claim_id):
    claim = claimant_claims(actor).select_for_update(no_key=True).get(pk=claim_id)
    if claim.status == Claim.Status.WITHDRAWN:
        return claim
    if claim.status not in CLAIM_EVIDENCE_STATUSES:
        raise ValidationError("Only submitted or under-review claims can be withdrawn.")
    claim.status = Claim.Status.WITHDRAWN
    claim.save(update_fields=["status", "updated_at"])
    return claim


def add_claim_evidence(*, actor, claim_id, statement="", source=None):
    statement = statement.strip()
    if not statement and source is None:
        raise ValidationError("Provide a written statement or an attachment.")
    if len(statement) > MAX_DESCRIPTION_LENGTH or "\x00" in statement:
        raise ValidationError({"statement": "Provide a statement of up to 4,000 characters without null bytes."})

    with private_file_transaction(ClaimEvidence) as save_file:
        claim = claimant_claims(actor).select_for_update(no_key=True).get(pk=claim_id)
        if claim.status not in CLAIM_EVIDENCE_STATUSES:
            raise ValidationError("Evidence can be added to submitted or under-review claims.")
        attachment = ""
        if source is not None:
            data, extension = validated_original(source)
            attachment = save_file("attachment", "evidence", extension, data)
        return ClaimEvidence.objects.create(claim=claim, statement=statement, attachment=attachment)


def _open_attachment(scope, evidence_id):
    evidence = scope.only("attachment").get(public_id=evidence_id)
    if not evidence.attachment:
        raise FileNotFoundError("This evidence has no attachment.")
    return evidence.attachment.storage.open(evidence.attachment.name, "rb")


def open_claimant_attachment(*, actor, claim_id, evidence_id):
    """Return a private server-side file handle. The caller closes it."""
    return _open_attachment(_claimant_evidence(actor, claim_id), evidence_id)


def open_assigned_attachment(*, actor, organization_id, claim_id, evidence_id):
    """Return a private server-side file handle after a current custody check."""
    return _open_attachment(_assigned_evidence(actor, organization_id, claim_id), evidence_id)
