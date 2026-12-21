"""Phase 4.17 Controlled Performance & Scaling Benchmark Suite (Before vs After).

Measures strictly on disposable PG16 (`55444`) under identical conditions:
  - Controlled pilot (23 real items) warm API requests (`n=20` per mode: text, image, combined, no_match).
  - Sequential repeated-request RSS memory trend (`n=30` sequential requests).
  - Gallery scaling benchmarks at `30`, `100`, and `300` gallery images (incl. multi-photo items).
  - Fresh-process genuine cold initialization (`n=2`).
  - Matching output parity capture & exact comparison across baseline vs optimized runs.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (PROJECT_ROOT, BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-p417-bench-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from experiments.db_safety import assert_disposable_test_database  # noqa: E402
from experiments.evaluation_metrics import summarize_latencies  # noqa: E402

DATASET_ROOT = PROJECT_ROOT / "dataset" / "v01"
POLICY_V4_16_PATH = BACKEND_DIR / "matching" / "config" / "thresholds_v4_16.json"
PRIVATE_DIR = EXPERIMENTS_DIR / "private_outputs"


def _stats_with_std(vals: list[float]) -> dict[str, Any]:
    base = summarize_latencies(vals)
    base["std_ms"] = round(statistics.stdev(vals), 2) if len(vals) >= 2 else 0.0
    return base


def _measure_cold_subprocesses(n_runs: int = 2, num_threads: int = 2) -> dict[str, Any]:
    vals_load, vals_enc, vals_tot, rss_vals = [], [], [], []
    for _ in range(n_runs):
        code = f"""
import json, os, resource, sys, time
from pathlib import Path
sys.path.insert(0, str(Path({str(PROJECT_ROOT)!r}) / "backend"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["OMP_NUM_THREADS"] = {str(num_threads)!r}
os.environ["OPENBLAS_NUM_THREADS"] = {str(num_threads)!r}
os.environ["MKL_NUM_THREADS"] = {str(num_threads)!r}
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-cold-bench")
import django
django.setup()
t0 = time.perf_counter()
from matching.encoders import ModelRecipe, get_shared_encoder
from matching.ranking import load_threshold_policy
pol = load_threshold_policy(config_path={str(POLICY_V4_16_PATH)!r})
enc = get_shared_encoder(recipe=ModelRecipe.from_json_file(), num_threads={num_threads})
enc.ensure_loaded()
t_load = (time.perf_counter() - t0) * 1000.0
t1 = time.perf_counter()
enc.encode_text("black leather backpack", use_alternatives=True)
t_enc = (time.perf_counter() - t1) * 1000.0
rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
print(json.dumps({{"load_ms": round(t_load, 2), "first_enc_ms": round(t_enc, 2), "total_ms": round(t_load + t_enc, 2), "rss_mb": rss_mb}}))
"""
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        d = json.loads(proc.stdout.strip().splitlines()[-1])
        vals_load.append(d["load_ms"])
        vals_enc.append(d["first_enc_ms"])
        vals_tot.append(d["total_ms"])
        rss_vals.append(d["rss_mb"])
    return {
        "n_runs": n_runs,
        "threads": num_threads,
        "load_ms": _stats_with_std(vals_load),
        "first_enc_ms": _stats_with_std(vals_enc),
        "total_cold_ms": _stats_with_std(vals_tot),
        "rss_mb_max": max(rss_vals),
    }


def _populate_gallery_scale(
    *,
    staff,
    admin,
    org,
    loc,
    categories: dict[str, Any],
    base_items: list[dict[str, Any]],
    target_images: int,
    mv,
    tag: str,
) -> dict[str, int]:
    """Populate `target_images` approved images (mixing 1-photo and multi-photo items cleanly)."""
    from django.utils import timezone
    from inventory import image_services, publication, services as inv_services
    from inventory.models import Category
    from matching.embeddings import refresh_embeddings_for_model

    import re, unicodedata

    def _clean_pub(v: str) -> str:
        kept = "".join(ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " " for ch in v)
        return re.sub(r"\s+", " ", kept).strip()[:200]

    def _alpha(n: int) -> str:
        s = ""
        x = n
        while True:
            s = chr(97 + (x % 26)) + s
            x = x // 26 - 1
            if x < 0:
                return s

    created_items = 0
    created_images = 0
    idx = 0
    while created_images < target_images:
        base = base_items[idx % len(base_items)]
        ck = base["category"]
        if ck not in categories:
            categories[ck] = Category.objects.create(code=f"s17_{ck}_{tag}", name_en=ck.replace("_", " ").title(), name_ml=ck, is_active=True)
        cat = categories[ck]

        desc_en = _clean_pub(base["description_en"]) if idx < len(base_items) else _clean_pub(f"{base['description_en']} variant {_alpha(idx)}")
        desc_ml = _clean_pub(base["description_ml"])
        fi = inv_services.receive_found_item(
            actor=staff, organization_id=org.pk, category_id=cat.pk, custody_location_id=loc.pk,
            received_at=timezone.now() - timedelta(days=2), found_location_id=loc.pk,
            found_on=(timezone.now() - timedelta(days=4)).date(),
            description_en=desc_en[:240], description_ml=desc_ml[:240],
        )
        # Every 4th synthetic item beyond real base gets 2 photos (multi-photo distinct-item testing)
        n_photos = 2 if (idx >= len(base_items) and idx % 4 == 0 and created_images + 2 <= target_images) else 1
        for p_idx in range(n_photos):
            ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(base["img_bytes"]))
            pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
            image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)
            created_images += 1
        rev = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=fi.public_id,
            description_en=desc_en[:200], description_ml=desc_ml[:200], sensitive=True, reviewed=True,
        )
        publication.publish(
            actor=admin, organization_id=org.pk, item_id=fi.public_id,
            revision=rev.revision, sensitive=True, reviewed=True,
        )
        created_items += 1
        idx += 1

    refresh_embeddings_for_model(mv, num_threads=2)
    return {"distinct_items": created_items, "gallery_images": created_images}


def run_benchmark(
    label: str, *, num_threads: int = 2, n_warm_pilot: int = 20,
    n_warm_scale: int = 10, scale_sizes: tuple[int, ...] = (30, 100, 300),
) -> dict[str, Any]:
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.db import connection
    from django.test import Client, override_settings
    from django.test.utils import CaptureQueriesContext
    from inventory import lost_reports
    from matching.admission import reset_admission_state
    from matching.candidates import CandidateFilter
    from matching.embeddings import register_model_version
    from matching.encoders import ModelRecipe, clear_shared_encoders, get_shared_encoder
    from matching.hybrid import search_hybrid
    from matching.ranking import load_threshold_policy, search_ranked
    from organizations.models import Organization, OrganizationMembership

    db_id = assert_disposable_test_database()
    User = get_user_model()
    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    pol = load_threshold_policy(config_path=POLICY_V4_16_PATH, require_final_frozen=False)

    # Load exact 23 pilot items cleanly
    with (DATASET_ROOT / "manifests" / "items.csv").open(encoding="utf-8") as f:
        items_rows = list(csv.DictReader(f))
    with (DATASET_ROOT / "manifests" / "images.csv").open(encoding="utf-8") as f:
        imgs_rows = list(csv.DictReader(f))
    gal_by_item = {
        im["item_id"]: im
        for im in imgs_rows
        if im["role"] in {"gallery", "supplementary_gallery"} and im["quarantine_status"] in {"active", "approved_pilot"}
    }
    base_items = []
    for it in items_rows:
        im = gal_by_item[it["item_id"]]
        base_items.append({
            "item_id": it["item_id"],
            "category": it["category"],
            "description_en": it["description_en"],
            "description_ml": it["description_ml"],
            "img_bytes": (DATASET_ROOT / im["sanitized_relative_path"]).read_bytes(),
        })

    q_img_bytes = (DATASET_ROOT / "sanitized/queries/itm-0007_query_01.jpg").read_bytes()
    cal_probe_queries = [
        ("text_en", "text", "black leather wallet folded", None),
        ("text_ml", "text", "നീല അടപ്പുള്ള പ്ലാസ്റ്റിക് കുപ്പി", None),
        ("text_manglish", "text", "karutha oneplus earbuds case", None),
        ("image_bottle", "image", None, q_img_bytes),
        ("combined_bottle", "combined", "transparent plastic bottle blue cap", q_img_bytes),
        ("no_match_text", "text", "silver Apple MacBook Air laptop stickers", None),
    ]

    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True).strip()
    policy_hash = subprocess.check_output(["sha256sum", str(POLICY_V4_16_PATH)], text=True).split()[0]

    cold_metrics = _measure_cold_subprocesses(n_runs=2, num_threads=num_threads)

    with tempfile.TemporaryDirectory() as tmp:
        troot = Path(tmp)
        spool = troot / "matching-spool"
        spool.mkdir(mode=0o700, parents=True, exist_ok=True)
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=troot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=troot / "claim-ev",
            MATCHING_API_ENABLED=True,
            MATCHING_ALLOW_PROVISIONAL_POLICY=True,
            MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
            MATCHING_THRESHOLD_CONFIG_PATH=str(POLICY_V4_16_PATH),
            MATCHING_QUERY_TEMP_ROOT=spool,
            MATCHING_RATE_LIMIT_PER_ACCOUNT=1000,
            MATCHING_RATE_LIMIT_PER_IP=2000,
            ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
        ):
            tag = f"b17_{uuid.uuid4().hex[:6]}"
            staff = User.objects.create_user(f"bs_{tag}", f"bs_{tag}@example.test", "pw1234")
            admin = User.objects.create_user(f"ba_{tag}", f"ba_{tag}@example.test", "pw1234")
            user = User.objects.create_user(f"bu_{tag}", f"bu_{tag}@example.test", "pw1234")

            # --- Part A: 23-Item Pilot Warm API Benchmark (n=20/mode) + Parity Reference + Memory Trend ---
            org23 = Organization.objects.create(name=f"Pilot23 {tag}", slug=f"p23-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True)
            loc23 = org23.locations.create(code="main", name="Main", public_label="Campus Main Desk")
            m23 = org23.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org23.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org23.staff_location_assignments.create(membership=m23, location=loc23, is_active=True)
            cats23: dict[str, Any] = {}
            scale23 = _populate_gallery_scale(staff=staff, admin=admin, org=org23, loc=loc23, categories=cats23, base_items=base_items, target_images=23, mv=mv, tag=f"{tag}_23")

            clear_shared_encoders()
            enc = get_shared_encoder(recipe=recipe, num_threads=num_threads)
            enc.ensure_loaded()
            reset_admission_state()

            c = Client(enforce_csrf_checks=True)
            c.force_login(user)
            c.defaults["HTTP_X_CSRFTOKEN"] = c.get("/api/v1/csrf/").json()["csrf_token"]

            # Warmup 2 requests (excluded from measured statistics)
            c.post("/api/v1/matching/search/", {"mode": "text", "query_text": "warmup backpack", "location_ids": [str(loc23.public_id)]}, content_type="application/json", HTTP_HOST="127.0.0.1")
            c.post("/api/v1/matching/search/", {"mode": "image", "location_ids": str(loc23.public_id), "query_image": SimpleUploadedFile("w.jpg", q_img_bytes, content_type="image/jpeg")}, HTTP_HOST="127.0.0.1")

            # Capture exact deterministic quality parity reference on calibration probes (using stable index positions `0..22`)
            import re as _re, unicodedata as _ud
            def _norm_desc(v: str) -> str:
                kept = "".join(ch if (ch in " .,-'()–" or _ud.category(ch)[0] in ("L", "M")) else " " for ch in v)
                return _re.sub(r"\s+", " ", kept).strip()[:25]

            pub_to_idx = {}
            from matching.candidates import select_candidates
            snap23 = select_candidates(user, CandidateFilter(location_ids=[loc23.public_id]))
            for cand in snap23.candidates:
                for bidx, bi in enumerate(base_items):
                    if cand.description_en.startswith(_norm_desc(bi["description_en"])):
                        pub_to_idx[str(cand.item_public_id)] = bi["item_id"]
                        break

            parity_refs = []
            for pname, pmode, qtxt, qb in cal_probe_queries:
                r = search_ranked(user, CandidateFilter(location_ids=[loc23.public_id]), query_text=qtxt, image_source=qb, mode=pmode, policy=pol, temp_root=spool, num_threads=num_threads)
                parity_refs.append({
                    "probe": pname,
                    "status": r.status,
                    "items": [pub_to_idx.get(str(s.item_public_id), str(s.item_public_id)) for s in r.suggestions],
                    "diag_top3": [
                        {
                            "item": pub_to_idx.get(str(d.item_public_id), str(d.item_public_id)),
                            "fused": round(float(d.fused_score), 6),
                            "accepted": bool(d.accepted),
                        }
                        for d in r.decision_diagnostics[:3]
                    ],
                })

            pilot_latencies: dict[str, list[float]] = {"text": [], "image": [], "combined": [], "no_match": []}
            pilot_db_counts: dict[str, list[int]] = {"text": [], "image": [], "combined": [], "no_match": []}
            rss_trend_mb: list[dict[str, Any]] = [{"step": 0, "rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)}]

            req_counter = 0
            for _rep in range(n_warm_pilot):
                for bucket, payload, kind in [
                    ("text", {"mode": "text", "query_text": "matte black OnePlus wireless earbuds", "location_ids": [str(loc23.public_id)]}, "json"),
                    ("image", {"mode": "image", "location_ids": str(loc23.public_id)}, "multipart"),
                    ("combined", {"mode": "combined", "query_text": "transparent plastic bottle blue cap", "location_ids": [str(loc23.public_id)]}, "multipart"),
                    ("no_match", {"mode": "text", "query_text": "silver Apple MacBook Air laptop stickers", "location_ids": [str(loc23.public_id)]}, "json"),
                ]:
                    t0 = time.perf_counter()
                    with CaptureQueriesContext(connection) as qctx:
                        if kind == "json":
                            resp = c.post("/api/v1/matching/search/", payload, content_type="application/json", HTTP_HOST="127.0.0.1")
                        else:
                            mp = {**payload, "query_image": SimpleUploadedFile("q.jpg", q_img_bytes, content_type="image/jpeg")}
                            resp = c.post("/api/v1/matching/search/", mp, HTTP_HOST="127.0.0.1")
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    assert resp.status_code == 200
                    pilot_latencies[bucket].append(elapsed)
                    pilot_db_counts[bucket].append(len(qctx))
                    req_counter += 1
                    if req_counter % 10 == 0:
                        rss_trend_mb.append({
                            "step": req_counter,
                            "rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
                        })

            # --- Part B: Scaling Benchmarks at 30, 100, and 300 Gallery Images ---
            scaling_results = {}
            for target_n in scale_sizes:
                org_s = Organization.objects.create(name=f"Scale{target_n} {tag}", slug=f"s{target_n}-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True)
                loc_s = org_s.locations.create(code="main", name="Main", public_label="Campus Scale Desk")
                m_s = org_s.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
                org_s.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
                org_s.staff_location_assignments.create(membership=m_s, location=loc_s, is_active=True)
                s_counts = _populate_gallery_scale(
                    staff=staff, admin=admin, org=org_s, loc=loc_s, categories={}, base_items=base_items,
                    target_images=target_n, mv=mv, tag=f"{tag}_{target_n}",
                )

                # Warmup 1 call per bucket at this scale
                c.post("/api/v1/matching/search/", {"mode": "text", "query_text": "wallet", "location_ids": [str(loc_s.public_id)]}, content_type="application/json", HTTP_HOST="127.0.0.1")
                c.post("/api/v1/matching/search/", {"mode": "image", "location_ids": str(loc_s.public_id), "query_image": SimpleUploadedFile("q.jpg", q_img_bytes, content_type="image/jpeg")}, HTTP_HOST="127.0.0.1")

                mode_lats: dict[str, list[float]] = {"text": [], "image": [], "combined": [], "no_match": []}
                mode_dbq: dict[str, list[int]] = {"text": [], "image": [], "combined": [], "no_match": []}
                for _rep in range(n_warm_scale):
                    for bucket, payload, kind in [
                        ("text", {"mode": "text", "query_text": "matte black OnePlus wireless earbuds", "location_ids": [str(loc_s.public_id)]}, "json"),
                        ("image", {"mode": "image", "location_ids": str(loc_s.public_id)}, "multipart"),
                        ("combined", {"mode": "combined", "query_text": "transparent plastic bottle blue cap", "location_ids": [str(loc_s.public_id)]}, "multipart"),
                        ("no_match", {"mode": "text", "query_text": "silver Apple MacBook Air laptop stickers", "location_ids": [str(loc_s.public_id)]}, "json"),
                    ]:
                        t0 = time.perf_counter()
                        with CaptureQueriesContext(connection) as qctx:
                            if kind == "json":
                                resp = c.post("/api/v1/matching/search/", payload, content_type="application/json", HTTP_HOST="127.0.0.1")
                            else:
                                mp = {**payload, "query_image": SimpleUploadedFile("q.jpg", q_img_bytes, content_type="image/jpeg")}
                                resp = c.post("/api/v1/matching/search/", mp, HTTP_HOST="127.0.0.1")
                        elapsed = (time.perf_counter() - t0) * 1000.0
                        assert resp.status_code == 200
                        # Verify multi-photo items never occupy multiple result slots!
                        ids_out = [r["item_id"] for r in resp.json()["results"]]
                        assert len(ids_out) == len(set(ids_out)) <= 3
                        mode_lats[bucket].append(elapsed)
                        mode_dbq[bucket].append(len(qctx))

                # Also record 1 detailed hybrid stage breakdown at this scale
                st_comb = search_hybrid(user, CandidateFilter(location_ids=[loc_s.public_id]), query_text="transparent plastic bottle blue cap", image_source=q_img_bytes, mode="combined", temp_root=spool).timings.__dict__
                scaling_results[str(target_n)] = {
                    **s_counts,
                    "latencies_ms": {k: _stats_with_std(v) for k, v in mode_lats.items()},
                    "mean_db_queries": {k: round(sum(v) / len(v), 2) for k, v in mode_dbq.items()},
                    "combined_stage_timings": st_comb,
                    "rss_after_scale_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
                }

            spool_leftovers = len(list(spool.iterdir()))

    return {
        "label": label,
        "git_commit": git_commit,
        "policy_sha256": policy_hash,
        "policy_version": pol.ranking_policy_version,
        "threads": num_threads,
        "db_identity": {k: v for k, v in db_id.items() if k != "server_version"},
        "cold_start": cold_metrics,
        "pilot_23_items": {
            **scale23,
            "n_warm_per_mode": n_warm_pilot,
            "latencies_ms": {k: _stats_with_std(v) for k, v in pilot_latencies.items()},
            "mean_db_queries": {k: round(sum(v) / len(v), 2) for k, v in pilot_db_counts.items()},
        },
        "rss_trend_80_requests": rss_trend_mb,
        "scaling": scaling_results,
        "parity_references": parity_refs,
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "temp_spool_leftovers": spool_leftovers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["baseline", "optimized"], required=True)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--pilot-only", action="store_true", help="Run the 23-item pilot without synthetic scaling.")
    args = parser.parse_args()

    res = run_benchmark(
        args.mode, num_threads=args.threads,
        scale_sizes=() if args.pilot_only else (30, 100, 300),
    )
    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PRIVATE_DIR / (
        f"phase_4_18_{args.mode}_pilot_smoke.json" if args.pilot_only
        else f"phase_4_17_{args.mode}_raw.json"
    )
    out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "mode": args.mode,
        "cold_total_ms": res["cold_start"]["total_cold_ms"]["median_ms"],
        "pilot_23_text_p50_p95": (res["pilot_23_items"]["latencies_ms"]["text"]["median_ms"], res["pilot_23_items"]["latencies_ms"]["text"]["p95_ms"]),
        "pilot_23_image_p50_p95": (res["pilot_23_items"]["latencies_ms"]["image"]["median_ms"], res["pilot_23_items"]["latencies_ms"]["image"]["p95_ms"]),
        "pilot_23_comb_p50_p95": (res["pilot_23_items"]["latencies_ms"]["combined"]["median_ms"], res["pilot_23_items"]["latencies_ms"]["combined"]["p95_ms"]),
        "pilot_23_dbq": res["pilot_23_items"]["mean_db_queries"],
        "scale_300_comb": (
            res["scaling"]["300"]["latencies_ms"]["combined"]["median_ms"],
            res["scaling"]["300"]["latencies_ms"]["combined"]["p95_ms"],
            res["scaling"]["300"]["mean_db_queries"]["combined"],
        ) if "300" in res["scaling"] else None,
        "peak_rss_mb": res["peak_rss_mb"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
