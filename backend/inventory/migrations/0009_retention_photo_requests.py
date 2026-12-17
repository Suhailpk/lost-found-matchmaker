from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0008_operational_controls")]

    operations = [
        migrations.AddField(
            model_name="itemimage",
            name="retention_requested",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddConstraint(
            model_name="itemimage",
            constraint=models.CheckConstraint(
                condition=models.Q(retention_requested=False) | models.Q(deletion_requested_at__isnull=False),
                name="item_image_retention_requires_request",
            ),
        ),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION inventory_guard_image_retention_source() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    IF OLD.deletion_requested_at IS NOT NULL THEN
                        RAISE EXCEPTION 'Image deletion request source is immutable' USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END;
                $$;
                CREATE TRIGGER image_retention_source_guard BEFORE UPDATE OF retention_requested ON inventory_itemimage
                FOR EACH ROW WHEN (OLD.retention_requested IS DISTINCT FROM NEW.retention_requested)
                EXECUTE FUNCTION inventory_guard_image_retention_source();
            """,
            reverse_sql="""
                DROP TRIGGER image_retention_source_guard ON inventory_itemimage;
                DROP FUNCTION inventory_guard_image_retention_source();
            """,
        ),
    ]
