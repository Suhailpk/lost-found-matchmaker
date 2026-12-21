"""PostgreSQL 16 + OpenCLIP end-to-end API latency, DB query, memory & rate-limit smoke benchmark (Phase 4.15).

Runs strictly on disposable PG16 (`55444`) and writes output to gitignored
`experiments/private_outputs/phase_4_15_api_smoke_benchmark.json`.
"""
from __future__ import annotations

import json
import os
import resource
import statistics
import sys
import tempfile
import threading
import time
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-api-smoke-bench-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from db_safety import assert_disposable_test_database  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from benchmark_pretrained_models import _load_approved_calibration_data  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category  # noqa: E402
from matching.admission import reset_admission_state  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, clear_shared_encoders  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _stats(vals: list[float]) -> dict:
    s = sorted(vals)
    p95_idx = min(len(s) - 1, int(0.95 * len(s)))
    return {
        "n": len(vals),
        "median_ms": round(statistics.median(vals), 2),
        "mean_ms": round(statistics.mean(vals), 2),
        "p95_ms": round(s[p95_idx], 2),
        "max_ms": round(max(vals), 2),
    }


def _syn_wallet_bytes() -> bytes:
    im = Image.new("RGB", (224, 224), (242, 242, 242))
    ImageDraw.Draw(im).rectangle((56, 72, 168, 152), fill=(110, 65, 35))
    b = BytesIO()
    im.save(b, format="PNG")
    return b.getvalue()


def main() -> None:
    db_info = assert_disposable_test_database()
    cal_items, _ = _load_approved_calibration_data()
    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    clear_shared_encoders()
    reset_admission_state()

    import re, unicodedata

    def san(v: str) -> str:
        kept = "".join(ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " " for ch in v)
        return re.sub(r"\s+", " ", kept).strip()[:240]

    tag = f"bench_{int(time.time())}"
    staff = User.objects.create_user(f"bs_{tag}", f"bs_{tag}@example.test", "pw1234")
    admin = User.objects.create_user(f"ba_{tag}", f"ba_{tag}@example.test", "pw1234")
    owner = User.objects.create_user(f"bo_{tag}", f"bo_{tag}@example.test", "pw1234")
    other = User.objects.create_user(f"bx_{tag}", f"bx_{tag}@example.test", "pw1234")
    org = Organization.objects.create(
        name=f"API Smoke Org {tag}", slug=f"api-smoke-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
    )
    loc = org.locations.create(code="main", name="Main Desk", public_label="Campus Main Desk")
    m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
    org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
    org.staff_location_assignments.create(membership=m, location=loc, is_active=True)
    cat = Category.objects.create(code=f"cat_{tag}", name_en="Objects", name_ml="വസ്തുക്കൾ", is_active=True)

    with tempfile.TemporaryDirectory() as tmp:
        troot = Path(tmp)
        spool = troot / "matching-tmp"
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=troot / "items",
            PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "ev",
            MATCHING_API_ENABLED=True,
            MATCHING_ALLOW_PROVISIONAL_POLICY=True,
            MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
            MATCHING_QUERY_TEMP_ROOT=spool,
            MATCHING_RATE_LIMIT_PER_ACCOUNT=100,
            MATCHING_RATE_LIMIT_PER_IP=200,
            ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
        ):
            for it in cal_items:
                img_bytes = Path(it["image_path"]).read_bytes()
                fi = inv_services.receive_found_item(
                    actor=staff,
                    organization_id=org.pk,
                    category_id=cat.pk,
                    custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2),
                    found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en=san(it["description_en"]),
                    description_ml=san(it["description_ml"]),
                )
                r = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(img_bytes))
                p = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=r.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=p.pk, preview_token=p.preview_token)
                rev = publication.request_publication(
                    actor=staff, organization_id=org.pk, item_id=fi.public_id,
                    description_en=san(it["description_en"]), description_ml=san(it["description_ml"]),
                    sensitive=True, reviewed=True,
                )
                publication.publish(
                    actor=admin, organization_id=org.pk, item_id=fi.public_id,
                    revision=rev.revision, sensitive=True, reviewed=True,
                )
            refresh_embeddings_for_model(mv, num_threads=2)

            c = Client(enforce_csrf_checks=True)
            c.force_login(owner)
            c.defaults["HTTP_X_CSRFTOKEN"] = c.get("/api/v1/csrf/").json()["csrf_token"]
            loc_id = str(loc.public_id)
            img_b = Path(cal_items[0]["image_path"]).read_bytes()

            # 1. Cold API request (loads DualEncoder on first request)
            t0 = time.perf_counter()
            with CaptureQueriesContext(connection) as q_cold:
                r_cold = c.post(
                    "/api/v1/matching/search/",
                    {"mode": "text", "query_text": cal_items[0]["description_en"], "location_ids": [loc_id]},
                    content_type="application/json",
                )
            cold_ms = (time.perf_counter() - t0) * 1000.0
            assert r_cold.status_code == 200

            # 2. Warm requests per mode (n=5 each)
            warm_text_ms, warm_text_q = [], []
            for _ in range(5):
                t0 = time.perf_counter()
                with CaptureQueriesContext(connection) as q:
                    r = c.post(
                        "/api/v1/matching/search/",
                        {"mode": "text", "query_text": "black leather backpack red zip", "location_ids": [loc_id]},
                        content_type="application/json",
                    )
                warm_text_ms.append((time.perf_counter() - t0) * 1000.0)
                warm_text_q.append(len(q))
                assert r.status_code == 200

            warm_img_ms, warm_img_q = [], []
            for _ in range(5):
                t0 = time.perf_counter()
                with CaptureQueriesContext(connection) as q:
                    r = c.post(
                        "/api/v1/matching/search/",
                        {
                            "mode": "image",
                            "location_ids": loc_id,
                            "query_image": SimpleUploadedFile("q.jpg", img_b, content_type="image/jpeg"),
                        },
                    )
                warm_img_ms.append((time.perf_counter() - t0) * 1000.0)
                warm_img_q.append(len(q))
                assert r.status_code == 200

            warm_comb_ms, warm_comb_q = [], []
            for _ in range(5):
                t0 = time.perf_counter()
                with CaptureQueriesContext(connection) as q:
                    r = c.post(
                        "/api/v1/matching/search/",
                        {
                            "mode": "combined",
                            "query_text": san(cal_items[0]["description_en"]),
                            "location_ids": [loc_id],
                            "query_image": SimpleUploadedFile("c.jpg", img_b, content_type="image/jpeg"),
                        },
                    )
                warm_comb_ms.append((time.perf_counter() - t0) * 1000.0)
                warm_comb_q.append(len(q))
                assert r.status_code == 200

            # 3. Throttled (429) check before inference
            reset_admission_state()
            with override_settings(MATCHING_RATE_LIMIT_PER_ACCOUNT=1):
                r_first = c.post(
                    "/api/v1/matching/search/",
                    {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                assert r_first.status_code == 200
                t0 = time.perf_counter()
                r_429 = c.post(
                    "/api/v1/matching/search/",
                    {"mode": "text", "query_text": "wallet", "location_ids": [loc_id]},
                    content_type="application/json",
                )
                rate_429_ms = (time.perf_counter() - t0) * 1000.0
                assert r_429.status_code == 429

            peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
            leftovers = len(list(spool.iterdir()))

    out = {
        "db_identity": {k: v for k, v in db_info.items() if k != "server_version"},
        "gallery_items": len(cal_items),
        "cold_api_text_ms": round(cold_ms, 2),
        "cold_api_db_queries": len(q_cold),
        "warm_text": {**_stats(warm_text_ms), "db_queries": max(warm_text_q)},
        "warm_image": {**_stats(warm_img_ms), "db_queries": max(warm_img_q)},
        "warm_combined": {**_stats(warm_comb_ms), "db_queries": max(warm_comb_q)},
        "rate_limited_429_ms": round(rate_429_ms, 2),
        "peak_process_rss_mb": peak_rss_mb,
        "temp_spool_leftovers": leftovers,
    }
    out_path = PROJECT_ROOT / "experiments" / "private_outputs" / "phase_4_15_api_smoke_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
