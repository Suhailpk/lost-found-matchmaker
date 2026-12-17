from functools import reduce
from operator import or_

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, router

from .events import EVENTS, SUBJECT_MODELS, Action, SubjectType, SuspensionSource


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied("Audit events cannot be updated.")

    def delete(self):
        raise PermissionDenied("Audit events cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise PermissionDenied("Audit events cannot be updated.")

    def bulk_create(self, objs, **kwargs):
        raise PermissionDenied("Insert audit events individually to validate their contents.")


class AuditLog(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, db_index=False,
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    action = models.CharField(max_length=48, choices=Action)
    subject_type = models.CharField(max_length=32, choices=SubjectType)
    subject_id = models.PositiveBigIntegerField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "subject_id"],
                condition=models.Q(action=Action.HANDOVER_COMPLETED, subject_type=SubjectType.HANDOVER),
                name="audit_one_handover_recovery",
            ),
            models.CheckConstraint(
                condition=models.Q(subject_id__gt=0), name="audit_subject_id_positive",
            ),
            models.CheckConstraint(
                condition=reduce(or_, (
                    spec.schema_condition(action)
                    for action, spec in EVENTS.items()
                )),
                name="audit_event_schema",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        actor__isnull=True, action=Action.ORGANIZATION_SUSPENDED,
                        metadata__has_key="source", metadata__source=SuspensionSource.AUTOMATED_POLICY,
                    )
                    | models.Q(
                        actor__isnull=False, action=Action.ORGANIZATION_SUSPENDED,
                        metadata__has_key="source", metadata__source=SuspensionSource.PLATFORM_OPERATOR,
                    )
                    | (models.Q(actor__isnull=False) & ~models.Q(action=Action.ORGANIZATION_SUSPENDED))
                ),
                name="audit_actor_matches_source",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "-created_at", "-id"], name="audit_org_timeline"),
            models.Index(
                fields=["organization", "subject_type", "subject_id", "-created_at", "-id"],
                name="audit_subject_timeline",
            ),
        ]
        permissions = [
            ("manage_owner_dispute_holds", "Can manage explicitly selected owner-report dispute holds"),
            ("manage_platform_organizations", "Can explicitly provision and manage organization lifecycles"),
            ("view_platform_auditlog", "Can review audit history in an explicitly selected organization"),
        ]

    def save(self, *, force_insert=False, force_update=False, using=None, update_fields=None):
        if not self._state.adding or force_update or update_fields is not None:
            raise PermissionDenied("Audit events cannot be updated.")

        using = using or router.db_for_write(type(self), instance=self)
        self._validate_event(using)
        return super().save(force_insert=True, using=using)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Audit events cannot be deleted.")

    def _validate_event(self, using):
        try:
            spec = EVENTS[self.action]
        except (KeyError, TypeError):
            raise ValidationError({"action": "Unsupported audit action."}) from None
        spec.validate(self.subject_type, self.actor_id, self.metadata)
        if type(self.subject_id) is not int or self.subject_id < 1:
            raise ValidationError({"subject_id": "A positive integer subject identifier is required."})

        subject = SUBJECT_MODELS[spec.subject_type].objects.using(using).filter(pk=self.subject_id)
        scope = "pk" if spec.subject_type == SubjectType.ORGANIZATION else "organization_id"
        if not subject.filter(**{scope: self.organization_id}).exists():
            raise ValidationError({"subject_id": "Subject does not exist in the selected organization."})
