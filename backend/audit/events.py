from dataclasses import dataclass, field
from itertools import product

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.db.models.lookups import Exact, In, Regex

from claims.models import Claim, Handover, VerificationRisk
from inventory.models import FoundItem, FoundReport, PublicationReason
from organizations.models import Location, Organization, OrganizationMembership, StaffLocationAssignment


class Action(models.TextChoices):
    ORGANIZATION_CREATED = "organization.created"
    ORGANIZATION_ACTIVATED = "organization.activated"
    ORGANIZATION_SUSPENDED = "organization.suspended"
    ORGANIZATION_ARCHIVED = "organization.archived"
    ORGANIZATION_CATALOG_CHANGED = "organization.catalog_changed"
    LOCATION_CREATED = "location.created"
    LOCATION_UPDATED = "location.updated"
    LOCATION_DEACTIVATED = "location.deactivated"
    LOCATION_ACTIVATED = "location.activated"
    MEMBERSHIP_CREATED = "membership.created"
    MEMBERSHIP_ROLE_CHANGED = "membership.role_changed"
    MEMBERSHIP_DEACTIVATED = "membership.deactivated"
    MEMBERSHIP_ACTIVATED = "membership.activated"
    ASSIGNMENT_CREATED = "assignment.created"
    ASSIGNMENT_DEACTIVATED = "assignment.deactivated"
    ASSIGNMENT_ACTIVATED = "assignment.activated"
    PUBLICATION_REQUESTED = "found_item.publication_requested"
    PUBLICATION_APPROVED = "found_item.publication_approved"
    PUBLICATION_REJECTED = "found_item.publication_rejected"
    ITEM_PUBLISHED = "found_item.published"
    ITEM_UNPUBLISHED = "found_item.unpublished"
    PHOTO_EXCEPTION_APPROVED = "found_item.photo_exception_approved"
    ITEM_REPUBLISHED = "found_item.republished"
    FOUND_REPORT_SUBMITTED = "found_report.submitted"
    FOUND_REPORT_ACCEPTED = "found_report.accepted"
    FOUND_REPORT_REJECTED = "found_report.rejected"
    FOUND_ITEM_RECEIVED = "found_item.received"
    FOUND_ITEM_CUSTODY_TRANSFERRED = "found_item.custody_transferred"
    FOUND_ITEM_PRIVATE_DETAIL_CHANGED = "found_item.private_detail_changed"
    CLAIM_REVIEW_STARTED = "claim.review_started"
    CLAIM_RISK_ESCALATED = "claim.risk_escalated"
    CLAIM_EVIDENCE_REQUESTED = "claim.evidence_requested"
    CLAIM_INDEPENDENTLY_VERIFIED = "claim.independently_verified"
    CLAIM_APPROVED = "claim.approved"
    CLAIM_REJECTED = "claim.rejected"
    CLAIM_APPROVAL_REVOKED = "claim.approval_revoked"
    HANDOVER_SCHEDULED = "handover.scheduled"
    HANDOVER_CANCELLED = "handover.cancelled"
    HANDOVER_COMPLETED = "handover.completed"
    RETENTION_POLICY_CHANGED = "organization.retention_policy_changed"
    INVENTORY_EXPORTED = "organization.inventory_exported"
    DISPUTE_HOLD_CREATED = "found_item.dispute_hold_created"
    DISPUTE_HOLD_RELEASED = "found_item.dispute_hold_released"


class SubjectType(models.TextChoices):
    ORGANIZATION = "organization"
    LOCATION = "location"
    MEMBERSHIP = "membership"
    ASSIGNMENT = "assignment"
    FOUND_REPORT = "found_report"
    FOUND_ITEM = "found_item"
    CLAIM = "claim"
    HANDOVER = "handover"


class SuspensionSource(models.TextChoices):
    PLATFORM_OPERATOR = "platform_operator"
    AUTOMATED_POLICY = "automated_policy"


SUBJECT_MODELS = {
    SubjectType.ORGANIZATION: Organization,
    SubjectType.LOCATION: Location,
    SubjectType.MEMBERSHIP: OrganizationMembership,
    SubjectType.ASSIGNMENT: StaffLocationAssignment,
    SubjectType.FOUND_REPORT: FoundReport,
    SubjectType.FOUND_ITEM: FoundItem,
    SubjectType.CLAIM: Claim,
    SubjectType.HANDOVER: Handover,
}


MAX_IDENTIFIER = 2**63 - 1


@dataclass(frozen=True)
class EventSpec:
    subject_type: SubjectType
    required_metadata: dict[str, type[bool] | type[int] | type[models.TextChoices]] = field(default_factory=dict)
    system_source: SuspensionSource | None = None

    def schema_condition(self, action):
        fixed = {key: kind for key, kind in self.required_metadata.items() if kind is not int}
        values = [(False, True) if kind is bool else kind.values for kind in fixed.values()]
        approved = [dict(zip(fixed, combination)) for combination in product(*values)]
        condition = models.Q(action=action, subject_type=self.subject_type)
        identifiers = [key for key, kind in self.required_metadata.items() if kind is int]
        if not identifiers:
            return condition & models.Q(metadata__in=approved)

        # Remove the approved ID keys before checking the exact finite part of the payload.
        remainder = models.Func(
            models.F("metadata"), models.Value(identifiers, output_field=ArrayField(models.TextField())),
            arg_joiner=" - ", template="(%(expressions)s)", output_field=models.JSONField(),
        )
        condition &= models.Q(metadata__has_keys=identifiers) & models.Q(In(remainder, approved))
        for key in identifiers:
            number_type = models.Func(
                KeyTransform(key, "metadata"), function="jsonb_typeof", output_field=models.CharField(),
            )
            condition &= (
                models.Q(Exact(number_type, models.Value("number")))
                & models.Q(Regex(KeyTextTransform(key, "metadata"), r"^[1-9][0-9]*$"))
                & models.Q(**{f"metadata__{key}__lte": MAX_IDENTIFIER})
            )
        return condition

    def validate(self, subject_type, actor_id, metadata):
        if subject_type != self.subject_type:
            raise ValidationError({"subject_type": "Subject type does not match the action."})
        if not isinstance(metadata, dict) or metadata.keys() != self.required_metadata.keys():
            raise ValidationError({"metadata": "Supply exactly the approved fields for this action."})
        for key, value_type in self.required_metadata.items():
            value = metadata[key]
            if value_type is int:
                valid = type(value) is int and 0 < value <= MAX_IDENTIFIER
            elif value_type is bool:
                valid = type(value) is bool
            else:
                valid = isinstance(value, str) and value in value_type.values
            if not valid:
                raise ValidationError({"metadata": f"Invalid value for {key}."})

        is_system_event = self.system_source is not None and metadata["source"] == self.system_source
        if is_system_event != (actor_id is None):
            raise ValidationError({"actor": "The actor must match the configured event source."})


RECOVERY_WITH_FINDER = EventSpec(
    SubjectType.HANDOVER, {"found_item_id": int, "source_report_id": int, "finder_id": int},
)


class RecoveryEventSpec(EventSpec):
    def schema_condition(self, action):
        return super().schema_condition(action) | RECOVERY_WITH_FINDER.schema_condition(action)

    def validate(self, subject_type, actor_id, metadata):
        if isinstance(metadata, dict) and metadata.keys() == RECOVERY_WITH_FINDER.required_metadata.keys():
            RECOVERY_WITH_FINDER.validate(subject_type, actor_id, metadata)
        else:
            super().validate(subject_type, actor_id, metadata)


EVENTS = {
    Action.ORGANIZATION_CREATED: EventSpec(SubjectType.ORGANIZATION),
    Action.ORGANIZATION_ACTIVATED: EventSpec(
        SubjectType.ORGANIZATION, {"previous_status": Organization.Status},
    ),
    Action.ORGANIZATION_SUSPENDED: EventSpec(
        SubjectType.ORGANIZATION, {"source": SuspensionSource}, SuspensionSource.AUTOMATED_POLICY,
    ),
    Action.ORGANIZATION_ARCHIVED: EventSpec(
        SubjectType.ORGANIZATION, {"previous_status": Organization.Status},
    ),
    Action.ORGANIZATION_CATALOG_CHANGED: EventSpec(SubjectType.ORGANIZATION, {"enabled": bool}),
    Action.LOCATION_CREATED: EventSpec(SubjectType.LOCATION),
    Action.LOCATION_UPDATED: EventSpec(
        SubjectType.LOCATION, {"name_changed": bool, "public_label_changed": bool},
    ),
    Action.LOCATION_DEACTIVATED: EventSpec(SubjectType.LOCATION),
    Action.LOCATION_ACTIVATED: EventSpec(SubjectType.LOCATION),
    Action.MEMBERSHIP_CREATED: EventSpec(SubjectType.MEMBERSHIP, {"role": OrganizationMembership.Role}),
    Action.MEMBERSHIP_ROLE_CHANGED: EventSpec(
        SubjectType.MEMBERSHIP,
        {"previous_role": OrganizationMembership.Role, "role": OrganizationMembership.Role},
    ),
    Action.MEMBERSHIP_DEACTIVATED: EventSpec(SubjectType.MEMBERSHIP),
    Action.MEMBERSHIP_ACTIVATED: EventSpec(SubjectType.MEMBERSHIP),
    Action.ASSIGNMENT_CREATED: EventSpec(SubjectType.ASSIGNMENT),
    Action.ASSIGNMENT_DEACTIVATED: EventSpec(SubjectType.ASSIGNMENT),
    Action.ASSIGNMENT_ACTIVATED: EventSpec(SubjectType.ASSIGNMENT),
    Action.FOUND_REPORT_SUBMITTED: EventSpec(SubjectType.FOUND_REPORT),
    Action.FOUND_REPORT_ACCEPTED: EventSpec(SubjectType.FOUND_REPORT, {"found_item_id": int, "finder_id": int}),
    Action.FOUND_REPORT_REJECTED: EventSpec(SubjectType.FOUND_REPORT, {"reason": FoundReport.RejectionReason}),
    Action.FOUND_ITEM_RECEIVED: EventSpec(SubjectType.FOUND_ITEM, {"custody_location_id": int}),
    Action.FOUND_ITEM_CUSTODY_TRANSFERRED: EventSpec(
        SubjectType.FOUND_ITEM, {"from_location_id": int, "to_location_id": int},
    ),
    Action.FOUND_ITEM_PRIVATE_DETAIL_CHANGED: EventSpec(SubjectType.FOUND_ITEM),
    Action.CLAIM_REVIEW_STARTED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_RISK_ESCALATED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_EVIDENCE_REQUESTED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_INDEPENDENTLY_VERIFIED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_APPROVED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_REJECTED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.CLAIM_APPROVAL_REVOKED: EventSpec(SubjectType.CLAIM, {"risk_level": VerificationRisk}),
    Action.HANDOVER_SCHEDULED: EventSpec(SubjectType.HANDOVER),
    Action.HANDOVER_CANCELLED: EventSpec(SubjectType.HANDOVER),
    Action.HANDOVER_COMPLETED: RecoveryEventSpec(SubjectType.HANDOVER, {"found_item_id": int}),
    Action.RETENTION_POLICY_CHANGED: EventSpec(SubjectType.ORGANIZATION),
    Action.INVENTORY_EXPORTED: EventSpec(SubjectType.ORGANIZATION),
    Action.DISPUTE_HOLD_CREATED: EventSpec(SubjectType.FOUND_ITEM, {"hold_id": int}),
    Action.DISPUTE_HOLD_RELEASED: EventSpec(SubjectType.FOUND_ITEM, {"hold_id": int}),
    Action.PUBLICATION_REQUESTED: EventSpec(SubjectType.FOUND_ITEM, {"sensitive": bool}),
    Action.PUBLICATION_APPROVED: EventSpec(SubjectType.FOUND_ITEM, {"sensitive": bool}),
    Action.PUBLICATION_REJECTED: EventSpec(SubjectType.FOUND_ITEM, {"reason": PublicationReason}),
    Action.ITEM_PUBLISHED: EventSpec(SubjectType.FOUND_ITEM),
    Action.ITEM_UNPUBLISHED: EventSpec(SubjectType.FOUND_ITEM, {"reason": PublicationReason}),
    Action.PHOTO_EXCEPTION_APPROVED: EventSpec(SubjectType.FOUND_ITEM, {"reason": PublicationReason}),
    Action.ITEM_REPUBLISHED: EventSpec(SubjectType.FOUND_ITEM),
}
