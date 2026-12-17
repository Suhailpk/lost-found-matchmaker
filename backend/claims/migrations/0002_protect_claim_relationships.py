from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("claims", "0001_initial"),
        ("inventory", "0007_lost_report_owner_key"),
    ]

    operations = [
        # Django keeps the ordinary foreign keys for ORM relationships.
        migrations.RunSQL(
            sql="""
                ALTER TABLE claims_claim
                    ADD CONSTRAINT claim_item_same_organization
                        FOREIGN KEY (found_item_id, organization_id)
                        REFERENCES inventory_founditem (id, organization_id),
                    ADD CONSTRAINT claim_lost_report_owned_by_claimant
                        FOREIGN KEY (lost_report_id, claimant_id)
                        REFERENCES inventory_lostreport (id, owner_id);

                CREATE FUNCTION claims_guard_claim_identity() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF OLD.organization_id IS DISTINCT FROM NEW.organization_id
                        OR OLD.found_item_id IS DISTINCT FROM NEW.found_item_id
                        OR OLD.claimant_id IS DISTINCT FROM NEW.claimant_id
                    THEN
                        RAISE EXCEPTION 'The claim organization, item and claimant are immutable'
                            USING ERRCODE = '23514', CONSTRAINT = 'claim_immutable_identity';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER claim_identity_guard
                BEFORE UPDATE OF organization_id, found_item_id, claimant_id ON claims_claim
                FOR EACH ROW EXECUTE FUNCTION claims_guard_claim_identity();

                CREATE FUNCTION claims_guard_evidence_identity() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF OLD.claim_id IS DISTINCT FROM NEW.claim_id
                        OR OLD.attachment IS DISTINCT FROM NEW.attachment
                    THEN
                        RAISE EXCEPTION 'The evidence claim and stored attachment are immutable'
                            USING ERRCODE = '23514', CONSTRAINT = 'claim_evidence_immutable_links';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER claim_evidence_identity_guard
                BEFORE UPDATE OF claim_id, attachment ON claims_claimevidence
                FOR EACH ROW EXECUTE FUNCTION claims_guard_evidence_identity();
            """,
            reverse_sql="""
                DROP TRIGGER claim_evidence_identity_guard ON claims_claimevidence;
                DROP FUNCTION claims_guard_evidence_identity();
                DROP TRIGGER claim_identity_guard ON claims_claim;
                DROP FUNCTION claims_guard_claim_identity();
                ALTER TABLE claims_claim
                    DROP CONSTRAINT claim_lost_report_owned_by_claimant,
                    DROP CONSTRAINT claim_item_same_organization;
            """,
        ),
    ]
