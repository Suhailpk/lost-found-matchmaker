from dataclasses import dataclass, field
from itertools import product

from django.core.exceptions import ValidationError
from django.db import models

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


class SubjectType(models.TextChoices):
    ORGANIZATION = "organization"
    LOCATION = "location"
    MEMBERSHIP = "membership"
    ASSIGNMENT = "assignment"


class SuspensionSource(models.TextChoices):
    PLATFORM_OPERATOR = "platform_operator"
    AUTOMATED_POLICY = "automated_policy"


SUBJECT_MODELS = {
    SubjectType.ORGANIZATION: Organization,
    SubjectType.LOCATION: Location,
    SubjectType.MEMBERSHIP: OrganizationMembership,
    SubjectType.ASSIGNMENT: StaffLocationAssignment,
}


@dataclass(frozen=True)
class EventSpec:
    subject_type: SubjectType
    required_metadata: dict[str, type[bool] | type[models.TextChoices]] = field(default_factory=dict)
    system_source: SuspensionSource | None = None

    def approved_metadata(self):
        values = [
            (False, True) if value_type is bool else value_type.values
            for value_type in self.required_metadata.values()
        ]
        return [dict(zip(self.required_metadata, combination)) for combination in product(*values)]

    def validate(self, subject_type, actor_id, metadata):
        if subject_type != self.subject_type:
            raise ValidationError({"subject_type": "Subject type does not match the action."})
        if not isinstance(metadata, dict) or metadata.keys() != self.required_metadata.keys():
            raise ValidationError({"metadata": "Supply exactly the approved fields for this action."})
        for key, value_type in self.required_metadata.items():
            value = metadata[key]
            valid = (
                type(value) is bool if value_type is bool
                else isinstance(value, str) and value in value_type.values
            )
            if not valid:
                raise ValidationError({"metadata": f"Invalid value for {key}."})

        is_system_event = self.system_source is not None and metadata["source"] == self.system_source
        if is_system_event != (actor_id is None):
            raise ValidationError({"actor": "The actor must match the configured event source."})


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
}
