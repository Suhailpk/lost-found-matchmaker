"""Disposable PostgreSQL 16 E2E real-OpenCLIP integration, migration reversal, and scale benchmark (Phase 4.10).

Executed via `.venv-ai/bin/python` against a disposable PostgreSQL 16 database.
Never modifies the normal local development database.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import tempfile
import time
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402


def _setup_django():
    django.setup()


def run_migration_reversal_and_preservation_check() -> dict:
    """Verify full migration -> create Phase 3 data -> reverse matching zero -> preserve -> reapply."""
    from django.contrib.auth import get_user_model
    from inventory.models import Category, FoundItem
    from organizations.models import Organization

    User = get_user_model()
    u = User.objects.create_user("mig_staff", "ms@example.test", "pass-1234")
    org = Organization.objects.create(name="MigOrg", slug="mig-org", status=Organization.Status.ACTIVE)
    loc = org.locations.create(code="m1", name="Desk 1", public_label="Desk 1")
    cat = Category.objects.create(code="mig_cat", name_en="Bag", name_ml="ബാഗ്", is_active=True)
    item = FoundItem.objects.create(
        organization=org,
        category=cat,
        custody_location=loc,
        found_location=loc,
        received_by=u,
        received_at=timezone.now(),
        description_en="Existing found item",
        status=FoundItem.Status.HELD,
    )

    # Reverse matching migrations back to zero
    call_command("migrate", "matching", "zero", verbosity=0)
    with connection.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE 'matching_%';"
        )
        tables_after_zero = [r[0] for r in cur.fetchall()]
    assert tables_after_zero == [], f"Matching tables still exist after reverse: {tables_after_zero}"
    assert FoundItem.objects.filter(pk=item.pk).exists(), "Existing Phase 3 FoundItem lost during matching reversal!"

    # Reapply all matching migrations
    call_command("migrate", "matching", verbosity=0)
    with connection.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE 'matching_%' ORDER BY table_name;"
        )
        tables_reapplied = [r[0] for r in cur.fetchall()]
    assert tables_reapplied == ["matching_embeddingmodelversion", "matching_itemembedding"]

    # Clean up test fixture records so scale benchmark starts cleanly
    item.delete()
    cat.delete()
    loc.delete()
    org.delete()
    u.delete()
    return {"reversed_tables": tables_after_zero, "reapplied_tables": tables_reapplied, "preserved_phase3": True}


def run_real_openclip_cli_e2e() -> dict:
    """Test real `manage.py refresh_embeddings` end-to-end with pinned OpenCLIP ViT-B/32."""
    from django.contrib.auth import get_user_model
    from django.test import override_settings
    from inventory import image_services, publication, services as inv_services
    from inventory.models import Category
    from organizations.models import Organization, OrganizationMembership
    from matching.embeddings import vectors_as_float32
    from matching.models import EmbeddingModelVersion, ItemEmbedding

    User = get_user_model()
    with tempfile.TemporaryDirectory() as media_tmp:
        media_path = Path(media_tmp)
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=media_path / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=media_path / "claim-evidence",
        ):
            staff = User.objects.create_user("e2e_staff", "e2e@example.test", "pass-1234")
            admin = User.objects.create_user("e2e_admin", "e2eadmin@example.test", "pass-1234")
            org = Organization.objects.create(
                name="E2EOrg", slug="e2e-org", status=Organization.Status.ACTIVE, public_catalog_enabled=True
            )
            loc = org.locations.create(code="e2e_desk", name="Help Desk", public_label="Central Help Desk")
            m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org.staff_location_assignments.create(membership=m, location=loc, is_active=True)
            cat = Category.objects.create(code="e2e_wallets", name_en="Wallet", name_ml="വാലറ്റ്", is_active=True)

            sample_img = (PROJECT_ROOT / "dataset/v01/sanitized/supplementary/wallets/ext-0010.jpg").read_bytes()
            item = inv_services.receive_found_item(
                actor=staff,
                organization_id=org.pk,
                category_id=cat.pk,
                custody_location_id=loc.pk,
                received_at=timezone.now() - timedelta(days=1),
                found_location_id=loc.pk,
                description_en="Brown leather wallet",
                description_ml="തവിട്ട് വാലറ്റ്",
            )
            raw = image_services.add_found_image(
                actor=staff, organization_id=org.pk, item_id=item.pk, source=BytesIO(sample_img)
            )
            prep = image_services.prepare_found_image_preview(
                actor=staff, organization_id=org.pk, image_id=raw.pk
            )
            img = image_services.approve_found_image(
                actor=staff, organization_id=org.pk, image_id=prep.pk, preview_token=prep.preview_token
            )
            rev = publication.request_publication(
                actor=staff,
                organization_id=org.pk,
                item_id=item.public_id,
                description_en="Brown leather wallet",
                description_ml="തവിട്ട് വാലറ്റ്",
                sensitive=False,
                reviewed=True,
            )
            publication.publish(
                actor=admin,
                organization_id=org.pk,
                item_id=item.public_id,
                revision=rev.revision,
                sensitive=True,
                reviewed=True,
            )

            out1 = StringIO()
            call_command("refresh_embeddings", "--threads", "2", stdout=out1)
            res1 = json.loads(out1.getvalue())
            assert res1["encoded_ready_count"] == 1

            # Second run must skip unchanged ready row!
            out2 = StringIO()
            call_command("refresh_embeddings", "--threads", "2", stdout=out2)
            res2 = json.loads(out2.getvalue())
            assert res2["already_ready_count"] == 1 and res2["encoded_ready_count"] == 0

            mv = EmbeddingModelVersion.objects.get(code=res1["recipe_code"])
            emb = ItemEmbedding.objects.get(image=img, model_version=mv)
            arr_f32 = vectors_as_float32([emb])
            norm = float((arr_f32[0] ** 2).sum() ** 0.5)
            assert emb.status == ItemEmbedding.Status.READY
            assert arr_f32.shape == (1, 512)
            assert abs(norm - 1.0) <= 1e-5
            return {
                "first_run": res1,
                "second_run_idempotent": res2,
                "stored_vector_shape": list(arr_f32.shape),
                "stored_l2_norm": round(norm, 7),
                "input_digest": emb.input_digest,
            }


def run_scale_benchmarks() -> list[dict]:
    """Benchmark PostgreSQL ArrayField insert/read/FP32 conversion/storage at 30, 100, 300 rows."""
    import uuid
    from django.contrib.auth import get_user_model
    from inventory.models import Category, FoundItem, ItemImage
    from matching.embeddings import register_model_version, vectors_as_float32
    from matching.models import ItemEmbedding
    from organizations.models import Organization

    User = get_user_model()
    mv, _ = register_model_version()
    # Clear existing embeddings so scale size measurements are exact.
    ItemEmbedding.objects.all().delete()

    staff = User.objects.create_user("bench_staff", "bench@example.test", "pass-1234")
    org = Organization.objects.create(name="BenchOrg", slug="bench-org", status=Organization.Status.ACTIVE)
    loc = org.locations.create(code="b1", name="Bench", public_label="Bench")
    cat = Category.objects.create(code="bench_cat", name_en="Item", name_ml="സാധനം", is_active=True)

    # Create 300 synthetic FoundItem + ItemImage rows once
    items = FoundItem.objects.bulk_create([
        FoundItem(
            organization=org,
            category=cat,
            custody_location=loc,
            found_location=loc,
            received_by=staff,
            received_at=timezone.now(),
            description_en=f"Bench item {i}",
        )
        for i in range(300)
    ])
    images = ItemImage.objects.bulk_create([
        ItemImage(
            found_item=items[i],
            position=0,
            original=f"original/{i:032x}.jpg",
        )
        for i in range(300)
    ])

    raw = [math.sin(k * 0.37 + 1.0) for k in range(512)]
    norm = math.sqrt(sum(x * x for x in raw))
    unit_vec = [x / norm for x in raw]
    digest = "c" * 64
    now = timezone.now()

    results = []
    for n in (30, 100, 300):
        ItemEmbedding.objects.all().delete()
        rows = [
            ItemEmbedding(
                image=images[i],
                model_version=mv,
                input_digest=digest,
                publication_revision=uuid.uuid4(),
                preview_token=uuid.uuid4(),
                vector=unit_vec,
                status=ItemEmbedding.Status.READY,
                generated_at=now,
                attempts=1,
            )
            for i in range(n)
        ]

        t0 = time.perf_counter()
        with CaptureQueriesContext(connection) as ctx_ins:
            ItemEmbedding.objects.bulk_create(rows)
        insert_ms = (time.perf_counter() - t0) * 1000.0

        # Warm one query, then measure read + FP32 conversion across 5 trials
        _ = list(ItemEmbedding.objects.filter(model_version=mv, status="ready").select_related("model_version"))
        read_times, conv_times = [], []
        for _ in range(5):
            tr0 = time.perf_counter()
            with CaptureQueriesContext(connection) as ctx_read:
                fetched = list(
                    ItemEmbedding.objects.filter(model_version=mv, status="ready").select_related("model_version")
                )
            read_times.append((time.perf_counter() - tr0) * 1000.0)
            tc0 = time.perf_counter()
            mat = vectors_as_float32(fetched)
            conv_times.append((time.perf_counter() - tc0) * 1000.0)
            assert mat.shape == (n, 512)

        with connection.cursor() as cur:
            cur.execute("ANALYZE matching_itemembedding;")
            cur.execute(
                """
                SELECT
                    pg_relation_size('matching_itemembedding'),
                    pg_indexes_size('matching_itemembedding'),
                    pg_total_relation_size('matching_itemembedding'),
                    COALESCE(AVG(pg_column_size(vector)), 0)::bigint
                FROM matching_itemembedding;
                """
            )
            table_bytes, index_bytes, total_bytes, avg_vec_col_bytes = cur.fetchone()

        results.append({
            "vectors": n,
            "insert_ms": round(insert_ms, 2),
            "insert_queries": len(ctx_ins),
            "read_mean_ms": round(statistics.mean(read_times), 2),
            "read_queries": len(ctx_read),
            "fp32_validate_convert_mean_ms": round(statistics.mean(conv_times), 2),
            "avg_pg_vector_column_bytes": int(avg_vec_col_bytes),
            "table_heap_bytes": int(table_bytes),
            "indexes_bytes": int(index_bytes),
            "total_relation_bytes": int(total_bytes),
        })
    return results


def main():
    _setup_django()
    mig_res = run_migration_reversal_and_preservation_check()
    e2e_res = run_real_openclip_cli_e2e()
    scale_res = run_scale_benchmarks()
    print(json.dumps({
        "migration_reversal": mig_res,
        "real_openclip_cli_e2e": e2e_res,
        "pg16_scale_benchmarks": scale_res,
    }, indent=2))


if __name__ == "__main__":
    main()
