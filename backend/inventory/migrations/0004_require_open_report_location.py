from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("inventory", "0003_lost_reports")]

    operations = [
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM inventory_lostreport AS report
                        WHERE report.status = 'open' AND NOT EXISTS (
                            SELECT 1 FROM inventory_lostreportlocation
                            WHERE lost_report_id = report.id
                        )
                    ) THEN
                        RAISE EXCEPTION 'An open lost report requires at least one location'
                            USING ERRCODE = '23514', CONSTRAINT = 'lost_report_requires_location';
                    END IF;
                END;
                $$;

                CREATE FUNCTION inventory_check_open_report_location() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    report_id bigint;
                    report_status varchar;
                BEGIN
                    IF TG_TABLE_NAME = 'inventory_lostreportlocation' THEN
                        report_id := OLD.lost_report_id;
                        -- Write a new row version without changing business data. Competing
                        -- removals serialize here, even when they modify different links.
                        UPDATE inventory_lostreport SET updated_at = updated_at
                        WHERE id = report_id RETURNING status INTO report_status;
                    ELSE
                        report_id := NEW.id;
                        SELECT status INTO report_status
                        FROM inventory_lostreport WHERE id = report_id;
                    END IF;

                    IF report_status = 'open' AND NOT EXISTS (
                        SELECT 1 FROM inventory_lostreportlocation
                        WHERE lost_report_id = report_id
                    ) THEN
                        RAISE EXCEPTION 'An open lost report requires at least one location'
                            USING ERRCODE = '23514', CONSTRAINT = 'lost_report_requires_location';
                    END IF;
                    RETURN NULL;
                END;
                $$;

                CREATE CONSTRAINT TRIGGER lost_report_requires_location
                AFTER INSERT OR UPDATE OF status, id ON inventory_lostreport
                DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
                WHEN (NEW.status = 'open') EXECUTE FUNCTION inventory_check_open_report_location();

                CREATE CONSTRAINT TRIGGER lost_report_location_removal_preserves_open
                AFTER DELETE OR UPDATE OF lost_report_id ON inventory_lostreportlocation
                DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
                EXECUTE FUNCTION inventory_check_open_report_location();
            """,
            reverse_sql="""
                DROP TRIGGER lost_report_location_removal_preserves_open ON inventory_lostreportlocation;
                DROP TRIGGER lost_report_requires_location ON inventory_lostreport;
                DROP FUNCTION inventory_check_open_report_location();
            """,
        ),
    ]
