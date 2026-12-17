from django.db import migrations


def withdraw_unreviewed_listings(apps, schema_editor):
    # Previous listings have no trusted reviewed projection. Keep custody and claim history.
    apps.get_model("inventory", "FoundItem").objects.using(schema_editor.connection.alias).filter(
        status="listed",
    ).update(status="held")


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0010_found_item_publication"),
        ("claims", "0007_operational_controls"),
    ]

    operations = [
        migrations.RunPython(withdraw_unreviewed_listings, withdraw_unreviewed_listings),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION inventory_guard_listed_item() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NEW.status <> 'listed' THEN
                        RETURN NEW;
                    END IF;
                    IF TG_OP = 'UPDATE' AND OLD.status = 'listed' THEN
                        IF (OLD.organization_id, OLD.custody_location_id, OLD.category_id, OLD.source_report_id)
                            IS DISTINCT FROM
                            (NEW.organization_id, NEW.custody_location_id, NEW.category_id, NEW.source_report_id)
                        THEN
                            RAISE EXCEPTION 'Unpublish before changing the custody site or publication category'
                                USING ERRCODE = '23514', CONSTRAINT = 'listed_item_scope_immutable';
                        END IF;
                        RETURN NEW;
                    END IF;
                    IF TG_OP = 'INSERT' OR OLD.status <> 'held' OR NOT EXISTS (
                        SELECT 1 FROM inventory_publicationreview r
                        JOIN inventory_category c ON c.id = r.category_id
                        JOIN organizations_location l ON l.id = r.custody_location_id
                        JOIN organizations_organization o ON o.id = l.organization_id
                        JOIN organizations_organizationmembership m
                          ON m.organization_id = o.id AND m.user_id = r.decided_by_id
                        JOIN accounts_user u ON u.id = m.user_id
                        WHERE r.item_id = NEW.id AND r.state = 'published'
                          AND r.category_id = NEW.category_id AND r.custody_location_id = NEW.custody_location_id
                          AND o.id = NEW.organization_id AND o.status = 'active' AND o.public_catalog_enabled
                          AND c.is_active AND l.is_active AND m.is_active AND u.is_active
                          AND r.location_label = l.public_label
                          AND (r.sensitive OR NOT c.publication_admin_required)
                          AND CASE WHEN r.sensitive THEN m.role = 'org_admin' ELSE EXISTS (
                              SELECT 1 FROM organizations_stafflocationassignment a
                              WHERE a.membership_id = m.id AND a.location_id = l.id AND a.is_active
                          ) END
                          AND r.preview_tokens = ARRAY(
                              SELECT i.preview_token FROM inventory_itemimage i
                              WHERE i.found_item_id = NEW.id AND i.visibility = 'public'
                                AND i.deletion_requested_at IS NULL AND i.public_derivative <> ''
                              ORDER BY i.preview_token
                          )
                          AND NOT EXISTS (
                              SELECT 1 FROM inventory_foundreport f
                              WHERE f.id = NEW.source_report_id AND f.reporter_id = u.id
                          )
                          AND NOT EXISTS (
                              SELECT 1 FROM claims_claim q WHERE q.found_item_id = NEW.id AND (
                                  q.status IN ('approved', 'fulfilled') OR
                                  (q.claimant_id = u.id AND q.status IN ('submitted', 'under_review'))
                              )
                          )
                    ) THEN
                        RAISE EXCEPTION 'Listing requires a current authorized publication review'
                            USING ERRCODE = '23514', CONSTRAINT = 'listed_item_requires_review';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER found_item_listing_guard
                BEFORE INSERT OR UPDATE ON inventory_founditem
                FOR EACH ROW EXECUTE FUNCTION inventory_guard_listed_item();

                CREATE FUNCTION inventory_invalidate_publication() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    UPDATE inventory_publicationreview SET state = 'invalidated', updated_at = statement_timestamp()
                    WHERE item_id = OLD.id AND state IN ('published', 'pending');
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER publication_invalidate_item_changes
                AFTER UPDATE OF status, custody_location_id, category_id ON inventory_founditem
                FOR EACH ROW WHEN (
                    (OLD.status = 'listed' AND NEW.status <> 'listed')
                    OR (OLD.status = 'held' AND NEW.status NOT IN ('held', 'listed'))
                    OR OLD.custody_location_id IS DISTINCT FROM NEW.custody_location_id
                    OR OLD.category_id IS DISTINCT FROM NEW.category_id
                ) EXECUTE FUNCTION inventory_invalidate_publication();

                CREATE FUNCTION inventory_guard_review_changes() RETURNS trigger LANGUAGE plpgsql AS $$
                DECLARE
                    item_status text;
                BEGIN
                    SELECT status INTO item_status FROM inventory_founditem WHERE id = OLD.item_id FOR NO KEY UPDATE;
                    IF item_status = 'listed' THEN
                        RAISE EXCEPTION 'Unpublish before changing the reviewed listing'
                            USING ERRCODE = '23514', CONSTRAINT = 'listed_item_review_immutable';
                    END IF;
                    IF TG_OP = 'DELETE' OR NEW.item_id <> OLD.item_id OR (OLD.sensitive AND NOT NEW.sensitive) THEN
                        RAISE EXCEPTION 'Publication review identity and sensitive classification are protected'
                            USING ERRCODE = '23514', CONSTRAINT = 'publication_review_history_guard';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER publication_review_guard
                BEFORE UPDATE OR DELETE ON inventory_publicationreview
                FOR EACH ROW EXECUTE FUNCTION inventory_guard_review_changes();

                CREATE FUNCTION inventory_guard_public_preview_changes() RETURNS trigger LANGUAGE plpgsql AS $$
                DECLARE
                    parent_id bigint;
                    item_status text;
                    had_public boolean := false;
                    has_public boolean := false;
                BEGIN
                    IF TG_OP <> 'INSERT' THEN
                        parent_id := OLD.found_item_id;
                        had_public := OLD.visibility = 'public' AND OLD.deletion_requested_at IS NULL;
                    END IF;
                    IF TG_OP <> 'DELETE' THEN
                        parent_id := NEW.found_item_id;
                        has_public := NEW.visibility = 'public' AND NEW.deletion_requested_at IS NULL;
                    END IF;
                    IF had_public IS DISTINCT FROM has_public OR
                        (had_public AND has_public AND OLD.preview_token IS DISTINCT FROM NEW.preview_token) THEN
                        SELECT status INTO item_status FROM inventory_founditem WHERE id = parent_id FOR NO KEY UPDATE;
                        IF item_status = 'listed' THEN
                            RAISE EXCEPTION 'Unpublish before changing approved previews'
                                USING ERRCODE = '23514', CONSTRAINT = 'listed_item_preview_immutable';
                        END IF;
                    END IF;
                    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER publication_preview_guard
                BEFORE INSERT OR UPDATE OR DELETE ON inventory_itemimage
                FOR EACH ROW EXECUTE FUNCTION inventory_guard_public_preview_changes();
            """,
            reverse_sql="""
                DROP TRIGGER publication_preview_guard ON inventory_itemimage;
                DROP FUNCTION inventory_guard_public_preview_changes();
                DROP TRIGGER publication_review_guard ON inventory_publicationreview;
                DROP FUNCTION inventory_guard_review_changes();
                DROP TRIGGER publication_invalidate_item_changes ON inventory_founditem;
                DROP FUNCTION inventory_invalidate_publication();
                DROP TRIGGER found_item_listing_guard ON inventory_founditem;
                DROP FUNCTION inventory_guard_listed_item();
            """,
        ),
    ]
