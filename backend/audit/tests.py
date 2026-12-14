from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from organizations.models import Location, Organization, OrganizationMembership

from .events import Action, SubjectType, SuspensionSource
from .models import AuditLog
from .services import organization_audit_events, platform_audit_events


class AuditLogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = Organization.objects.create(
            name="First", slug="first", status=Organization.Status.ACTIVE,
        )
        cls.other = Organization.objects.create(name="Second", slug="second", status=Organization.Status.ACTIVE)
        cls.actor = get_user_model().objects.create_user("operator", "operator@example.test")
        cls.organization.memberships.create(user=cls.actor, role=OrganizationMembership.Role.ADMIN)
        cls.other.memberships.create(user=cls.actor, role=OrganizationMembership.Role.STAFF)
        cls.location = cls.organization.locations.create(code="desk", name="Desk")

    def write_event(self, **changes):
        values = {
            "organization": self.organization, "actor": self.actor,
            "action": Action.LOCATION_CREATED, "subject_type": SubjectType.LOCATION,
            "subject_id": self.location.pk,
        }
        return AuditLog.objects.create(**(values | changes))

    def raw_insert(self, **changes):
        values = {
            "organization_id": self.organization.pk, "actor_id": self.actor.pk,
            "action": Action.LOCATION_CREATED, "subject_type": SubjectType.LOCATION,
            "subject_id": self.location.pk, "metadata": "{}",
        } | changes
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO audit_auditlog
                    (organization_id, actor_id, action, subject_type, subject_id, metadata, created_at)
                VALUES (%(organization_id)s, %(actor_id)s, %(action)s, %(subject_type)s, %(subject_id)s,
                        %(metadata)s::jsonb, CURRENT_TIMESTAMP)
                """,
                values,
            )

    def test_valid_human_event(self):
        event = self.write_event()
        self.assertEqual(event.actor, self.actor)
        self.assertEqual(event.metadata, {})
        self.assertEqual(event.subject_id, self.location.pk)
        self.assertTrue(timezone.is_aware(event.created_at))

    def test_valid_system_event(self):
        event = self.write_event(
            actor=None, action=Action.ORGANIZATION_SUSPENDED, subject_type=SubjectType.ORGANIZATION,
            subject_id=self.organization.pk, metadata={"source": SuspensionSource.AUTOMATED_POLICY},
        )
        self.assertIsNone(event.actor)

    def test_missing_actor_for_human_action(self):
        with self.assertRaisesMessage(ValidationError, "actor"):
            self.write_event(actor=None)

    def test_human_actor_cannot_claim_system_source(self):
        with self.assertRaisesMessage(ValidationError, "actor"):
            self.write_event(
                action=Action.ORGANIZATION_SUSPENDED, subject_type=SubjectType.ORGANIZATION,
                subject_id=self.organization.pk, metadata={"source": SuspensionSource.AUTOMATED_POLICY},
            )

    def test_invalid_action(self):
        with self.assertRaisesMessage(ValidationError, "Unsupported audit action"):
            self.write_event(action="location.unknown")

    def test_invalid_subject_type(self):
        for subject_type in ["unknown", SubjectType.MEMBERSHIP]:
            with self.subTest(subject_type=subject_type), self.assertRaisesMessage(ValidationError, "subject_type"):
                self.write_event(subject_type=subject_type)

    def test_invalid_subject_id(self):
        for subject_id in [0, -1, True, "1", self.location.pk + 10000]:
            with self.subTest(subject_id=subject_id), self.assertRaisesMessage(ValidationError, "subject_id"):
                self.write_event(subject_id=subject_id)

    def test_unknown_metadata_field(self):
        with self.assertRaisesMessage(ValidationError, "approved fields"):
            self.write_event(metadata={"note": "unknown"})

    def test_required_metadata_and_exact_value_types(self):
        for payload in [{}, {"enabled": 1}, {"enabled": "true"}, {"enabled": []}]:
            with self.subTest(payload=payload), self.assertRaisesMessage(ValidationError, "metadata"):
                self.write_event(
                    action=Action.ORGANIZATION_CATALOG_CHANGED, subject_type=SubjectType.ORGANIZATION,
                    subject_id=self.organization.pk, metadata=payload,
                )

    def test_sensitive_metadata_is_rejected_even_in_an_allowed_field(self):
        for key in ["password", "token", "otp", "api_key", "private_key", "email", "mobile", "address",
                    "image_contents", "ownership_evidence", "claim_answer"]:
            with self.subTest(key=key), self.assertRaisesMessage(ValidationError, "metadata"):
                self.write_event(metadata={key: "sensitive placeholder"})
        with self.assertRaisesMessage(ValidationError, "Invalid value for source"):
            self.write_event(
                action=Action.ORGANIZATION_SUSPENDED, subject_type=SubjectType.ORGANIZATION,
                subject_id=self.organization.pk, metadata={"source": "private@example.test"},
            )

    def test_subject_must_belong_to_selected_organization(self):
        with self.assertRaisesMessage(ValidationError, "selected organization"):
            self.write_event(organization=self.other)

    def test_raw_inserts_cannot_bypass_scope_actor_or_payload_checks(self):
        for changes, constraint in [
            ({"organization_id": self.other.pk}, "audit_subject_same_organization"),
            ({"actor_id": None}, "audit_actor_matches_source"),
            ({"metadata": '{"unexpected":"private"}'}, "audit_event_schema"),
            ({"action": "location.unknown"}, "audit_event_schema"),
        ]:
            with self.subTest(constraint=constraint):
                with self.assertRaises(IntegrityError) as failure, transaction.atomic():
                    self.raw_insert(**changes)
                self.assertEqual(failure.exception.__cause__.diag.constraint_name, constraint)

    def test_organization_admin_has_access_to_own_audit_events(self):
        earlier = self.write_event()
        later = self.write_event()
        events = organization_audit_events(self.actor, self.organization.pk)
        self.assertEqual(list(events), [later, earlier])
        self.assertEqual(list(events.filter(subject_type=SubjectType.LOCATION, subject_id=self.location.pk)),
                         [later, earlier])

    def test_other_organization_ordinary_user_and_staff_cannot_access_history(self):
        self.write_event()
        other = self.other.locations.create(code="desk", name="Desk")
        self.write_event(organization=self.other, subject_id=other.pk)
        ordinary = get_user_model().objects.create_user("ordinary", "ordinary@example.test")
        self.assertFalse(organization_audit_events(self.actor, self.other.pk).exists())
        self.assertFalse(organization_audit_events(ordinary, self.organization.pk).exists())
        self.assertFalse(organization_audit_events(AnonymousUser(), self.organization.pk).exists())

    def test_revoked_membership_loses_access_even_with_constructed_queryset(self):
        self.write_event()
        events = organization_audit_events(self.actor, self.organization.pk)
        self.organization.memberships.update(is_active=False)
        self.assertFalse(events.exists())

    def test_suspended_organization_requires_separate_explicit_platform_grant(self):
        event = self.write_event()
        self.organization.status = Organization.Status.SUSPENDED
        self.organization.save(update_fields=["status"])
        operator = get_user_model().objects.create_user("platform", "platform@example.test", is_staff=True, is_superuser=True)
        self.assertFalse(organization_audit_events(self.actor, self.organization.pk).exists())
        self.assertFalse(platform_audit_events(operator, self.organization.pk).exists())
        operator.user_permissions.add(Permission.objects.get(
            content_type__app_label="audit", codename="view_platform_auditlog",
        ))
        self.assertEqual(list(platform_audit_events(operator, self.organization.pk)), [event])
        self.assertFalse(platform_audit_events(operator, self.other.pk).exists())
        self.assertFalse(organization_audit_events(operator, self.organization.pk).exists())

    def test_django_rejects_instance_modification_and_deletion(self):
        event = self.write_event()
        event.metadata = {"unexpected": True}
        with self.assertRaises(PermissionDenied):
            event.save()
        with self.assertRaises(PermissionDenied):
            event.delete()
        self.assertEqual(AuditLog.objects.get(pk=event.pk).metadata, {})

    def test_django_rejects_queryset_and_bulk_mutations(self):
        event = self.write_event()
        for operation in [
            lambda: AuditLog.objects.filter(pk=event.pk).update(actor=None),
            lambda: AuditLog.objects.filter(pk=event.pk).delete(),
            lambda: AuditLog.objects.bulk_update([event], ["actor"]),
            lambda: AuditLog.objects.bulk_create([event]),
        ]:
            with self.subTest(operation=operation), self.assertRaises(PermissionDenied):
                operation()

    def test_postgresql_rejects_direct_update_and_delete(self):
        event = self.write_event()
        for statement in [
            "UPDATE audit_auditlog SET subject_id = subject_id WHERE id = %s",
            "DELETE FROM audit_auditlog WHERE id = %s",
        ]:
            with self.assertRaises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(statement, [event.pk])
            self.assertEqual(failure.exception.__cause__.sqlstate, "42501")
        self.assertTrue(AuditLog.objects.filter(pk=event.pk).exists())

    def test_historical_actor_and_subject_reference_survive_operational_retirement(self):
        event = self.write_event()
        subject_id = self.location.pk
        self.location.delete()
        with self.assertRaises(ProtectedError) as error:
            self.actor.delete()
        self.assertIn(event, error.exception.protected_objects)
        event.refresh_from_db()
        self.assertEqual(event.subject_id, subject_id)
        self.assertEqual(event.actor, self.actor)


class AuditMigrationTests(TransactionTestCase):
    def test_trigger_migration_preserves_rows_during_reversal_and_reapplication(self):
        previous = [("audit", "0001_initial")]
        current = MigrationExecutor(connection).loader.graph.leaf_nodes()
        organization = Organization.objects.create(name="First", slug="first")
        actor = get_user_model().objects.create_user("operator", "operator@example.test")
        event = AuditLog.objects.create(
            organization=organization, actor=actor, action=Action.ORGANIZATION_CREATED,
            subject_type=SubjectType.ORGANIZATION, subject_id=organization.pk,
        )

        def triggers():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT tgname FROM pg_trigger WHERE tgrelid = 'audit_auditlog'::regclass AND NOT tgisinternal",
                )
                return {name for name, in cursor.fetchall()}

        expected = {
            "audit_append_only", "audit_subject_scope", "audit_inventory_subject_scope",
            "audit_claim_subject_scope", "audit_handover_subject_scope",
        }
        self.assertEqual(triggers(), expected)
        try:
            MigrationExecutor(connection).migrate(previous)
            self.assertEqual(triggers(), set())
            self.assertTrue(AuditLog.objects.filter(pk=event.pk).exists())
        finally:
            MigrationExecutor(connection).migrate(current)
        self.assertEqual(triggers(), expected)
        self.assertTrue(AuditLog.objects.filter(pk=event.pk).exists())
