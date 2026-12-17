from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0001_initial"),
    ]

    operations = [
        # Django tracks the ordinary ForeignKey fields and the referenced unique
        # pairs in 0001. These additional PostgreSQL constraints need no state
        # changes: each makes the assignment's organization agree with its parent.
        migrations.RunSQL(
            sql="""
                ALTER TABLE organizations_stafflocationassignment
                ADD CONSTRAINT assignment_membership_same_org
                    FOREIGN KEY (membership_id, organization_id)
                    REFERENCES organizations_organizationmembership (id, organization_id),
                ADD CONSTRAINT assignment_location_same_org
                    FOREIGN KEY (location_id, organization_id)
                    REFERENCES organizations_location (id, organization_id);
            """,
            reverse_sql="""
                ALTER TABLE organizations_stafflocationassignment
                    DROP CONSTRAINT assignment_location_same_org,
                    DROP CONSTRAINT assignment_membership_same_org;
            """,
        ),
    ]
