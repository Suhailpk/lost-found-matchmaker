from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION audit_validate_subject() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF NOT (CASE NEW.subject_type
                        WHEN 'organization' THEN EXISTS (
                            SELECT 1 FROM organizations_organization
                            WHERE id = NEW.subject_id AND id = NEW.organization_id FOR SHARE
                        )
                        WHEN 'location' THEN EXISTS (
                            SELECT 1 FROM organizations_location
                            WHERE id = NEW.subject_id AND organization_id = NEW.organization_id FOR SHARE
                        )
                        WHEN 'membership' THEN EXISTS (
                            SELECT 1 FROM organizations_organizationmembership
                            WHERE id = NEW.subject_id AND organization_id = NEW.organization_id FOR SHARE
                        )
                        WHEN 'assignment' THEN EXISTS (
                            SELECT 1 FROM organizations_stafflocationassignment
                            WHERE id = NEW.subject_id AND organization_id = NEW.organization_id FOR SHARE
                        )
                        ELSE false
                    END) THEN
                        RAISE EXCEPTION 'Audit subject does not belong to the selected organization'
                            USING ERRCODE = '23514', CONSTRAINT = 'audit_subject_same_organization';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER audit_subject_scope
                BEFORE INSERT ON audit_auditlog
                FOR EACH ROW EXECUTE FUNCTION audit_validate_subject();

                CREATE FUNCTION audit_reject_mutation() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'Audit events are append-only'
                        USING ERRCODE = '42501';
                END;
                $$;

                CREATE TRIGGER audit_append_only
                BEFORE UPDATE OR DELETE ON audit_auditlog
                FOR EACH STATEMENT EXECUTE FUNCTION audit_reject_mutation();
            """,
            reverse_sql="""
                DROP TRIGGER audit_append_only ON audit_auditlog;
                DROP FUNCTION audit_reject_mutation();
                DROP TRIGGER audit_subject_scope ON audit_auditlog;
                DROP FUNCTION audit_validate_subject();
            """,
        ),
    ]
