from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0001_operational_controls"),
        ("claims", "0007_operational_controls"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION operations_lock_item_reports(item_key bigint) RETURNS void
                LANGUAGE plpgsql AS $$
                BEGIN
                    PERFORM id FROM inventory_founditem WHERE id = item_key FOR NO KEY UPDATE;
                    PERFORM id FROM inventory_lostreport WHERE id IN (
                        SELECT lost_report_id FROM claims_claim WHERE found_item_id = item_key
                    ) ORDER BY id FOR NO KEY UPDATE;
                END;
                $$;

                CREATE FUNCTION operations_guard_hold() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF TG_OP = 'DELETE' THEN
                        RAISE EXCEPTION 'Dispute hold history cannot be deleted' USING ERRCODE = '42501';
                    END IF;
                    IF TG_OP = 'UPDATE' THEN
                        IF OLD.released_at IS NOT NULL OR NEW.released_at IS NULL OR
                            (OLD.id, OLD.public_id, OLD.found_item_id, OLD.lost_report_id, OLD.created_by_id, OLD.created_at)
                            IS DISTINCT FROM
                            (NEW.id, NEW.public_id, NEW.found_item_id, NEW.lost_report_id, NEW.created_by_id, NEW.created_at)
                        THEN
                            RAISE EXCEPTION 'Dispute hold history can only record a single release'
                                USING ERRCODE = '42501';
                        END IF;
                    ELSIF NEW.released_at IS NOT NULL THEN
                        RAISE EXCEPTION 'A dispute hold must start active' USING ERRCODE = '23514';
                    END IF;
                    IF NEW.found_item_id IS NOT NULL THEN
                        PERFORM operations_lock_item_reports(NEW.found_item_id);
                    ELSE
                        PERFORM id FROM inventory_lostreport WHERE id = NEW.lost_report_id FOR NO KEY UPDATE;
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER dispute_hold_history_guard
                BEFORE INSERT OR UPDATE OR DELETE ON operations_disputehold
                FOR EACH ROW EXECUTE FUNCTION operations_guard_hold();

                CREATE FUNCTION operations_guard_held_data() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    item_key bigint;
                    report_key bigint;
                BEGIN
                    IF TG_TABLE_NAME = 'claims_claimevidence' THEN
                        SELECT found_item_id INTO item_key FROM claims_claim WHERE id = OLD.claim_id;
                    ELSIF TG_TABLE_NAME = 'inventory_itemimage' THEN
                        item_key := OLD.found_item_id;
                        report_key := OLD.lost_report_id;
                    ELSE
                        report_key := OLD.id;
                    END IF;
                    IF item_key IS NOT NULL THEN
                        PERFORM operations_lock_item_reports(item_key);
                    ELSE
                        PERFORM id FROM inventory_lostreport WHERE id = report_key FOR NO KEY UPDATE;
                    END IF;

                    IF EXISTS (
                        SELECT 1 FROM operations_disputehold h WHERE h.released_at IS NULL AND (
                            h.found_item_id = item_key OR h.lost_report_id = report_key OR
                            h.lost_report_id IN (SELECT lost_report_id FROM claims_claim WHERE found_item_id = item_key) OR
                            h.found_item_id IN (SELECT found_item_id FROM claims_claim WHERE lost_report_id = report_key)
                        )
                    ) THEN
                        RAISE EXCEPTION 'An active dispute hold protects this record'
                            USING ERRCODE = '23514', CONSTRAINT = 'retention_active_dispute_hold';
                    END IF;
                    IF TG_OP = 'UPDATE' THEN
                        RETURN NEW;
                    END IF;
                    RETURN OLD;
                END;
                $$;

                CREATE TRIGGER evidence_dispute_hold_guard BEFORE DELETE ON claims_claimevidence
                FOR EACH ROW EXECUTE FUNCTION operations_guard_held_data();

                CREATE TRIGGER image_dispute_hold_guard BEFORE DELETE ON inventory_itemimage
                FOR EACH ROW EXECUTE FUNCTION operations_guard_held_data();

                CREATE TRIGGER lost_report_delete_hold_guard BEFORE DELETE ON inventory_lostreport
                FOR EACH ROW EXECUTE FUNCTION operations_guard_held_data();

                CREATE TRIGGER lost_report_redaction_hold_guard BEFORE UPDATE OF retention_redacted_at ON inventory_lostreport
                FOR EACH ROW WHEN (OLD.retention_redacted_at IS DISTINCT FROM NEW.retention_redacted_at)
                EXECUTE FUNCTION operations_guard_held_data();
            """,
            reverse_sql="""
                DROP TRIGGER lost_report_redaction_hold_guard ON inventory_lostreport;
                DROP TRIGGER lost_report_delete_hold_guard ON inventory_lostreport;
                DROP TRIGGER image_dispute_hold_guard ON inventory_itemimage;
                DROP TRIGGER evidence_dispute_hold_guard ON claims_claimevidence;
                DROP FUNCTION operations_guard_held_data();
                DROP TRIGGER dispute_hold_history_guard ON operations_disputehold;
                DROP FUNCTION operations_guard_hold();
                DROP FUNCTION operations_lock_item_reports(bigint);
            """,
        ),
    ]
