from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("claims", "0003_ownership_verification")]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION claims_validate_verification_actor() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    subject claims_claim%ROWTYPE;
                BEGIN
                    SELECT * INTO subject FROM claims_claim WHERE id = NEW.claim_id FOR SHARE;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Verification requires an existing claim'
                            USING ERRCODE = '23503', CONSTRAINT = 'verification_claim_exists';
                    END IF;
                    IF NEW.actor_id = subject.claimant_id OR subject.primary_reviewer_id IS NULL
                        OR (CASE NEW.decision
                            WHEN 'independent_verified' THEN NEW.actor_id = subject.primary_reviewer_id
                            WHEN 'revoked' THEN false
                            ELSE NEW.actor_id <> subject.primary_reviewer_id
                        END)
                    THEN
                        RAISE EXCEPTION 'The verification actor conflicts with the claim or review role'
                            USING ERRCODE = '23514', CONSTRAINT = 'verification_actor_matches_role';
                    END IF;
                    IF NEW.risk_level <> subject.verification_risk
                        OR subject.status <> (CASE NEW.decision WHEN 'revoked' THEN 'approved' ELSE 'under_review' END)
                    THEN
                        RAISE EXCEPTION 'The verification decision must match the active claim review'
                            USING ERRCODE = '23514', CONSTRAINT = 'verification_matches_claim_state';
                    END IF;
                    IF char_length(NEW.notes) > 4000 THEN
                        RAISE EXCEPTION 'Verification notes exceed the supported length'
                            USING ERRCODE = '23514', CONSTRAINT = 'verification_notes_length';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER verification_actor_guard
                BEFORE INSERT ON claims_verificationlog
                FOR EACH ROW EXECUTE FUNCTION claims_validate_verification_actor();

                CREATE FUNCTION claims_reject_verification_mutation() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'Verification history is append-only'
                        USING ERRCODE = '42501';
                END;
                $$;

                CREATE TRIGGER verification_append_only
                BEFORE UPDATE OR DELETE ON claims_verificationlog
                FOR EACH STATEMENT EXECUTE FUNCTION claims_reject_verification_mutation();
            """,
            reverse_sql="""
                DROP TRIGGER verification_append_only ON claims_verificationlog;
                DROP FUNCTION claims_reject_verification_mutation();
                DROP TRIGGER verification_actor_guard ON claims_verificationlog;
                DROP FUNCTION claims_validate_verification_actor();
            """,
        ),
    ]
