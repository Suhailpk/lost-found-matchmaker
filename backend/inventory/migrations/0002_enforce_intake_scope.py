from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [
        # Ordinary Django FK fields still own ORM joins and deletion behavior.
        migrations.RunSQL(
            sql="""
                ALTER TABLE inventory_foundreport
                    ADD CONSTRAINT found_report_intake_same_org
                        FOREIGN KEY (intake_location_id, organization_id)
                        REFERENCES organizations_location (id, organization_id),
                    ADD CONSTRAINT found_report_discovery_same_org
                        FOREIGN KEY (found_location_id, organization_id)
                        REFERENCES organizations_location (id, organization_id);

                ALTER TABLE inventory_founditem
                    ADD CONSTRAINT found_item_discovery_same_org
                        FOREIGN KEY (found_location_id, organization_id)
                        REFERENCES organizations_location (id, organization_id),
                    ADD CONSTRAINT found_item_custody_same_org
                        FOREIGN KEY (custody_location_id, organization_id)
                        REFERENCES organizations_location (id, organization_id),
                    ADD CONSTRAINT found_item_source_receipt
                        FOREIGN KEY (source_report_id, organization_id, received_by_id, received_at)
                        REFERENCES inventory_foundreport (id, organization_id, reviewed_by_id, received_at);
            """,
            reverse_sql="""
                ALTER TABLE inventory_founditem
                    DROP CONSTRAINT found_item_source_receipt,
                    DROP CONSTRAINT found_item_custody_same_org,
                    DROP CONSTRAINT found_item_discovery_same_org;

                ALTER TABLE inventory_foundreport
                    DROP CONSTRAINT found_report_discovery_same_org,
                    DROP CONSTRAINT found_report_intake_same_org;
            """,
        ),
    ]
