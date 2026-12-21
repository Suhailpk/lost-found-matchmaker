from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("matching", "0002_item_embedding"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE matching_itemembedding
                ADD CONSTRAINT item_embedding_vector_shape_finite CHECK (
                    vector IS NULL OR (
                        array_ndims(vector) IS NOT DISTINCT FROM 1
                        AND array_lower(vector, 1) IS NOT DISTINCT FROM 1
                        AND array_length(vector, 1) IS NOT NULL
                        AND array_position(vector, NULL::double precision) IS NULL
                        AND NOT (
                            'NaN'::double precision = ANY(vector)
                            OR 'Infinity'::double precision = ANY(vector)
                            OR '-Infinity'::double precision = ANY(vector)
                        )
                    )
                );

                CREATE FUNCTION matching_guard_model_version_immutable() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'Registered EmbeddingModelVersion recipes are immutable'
                        USING ERRCODE = '42501', CONSTRAINT = 'embedding_model_version_immutable';
                END;
                $$;

                CREATE TRIGGER embedding_model_version_immutable_guard
                BEFORE UPDATE ON matching_embeddingmodelversion
                FOR EACH ROW EXECUTE FUNCTION matching_guard_model_version_immutable();

                CREATE FUNCTION matching_guard_item_embedding() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    expected_dim integer;
                BEGIN
                    IF NEW.vector IS NOT NULL THEN
                        SELECT dimensions INTO expected_dim
                        FROM matching_embeddingmodelversion
                        WHERE id = NEW.model_version_id;

                        IF expected_dim IS NULL OR array_length(NEW.vector, 1) IS DISTINCT FROM expected_dim THEN
                            RAISE EXCEPTION 'Embedding vector length must match model_version dimensions'
                                USING ERRCODE = '23514', CONSTRAINT = 'item_embedding_dimension_match';
                        END IF;

                        IF NOT EXISTS (
                            SELECT 1 FROM unnest(NEW.vector) AS elem WHERE abs(elem) > 1e-12
                        ) THEN
                            RAISE EXCEPTION 'Zero or near-zero embedding vectors are prohibited'
                                USING ERRCODE = '23514', CONSTRAINT = 'item_embedding_nonzero_vector';
                        END IF;
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER item_embedding_vector_guard
                BEFORE INSERT OR UPDATE OF vector, model_version_id ON matching_itemembedding
                FOR EACH ROW EXECUTE FUNCTION matching_guard_item_embedding();

                CREATE FUNCTION matching_guard_embedding_hold() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE
                    item_key bigint;
                    report_key bigint;
                BEGIN
                    SELECT found_item_id, lost_report_id
                    INTO item_key, report_key
                    FROM inventory_itemimage
                    WHERE id = OLD.image_id;

                    IF item_key IS NOT NULL THEN
                        PERFORM operations_lock_item_reports(item_key);
                    ELSIF report_key IS NOT NULL THEN
                        PERFORM id FROM inventory_lostreport WHERE id = report_key FOR NO KEY UPDATE;
                    END IF;

                    IF EXISTS (
                        SELECT 1 FROM operations_disputehold h WHERE h.released_at IS NULL AND (
                            h.found_item_id = item_key OR h.lost_report_id = report_key OR
                            h.lost_report_id IN (SELECT lost_report_id FROM claims_claim WHERE found_item_id = item_key) OR
                            h.found_item_id IN (SELECT found_item_id FROM claims_claim WHERE lost_report_id = report_key)
                        )
                    ) THEN
                        RAISE EXCEPTION 'An active dispute hold protects derived embedding records'
                            USING ERRCODE = '23514', CONSTRAINT = 'retention_active_dispute_hold';
                    END IF;
                    RETURN OLD;
                END;
                $$;

                CREATE TRIGGER item_embedding_dispute_hold_guard
                BEFORE DELETE ON matching_itemembedding
                FOR EACH ROW EXECUTE FUNCTION matching_guard_embedding_hold();
            """,
            reverse_sql="""
                DROP TRIGGER item_embedding_dispute_hold_guard ON matching_itemembedding;
                DROP FUNCTION matching_guard_embedding_hold();
                DROP TRIGGER item_embedding_vector_guard ON matching_itemembedding;
                DROP FUNCTION matching_guard_item_embedding();
                DROP TRIGGER embedding_model_version_immutable_guard ON matching_embeddingmodelversion;
                DROP FUNCTION matching_guard_model_version_immutable();
                ALTER TABLE matching_itemembedding DROP CONSTRAINT item_embedding_vector_shape_finite;
            """,
        ),
    ]
