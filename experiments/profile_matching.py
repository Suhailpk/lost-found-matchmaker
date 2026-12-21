"""Phase 4.17 CPU, Cold-Start, Thread-Count & PostgreSQL EXPLAIN ANALYZE Profiler.

Runs strictly against disposable PG16 (`55444`) and writes detailed traces to
gitignored `experiments/private_outputs/phase_4_17_profile_baseline.json`.
"""
from __future__ import annotations

import cProfile
import io
import json
import os
import pstats
import resource
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (PROJECT_ROOT, BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-p417-profile-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from experiments.db_safety import assert_disposable_test_database  # noqa: E402

DATASET_ROOT = PROJECT_ROOT / "dataset" / "v01"
POLICY_V4_16_PATH = BACKEND_DIR / "matching" / "config" / "thresholds_v4_16.json"
PRIVATE_OUT = EXPERIMENTS_DIR / "private_outputs" / "phase_4_17_profile_baseline.json"


def profile_cold_start_breakdown() -> dict:
    """Measure exact per-stage cold initialization in a fresh Python subprocess."""
    code = f"""
import json, os, resource, sys, time
from pathlib import Path
sys.path.insert(0, str(Path({str(PROJECT_ROOT)!r}) / "backend"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-cold-prof")
t0 = time.perf_counter()
import django
django.setup()
t_django = (time.perf_counter() - t0) * 1000.0

t1 = time.perf_counter()
import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer
t_imports = (time.perf_counter() - t1) * 1000.0

from matching.encoders import ModelRecipe, verify_recipe_artifacts
t2 = time.perf_counter()
recipe = ModelRecipe.from_json_file()
artifact_path = verify_recipe_artifacts(recipe)
t_sha = (time.perf_counter() - t2) * 1000.0

torch.set_num_threads(2)
t3 = time.perf_counter()
tok = AutoTokenizer.from_pretrained(str(artifact_path), local_files_only=True, trust_remote_code=False)
t_tok = (time.perf_counter() - t3) * 1000.0

t4 = time.perf_counter()
model = AutoModel.from_pretrained(str(artifact_path), local_files_only=True, trust_remote_code=False)
model.to("cpu")
model.eval()
t_model = (time.perf_counter() - t4) * 1000.0

t5 = time.perf_counter()
inp = tok(["black leather backpack"], return_tensors="pt", padding=True, truncation=True, max_length=77)
with torch.inference_mode():
    _ = model.get_text_features(**inp)
t_first_text = (time.perf_counter() - t5) * 1000.0

t6 = time.perf_counter()
px = torch.zeros((1, 3, 224, 224), dtype=torch.float32)
with torch.inference_mode():
    _ = model.get_image_features(pixel_values=px)
t_first_img = (time.perf_counter() - t6) * 1000.0

rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
print(json.dumps({{
    "django_setup_ms": round(t_django, 2),
    "ml_imports_ms": round(t_imports, 2),
    "artifact_sha256_verify_ms": round(t_sha, 2),
    "tokenizer_load_ms": round(t_tok, 2),
    "model_load_eval_ms": round(t_model, 2),
    "first_text_forward_ms": round(t_first_text, 2),
    "first_image_forward_ms": round(t_first_img, 2),
    "total_cold_text_ready_ms": round(t_django + t_imports + t_sha + t_tok + t_model + t_first_text, 2),
    "cold_process_rss_mb": rss_mb,
}}))
"""
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def benchmark_thread_counts(counts=(1, 2, 4)) -> list[dict]:
    """Compare CPU inference latency and RSS across thread counts in fresh isolated subprocesses."""
    img_path = str((DATASET_ROOT / "sanitized/queries/itm-0007_query_01.jpg").resolve())
    rows = []
    for n_thr in counts:
        code = f"""
import json, os, resource, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path({str(PROJECT_ROOT)!r}) / "backend"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["OMP_NUM_THREADS"] = {str(n_thr)!r}
os.environ["OPENBLAS_NUM_THREADS"] = {str(n_thr)!r}
os.environ["MKL_NUM_THREADS"] = {str(n_thr)!r}
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-thr-bench")
import django
django.setup()
import torch
torch.set_num_threads({n_thr})
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass
from matching.encoders import ModelRecipe, DualEncoder
enc = DualEncoder(ModelRecipe.from_json_file(), verify_checksums=True, num_threads={n_thr})
enc.num_threads = {n_thr}
t0 = time.perf_counter()
enc.ensure_loaded()
torch.set_num_threads({n_thr})
cold_ms = (time.perf_counter() - t0) * 1000.0
# Warmup
enc.encode_text("blue cap water bottle", use_alternatives=True)
raw_b = Path({img_path!r}).read_bytes()
enc.encode_image(raw_b)

t_lat, i_lat = [], []
for _ in range(12):
    ts = time.perf_counter()
    enc.encode_text("matte black wireless earbuds case", use_alternatives=True)
    t_lat.append((time.perf_counter() - ts) * 1000.0)
    ti = time.perf_counter()
    enc.encode_image(raw_b)
    i_lat.append((time.perf_counter() - ti) * 1000.0)

rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
print(json.dumps({{
    "threads": {n_thr},
    "cold_load_ms": round(cold_ms, 2),
    "text_median_ms": round(statistics.median(t_lat), 2),
    "text_p95_ms": round(sorted(t_lat)[min(len(t_lat)-1, int(0.95*(len(t_lat)-1)))], 2),
    "image_median_ms": round(statistics.median(i_lat), 2),
    "image_p95_ms": round(sorted(i_lat)[min(len(i_lat)-1, int(0.95*(len(i_lat)-1)))], 2),
    "combined_est_ms": round(statistics.median(t_lat) + statistics.median(i_lat), 2),
    "peak_rss_mb": rss_mb,
}}))
"""
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        rows.append(json.loads(proc.stdout.strip().splitlines()[-1]))
    return rows


def _extract_top_cprofile(prof: cProfile.Profile, limit: int = 18) -> list[dict]:
    ps = pstats.Stats(prof)
    entries = []
    total_tt = ps.total_tt or 1e-9
    for func_key, (cc, nc, tt, ct, _callers) in sorted(ps.stats.items(), key=lambda kv: kv[1][3], reverse=True)[:limit]:
        fname, line, fn_name = func_key
        short_file = fname.replace(str(PROJECT_ROOT) + "/", "").replace(str(Path(sys.executable).parents[1]) + "/lib/python3.12/site-packages/", "<venv>/")
        entries.append({
            "function": f"{short_file}:{line}({fn_name})",
            "ncalls": nc,
            "tottime_ms": round(tt * 1000.0, 2),
            "cumtime_ms": round(ct * 1000.0, 2),
            "cum_pct": round((ct / total_tt) * 100.0, 1),
        })
    return entries


def run_api_and_db_profile() -> dict:
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.db import connection
    from django.test import Client, override_settings
    from django.test.utils import CaptureQueriesContext
    from django.utils import timezone
    from experiments.benchmark_pretrained_models import _load_approved_calibration_data
    from inventory import image_services, publication, services as inv_services
    from inventory.authorization import public_found_items
    from inventory.models import Category, ItemImage
    from matching.admission import reset_admission_state
    from matching.embeddings import get_valid_ready_embeddings, refresh_embeddings_for_model, register_model_version
    from matching.encoders import ModelRecipe, clear_shared_encoders, get_shared_encoder
    from matching.hybrid import search_hybrid
    from matching.candidates import CandidateFilter
    from matching.models import ItemEmbedding
    from organizations.models import Organization, OrganizationMembership

    db_id = assert_disposable_test_database()
    User = get_user_model()
    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    cal_items, _ = _load_approved_calibration_data()
    tag = f"prof_{uuid.uuid4().hex[:6]}"
    staff = User.objects.create_user(f"ps_{tag}", f"ps_{tag}@example.test", "pw1234")
    admin = User.objects.create_user(f"pa_{tag}", f"pa_{tag}@example.test", "pw1234")
    user = User.objects.create_user(f"pu_{tag}", f"pu_{tag}@example.test", "pw1234")
    org = Organization.objects.create(name=f"ProfOrg {tag}", slug=f"prof-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True)
    loc = org.locations.create(code="main", name="Main Desk", public_label="Campus Desk")
    m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
    org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
    org.staff_location_assignments.create(membership=m, location=loc, is_active=True)
    cat = Category.objects.create(code=f"pcat_{tag}", name_en="Items", name_ml="വസ്തുക്കൾ", is_active=True)

    # Create 100 items cleanly by reusing approved calibration images across 10x variations for profiling
    with tempfile.TemporaryDirectory() as tmp:
        troot = Path(tmp)
        spool = troot / "spool"
        spool.mkdir(mode=0o700, parents=True, exist_ok=True)
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-ev",
            MATCHING_API_ENABLED=True,
            MATCHING_ALLOW_PROVISIONAL_POLICY=True,
            MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
            MATCHING_THRESHOLD_CONFIG_PATH=str(POLICY_V4_16_PATH),
            MATCHING_QUERY_TEMP_ROOT=spool,
            MATCHING_RATE_LIMIT_PER_ACCOUNT=500,
            MATCHING_RATE_LIMIT_PER_IP=1000,
            ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
        ):
            def _alpha(n: int) -> str:
                s = ""
                x = n
                while True:
                    s = chr(97 + (x % 26)) + s
                    x = x // 26 - 1
                    if x < 0:
                        return s

            import unicodedata, re
            def _clean_pub(v: str) -> str:
                kept = "".join(ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " " for ch in v)
                return re.sub(r"\s+", " ", kept).strip()[:200]

            img_bytes_list = [Path(it["image_path"]).read_bytes() for it in cal_items]
            for idx in range(100):
                base = cal_items[idx % len(cal_items)]
                raw_b = img_bytes_list[idx % len(cal_items)]
                tag_a = _alpha(idx)
                d_en = _clean_pub(f"{base['description_en']} itemlot {tag_a}")
                d_ml = _clean_pub(base["description_ml"])
                fi = inv_services.receive_found_item(
                    actor=staff, organization_id=org.pk, category_id=cat.pk, custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2), found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en=d_en,
                    description_ml=d_ml,
                )
                ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw_b))
                pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)
                rev = publication.request_publication(
                    actor=staff, organization_id=org.pk, item_id=fi.public_id,
                    description_en=d_en,
                    description_ml=d_ml, sensitive=True, reviewed=True,
                )
                publication.publish(
                    actor=admin, organization_id=org.pk, item_id=fi.public_id,
                    revision=rev.revision, sensitive=True, reviewed=True,
                )

            clear_shared_encoders()
            enc = get_shared_encoder(recipe=recipe, num_threads=2)
            enc.ensure_loaded()
            refresh_embeddings_for_model(mv, num_threads=2)

            # Warmup once
            reset_admission_state()
            c = Client(enforce_csrf_checks=True)
            c.force_login(user)
            c.defaults["HTTP_X_CSRFTOKEN"] = c.get("/api/v1/csrf/").json()["csrf_token"]
            query_img_b = (DATASET_ROOT / "sanitized/queries/itm-0007_query_01.jpg").read_bytes()

            c.post("/api/v1/matching/search/", {"mode": "text", "query_text": "black leather backpack", "location_ids": [str(loc.public_id)]}, content_type="application/json", HTTP_HOST="127.0.0.1")
            c.post("/api/v1/matching/search/", {"mode": "image", "location_ids": str(loc.public_id), "query_image": SimpleUploadedFile("q.jpg", query_img_b, content_type="image/jpeg")}, HTTP_HOST="127.0.0.1")

            # Stage timings via search_hybrid on 100 items
            h_text = search_hybrid(user, CandidateFilter(location_ids=[loc.public_id]), query_text="black leather backpack", mode="text", temp_root=spool)
            h_img = search_hybrid(user, CandidateFilter(location_ids=[loc.public_id]), image_source=query_img_b, mode="image", temp_root=spool)
            h_comb = search_hybrid(user, CandidateFilter(location_ids=[loc.public_id]), query_text="black leather backpack", image_source=query_img_b, mode="combined", temp_root=spool)

            # cProfile on API text, image, combined calls (100 items)
            prof_results = {}
            for mname, fn in [
                ("api_text_100", lambda: c.post("/api/v1/matching/search/", {"mode": "text", "query_text": "black leather backpack", "location_ids": [str(loc.public_id)]}, content_type="application/json", HTTP_HOST="127.0.0.1")),
                ("api_image_100", lambda: c.post("/api/v1/matching/search/", {"mode": "image", "location_ids": str(loc.public_id), "query_image": SimpleUploadedFile("q.jpg", query_img_b, content_type="image/jpeg")}, HTTP_HOST="127.0.0.1")),
                ("api_combined_100", lambda: c.post("/api/v1/matching/search/", {"mode": "combined", "query_text": "black leather backpack", "location_ids": [str(loc.public_id)], "query_image": SimpleUploadedFile("q.jpg", query_img_b, content_type="image/jpeg")}, HTTP_HOST="127.0.0.1")),
            ]:
                pr = cProfile.Profile()
                with CaptureQueriesContext(connection) as qctx:
                    pr.enable()
                    resp = fn()
                    pr.disable()
                assert resp.status_code == 200
                prof_results[mname] = {
                    "db_queries_count": len(qctx),
                    "db_total_sql_ms": round(sum(float(q.get("time", 0.0)) * 1000.0 for q in qctx), 2),
                    "top_cprofile_functions": _extract_top_cprofile(pr, limit=18),
                }

            # EXPLAIN ANALYZE on core SQL queries
            explain_plans = {}
            cand_qs = public_found_items().filter(custody_location__public_id__in=[loc.public_id]).select_related("category", "custody_location", "publication_review")
            emb_qs = get_valid_ready_embeddings(mv)
            for pname, qs_obj in [("select_candidates_100", cand_qs), ("get_valid_ready_embeddings_100", emb_qs)]:
                sql, params = qs_obj.query.sql_with_params()
                with connection.cursor() as cur:
                    cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}", params)
                    explain_plans[pname] = [row[0] for row in cur.fetchall()]

            stage_timings = {
                "hybrid_text_100": h_text.timings.__dict__,
                "hybrid_image_100": h_img.timings.__dict__,
                "hybrid_combined_100": h_comb.timings.__dict__,
            }

    return {
        "db_identity": {k: v for k, v in db_id.items() if k != "server_version"},
        "stage_timings_100_items": stage_timings,
        "api_profiles_100_items": prof_results,
        "explain_analyze": explain_plans,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Profile Phase 4.17 matching stages on disposable PG16.")
    parser.add_argument("--output", type=Path, default=PRIVATE_OUT)
    parser.add_argument("--api-only", action="store_true")
    args = parser.parse_args()

    out: dict[str, Any] = {}
    if not args.api_only:
        out["cold_start_breakdown"] = profile_cold_start_breakdown()
        out["thread_count_comparison"] = benchmark_thread_counts((1, 2, 4))
    api_db = run_api_and_db_profile()
    out["api_and_db_profile"] = api_db

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    if "cold_start_breakdown" in out:
        print("COLD_BREAKDOWN:", json.dumps(out["cold_start_breakdown"]))
    if "thread_count_comparison" in out:
        print("THREAD_COMPARISON:", json.dumps(out["thread_count_comparison"]))
    print("STAGE_TEXT_100:", json.dumps(api_db["stage_timings_100_items"]["hybrid_text_100"]))
    print("STAGE_COMB_100:", json.dumps(api_db["stage_timings_100_items"]["hybrid_combined_100"]))
    for k, v in api_db["api_profiles_100_items"].items():
        print(k, "db_queries=", v["db_queries_count"], "sql_ms=", v["db_total_sql_ms"], "top5=", [(x["function"], x["cumtime_ms"], x["cum_pct"]) for x in v["top_cprofile_functions"][:5]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
