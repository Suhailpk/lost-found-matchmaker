from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("inventory", "0005_item_images")]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION inventory_guard_item_image() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF TG_OP = 'DELETE' THEN
                        IF OLD.deletion_requested_at IS NULL THEN
                            RAISE EXCEPTION 'Request item image deletion before removing the row'
                                USING ERRCODE = '23514', CONSTRAINT = 'item_image_deletion_requested';
                        END IF;
                        RETURN OLD;
                    END IF;
                    IF OLD.found_item_id IS DISTINCT FROM NEW.found_item_id
                        OR OLD.lost_report_id IS DISTINCT FROM NEW.lost_report_id
                        OR OLD.original IS DISTINCT FROM NEW.original
                        OR (OLD.public_derivative <> '' AND OLD.public_derivative IS DISTINCT FROM NEW.public_derivative)
                        OR (OLD.deletion_requested_at IS NOT NULL AND OLD.deletion_requested_at IS DISTINCT FROM NEW.deletion_requested_at)
                    THEN
                        RAISE EXCEPTION 'The item image parent, stored files and committed deletion request are immutable'
                            USING ERRCODE = '23514', CONSTRAINT = 'item_image_immutable_links';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER item_image_guard
                BEFORE UPDATE OR DELETE ON inventory_itemimage
                FOR EACH ROW EXECUTE FUNCTION inventory_guard_item_image();
            """,
            reverse_sql="""
                DROP TRIGGER item_image_guard ON inventory_itemimage;
                DROP FUNCTION inventory_guard_item_image();
            """,
        ),
    ]
