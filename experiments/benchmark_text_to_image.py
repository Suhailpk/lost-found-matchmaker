"""PostgreSQL 16 calibration, parity, and scaling benchmark for Phase 4.11 Text-to-Image Retrieval.

Runs strictly against an isolated disposable PostgreSQL 16 test database (`55444`) and
temporary private media storage. Never modifies the normal local development database (`55432`),
never touches held-out evaluation partitions, and never includes pending personal photos.
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import resource
import statistics
import sys
import tempfile
import time
import unicodedata
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-benchmark-secret-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

if os.environ.get("POSTGRES_PORT") == "55432":
    raise RuntimeError("Refusing to run benchmark against local dev PostgreSQL 55432!")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from benchmark_pretrained_models import _load_approved_calibration_data  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category, FoundItem, ItemImage  # noqa: E402
from inventory.test_item_images import picture  # noqa: E402
from matching.candidates import CandidateFilter, select_candidates  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version, vectors_as_float32  # noqa: E402
from matching.encoders import (  # noqa: E402
    EncodedTextEmbeddings,
    ModelRecipe,
    clear_shared_encoders,
    get_shared_encoder,
)
from matching.keywords import fit_keywords, score_keywords  # noqa: E402
from matching.models import ItemEmbedding  # noqa: E402
from matching.similarity import (  # noqa: E402
    cosine_similarity_matrix,
    cosine_similarity_pair,
    cosine_similarity_vector_vs_matrix,
)
from matching.text_image import search_text_to_image  # noqa: E402
from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREP_VERSION  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _summarize_latency(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(values)
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "mean_ms": round(statistics.mean(ordered), 2),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
    }


def _load_original_dataset_calibration_external_queries(ext_ids: set[str]) -> list[tuple[str, str, str | None]]:
    """Inspect ONLY original calibration queries mapped strictly to approved external calibration items."""
    root = PROJECT_ROOT / "dataset/v01"
    gt = {}
    with (root / "private_ground_truth/answers.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            exp = (row.get("expected_item_ids") or "").strip()
            gt[row["query_id"]] = exp if exp else None
    out = []
    with (root / "manifests/queries.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["partition"] == "calibration" and row["query_modality"] == "text":
                exp = gt.get(row["query_id"])
                if exp in ext_ids and row.get("search_description", "").strip():
                    out.append((row["language"], row["search_description"].strip(), exp))
    return out


def _sanitize_pub_text(value: str) -> str:
    kept = "".join(
        ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " "
        for ch in value
    )
    return re.sub(r"\s+", " ", kept).strip()[:240]


def _reset_bench_tables():
    ItemEmbedding.objects.all().delete()
    ItemImage.objects.all().delete()
    FoundItem.objects.all().delete()


def run_benchmark() -> dict:
    gallery, eval_queries = _load_approved_calibration_data()
    orig_cal_queries = _load_original_dataset_calibration_external_queries({g["item_id"] for g in gallery})

    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    run_tag = uuid.uuid4().hex[:8]

    with tempfile.TemporaryDirectory() as media_tmp:
        media_root = Path(media_tmp)
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=media_root / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=media_root / "claim-evidence",
        ):
            staff = User.objects.create_user(f"b_staff_{run_tag}", f"bs_{run_tag}@example.test", "pass-1234")
            admin = User.objects.create_user(f"b_admin_{run_tag}", f"ba_{run_tag}@example.test", "pass-1234")
            searcher = User.objects.create_user(f"b_user_{run_tag}", f"bu_{run_tag}@example.test", "pass-1234")

            org = Organization.objects.create(
                name=f"CalOrg {run_tag}",
                slug=f"cal-org-{run_tag}",
                status=Organization.Status.ACTIVE,
                public_catalog_enabled=True,
            )
            loc = org.locations.create(code="cal_desk", name="Calibration Desk", public_label="Campus Calibration Desk")
            m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

            categories = {}
            ext_to_pub_id = {}
            pub_to_ext_id = {}
            ext_to_db_img = {}
            ext_to_category = {}

            for item in gallery:
                cat_code = f"cal_{item['category']}_{run_tag}"
                if item["category"] not in categories:
                    categories[item["category"]] = Category.objects.create(
                        code=cat_code,
                        name_en=item["category"].replace("_", " ").title(),
                        name_ml=item["category"],
                        is_active=True,
                    )
                cat = categories[item["category"]]
                img_bytes = Path(item["image_path"]).read_bytes()

                fi = inv_services.receive_found_item(
                    actor=staff,
                    organization_id=org.pk,
                    category_id=cat.pk,
                    custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2),
                    found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en=item["description_en"],
                    description_ml=item["description_ml"],
                )
                raw = image_services.add_found_image(
                    actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(img_bytes)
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
                    item_id=fi.public_id,
                    description_en=_sanitize_pub_text(item["description_en"]),
                    description_ml=_sanitize_pub_text(item["description_ml"]),
                    sensitive=True,
                    reviewed=True,
                )
                publication.publish(
                    actor=admin,
                    organization_id=org.pk,
                    item_id=fi.public_id,
                    revision=rev.revision,
                    sensitive=True,
                    reviewed=True,
                )
                fi.refresh_from_db()
                ext_to_pub_id[item["item_id"]] = fi.public_id
                pub_to_ext_id[fi.public_id] = item["item_id"]
                ext_to_db_img[item["item_id"]] = img
                ext_to_category[item["item_id"]] = item["category"]

            # Cold-load encoder once & generate PostgreSQL embeddings via Phase 4.10 workflow
            encoder = get_shared_encoder(recipe=recipe, num_threads=2)
            encoder.ensure_loaded()
            cold_load_ms = round(float(encoder.cold_load_ms or 0.0), 2)
            # Warmup once outside timed run
            _ = encoder.encode_text("black backpack", use_alternatives=True)

            refresh_res = refresh_embeddings_for_model(mv, num_threads=2)

            # Compare DB embeddings vs re-encoding exact preview derivatives & vs Phase 4.9 .npz
            db_embs = list(ItemEmbedding.objects.filter(model_version=mv, status=ItemEmbedding.Status.READY).select_related("image", "model_version").order_by("image__found_item__public_id"))
            db_mat = vectors_as_float32(db_embs, expected_model_version=mv)
            fresh_preview_vecs = []
            for emb in db_embs:
                with emb.image.public_derivative.open("rb") as fh:
                    fresh_preview_vecs.append(encoder.encode_image(fh.read()).vector)
            fresh_preview_mat = np.stack(fresh_preview_vecs, axis=0)
            preview_roundtrip_max_diff = float(np.max(np.abs(db_mat - fresh_preview_mat)))

            npz_path = PROJECT_ROOT / "experiments/private_outputs/gallery_embeddings_clip_vit_b32.npz"
            npz_parity = {}
            if npz_path.exists():
                with np.load(npz_path, allow_pickle=False) as z:
                    npz_ids = [str(x) for x in z["image_ids"].tolist()]
                    npz_item_ids = [str(x) for x in z["item_ids"].tolist()]
                    npz_vecs = np.asarray(z["embeddings"], dtype=np.float32)
                by_ext = {item_id: npz_vecs[i] for i, item_id in enumerate(npz_item_ids)}
                cos_diffs = []
                for idx, emb in enumerate(db_embs):
                    ext_id = pub_to_ext_id[emb.image.found_item.public_id]
                    if ext_id in by_ext:
                        cos_diffs.append(cosine_similarity_pair(db_mat[idx], by_ext[ext_id], expected_dimensions=512))
                npz_parity = {
                    "compared_items": len(cos_diffs),
                    "min_cosine_db_preview_vs_phase49_sanitized": round(min(cos_diffs), 6) if cos_diffs else None,
                    "mean_cosine_db_preview_vs_phase49_sanitized": round(statistics.mean(cos_diffs), 6) if cos_diffs else None,
                }

            # Single vs vector-matrix vs batched-matrix numerical parity check
            q_sample = encoder.encode_text("brown leather folded wallet", use_alternatives=True)
            pair_scores = np.array(
                [cosine_similarity_pair(q_sample.primary_vector, db_mat[i], expected_dimensions=512) for i in range(db_mat.shape[0])],
                dtype=np.float32,
            )
            vec_mat_scores = cosine_similarity_vector_vs_matrix(q_sample.primary_vector, db_mat, expected_dimensions=512)
            full_mat_scores = cosine_similarity_matrix(q_sample.variant_vectors, db_mat, expected_dimensions=512)[0]
            scoring_parity = {
                "max_diff_pair_vs_vec_mat": float(np.max(np.abs(pair_scores - vec_mat_scores))),
                "max_diff_pair_vs_batched_mat": float(np.max(np.abs(pair_scores - full_mat_scores))),
            }

            # Identical candidate snapshot & TF-IDF index for fair side-by-side comparison
            filt = CandidateFilter(location_ids=[loc.public_id])
            snapshot = select_candidates(searcher, filt)
            kw_index = fit_keywords(snapshot)

            def evaluate_cohort(queries_list):
                methods_summary = {}
                for method_name in (
                    "clip_direct",
                    "clip_alternatives",
                    "tfidf_combined",
                    "tfidf_word",
                    "tfidf_char",
                    "literal_nfc",
                    "literal_raw",
                ):
                    pos_total = 0
                    neg_total = 0
                    top1 = 0
                    top3 = 0
                    rr_sum = 0.0
                    per_lang = {}
                    per_cat = {}
                    pos_top1_scores = []
                    neg_max_scores = []
                    failures = []
                    stage_timings = {
                        "candidate_filter_ms": [],
                        "preprocessing_ms": [],
                        "text_encoding_ms": [],
                        "db_retrieval_ms": [],
                        "checksum_validation_ms": [],
                        "similarity_scoring_ms": [],
                        "aggregation_ms": [],
                        "revalidation_ms": [],
                        "total_ms": [],
                    }
                    db_query_counts = []

                    for lang, qtext, expected_ext in queries_list:
                        if method_name in ("clip_direct", "clip_alternatives"):
                            use_alt = method_name == "clip_alternatives"
                            res = search_text_to_image(
                                searcher,
                                qtext,
                                filt,
                                use_alternatives=use_alt,
                                num_threads=2,
                            )
                            ranked_ext = [pub_to_ext_id[r.item_public_id] for r in res.ranked]
                            top_score = float(res.ranked[0].score) if res.ranked else 0.0
                            for k in stage_timings:
                                stage_timings[k].append(getattr(res.timings, k))
                            db_query_counts.append(res.timings.db_queries)
                        else:
                            kw_method = method_name.replace("tfidf_", "")
                            kres = score_keywords(qtext, kw_index, snapshot=snapshot, method=kw_method)
                            ranked_ext = [pub_to_ext_id[r.item_public_id] for r in kres.ranked]
                            top_score = float(kres.ranked[0].score) if kres.ranked else 0.0

                        if expected_ext is not None:
                            pos_total += 1
                            pos_top1_scores.append(top_score)
                            ls = per_lang.setdefault(lang, {"total": 0, "top1": 0, "top3": 0, "rr_sum": 0.0})
                            ls["total"] += 1
                            cat_key = ext_to_category[expected_ext]
                            cs = per_cat.setdefault(cat_key, {"total": 0, "top1": 0, "top3": 0, "rr_sum": 0.0})
                            cs["total"] += 1

                            rank_pos = ranked_ext.index(expected_ext) + 1 if expected_ext in ranked_ext else None
                            if rank_pos == 1:
                                top1 += 1
                                ls["top1"] += 1
                                cs["top1"] += 1
                            else:
                                failures.append({
                                    "lang": lang,
                                    "query": qtext,
                                    "expected": expected_ext,
                                    "predicted_top3": ranked_ext[:3],
                                    "rank": rank_pos,
                                    "top1_score": round(top_score, 4),
                                })
                            if rank_pos is not None and rank_pos <= 3:
                                top3 += 1
                                rr = 1.0 / rank_pos
                                rr_sum += rr
                                ls["top3"] += 1
                                ls["rr_sum"] += rr
                                cs["top3"] += 1
                                cs["rr_sum"] += rr
                        else:
                            neg_total += 1
                            neg_max_scores.append(top_score)

                    out = {
                        "pos_total": pos_total,
                        "neg_total": neg_total,
                        "top1_count": top1,
                        "top1_rate": round(top1 / pos_total, 4) if pos_total else 0.0,
                        "top1_wilson_95ci": _wilson_ci(top1, pos_total),
                        "top3_count": top3,
                        "top3_rate": round(top3 / pos_total, 4) if pos_total else 0.0,
                        "top3_wilson_95ci": _wilson_ci(top3, pos_total),
                        "mrr3": round(rr_sum / pos_total, 4) if pos_total else 0.0,
                        "pos_top1_scores": {
                            "min": round(min(pos_top1_scores), 4) if pos_top1_scores else None,
                            "mean": round(statistics.mean(pos_top1_scores), 4) if pos_top1_scores else None,
                            "median": round(statistics.median(pos_top1_scores), 4) if pos_top1_scores else None,
                            "max": round(max(pos_top1_scores), 4) if pos_top1_scores else None,
                        },
                        "neg_max_scores": {
                            "values": [round(s, 4) for s in neg_max_scores],
                            "min": round(min(neg_max_scores), 4) if neg_max_scores else None,
                            "mean": round(statistics.mean(neg_max_scores), 4) if neg_max_scores else None,
                            "median": round(statistics.median(neg_max_scores), 4) if neg_max_scores else None,
                            "max": round(max(neg_max_scores), 4) if neg_max_scores else None,
                        },
                        "per_language": {
                            k: {
                                "total": v["total"],
                                "top1": f"{v['top1']}/{v['total']}",
                                "top1_rate": round(v["top1"] / v["total"], 4),
                                "top3": f"{v['top3']}/{v['total']}",
                                "top3_rate": round(v["top3"] / v["total"], 4),
                                "mrr3": round(v["rr_sum"] / v["total"], 4),
                            }
                            for k, v in sorted(per_lang.items())
                        },
                        "per_category": {
                            k: {
                                "total": v["total"],
                                "top1": f"{v['top1']}/{v['total']}",
                                "top3": f"{v['top3']}/{v['total']}",
                                "mrr3": round(v["rr_sum"] / v["total"], 4),
                            }
                            for k, v in sorted(per_cat.items())
                        },
                        "failures": failures,
                    }
                    if method_name in ("clip_direct", "clip_alternatives"):
                        out["latency_breakdown"] = {k: _summarize_latency(v) for k, v in stage_timings.items()}
                        out["db_queries_per_search"] = sorted(set(db_query_counts))
                    methods_summary[method_name] = out
                return methods_summary

            # Enable query counting cleanly only for measuring DB queries on 1 run, then full timing pass
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(connection) as qctx_direct:
                _ = search_text_to_image(searcher, "brown leather folded wallet", filt, use_alternatives=False, num_threads=2)
            with CaptureQueriesContext(connection) as qctx_alt:
                _ = search_text_to_image(searcher, "തവിട്ട് ലെതർ വാലറ്റ്", filt, use_alternatives=True, num_threads=2)

            phase48_cohort_results = evaluate_cohort(eval_queries)
            orig_dataset_cal_results = (
                evaluate_cohort(orig_cal_queries) if orig_cal_queries else {"pos_total": 0, "note": "No calibration text queries matched"}
            )

            # Synthetic scaling benchmark at N = 30, 100, 300 gallery vectors in PG16
            # Uses realistic dense vectors + fast fixed text vector so DB & NumPy retrieval scale cleanly.
            scale_loc = org.locations.create(code="scale_desk", name="Scale Desk", public_label="Scale Campus Desk")
            org.staff_location_assignments.create(membership=m, location=scale_loc, is_active=True)
            scale_cat = Category.objects.create(code=f"scale_{run_tag}", name_en="Scale Item", name_ml="സാധനം", is_active=True)
            sample_jpg = picture(color=(60, 120, 180))
            fixed_q_vec = np.asarray(
                [math.sin(k * 0.23 + 0.5) for k in range(512)], dtype=np.float32
            )
            fixed_q_vec = fixed_q_vec / np.float32(np.linalg.norm(fixed_q_vec))

            def fast_text_enc(q, use_alt):
                return EncodedTextEmbeddings(
                    primary_vector=fixed_q_vec,
                    variant_vectors=np.stack([fixed_q_vec], axis=0),
                    variant_count=1,
                    was_truncated=(False,),
                    recipe_version=recipe.recipe_version,
                    recipe_code=mv.code,
                    model_name=mv.model_name,
                    model_revision=mv.model_revision,
                    text_preprocessing_version=TEXT_PREP_VERSION,
                    encoding_ms=0.1,
                    encoded_variants=(q,),
                )

            scale_results = []
            prev_n = 0
            for target_n in (30, 100, 300):
                for idx in range(prev_n, target_n):
                    fi = inv_services.receive_found_item(
                        actor=staff,
                        organization_id=org.pk,
                        category_id=scale_cat.pk,
                        custody_location_id=scale_loc.pk,
                        received_at=timezone.now() - timedelta(days=2),
                        found_location_id=scale_loc.pk,
                        description_en="Synthetic scale item",
                        description_ml="സാധനം",
                    )
                    raw = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(sample_jpg))
                    prep = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=raw.pk)
                    image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=prep.pk, preview_token=prep.preview_token)
                    rev = publication.request_publication(
                        actor=staff, organization_id=org.pk, item_id=fi.public_id,
                        description_en="Synthetic scale item", description_ml="സാധനം", sensitive=True, reviewed=True,
                    )
                    publication.publish(
                        actor=admin, organization_id=org.pk, item_id=fi.public_id,
                        revision=rev.revision, sensitive=True, reviewed=True,
                    )
                prev_n = target_n
                refresh_embeddings_for_model(
                    mv,
                    encode_fn=lambda b: [
                        float(x)
                        for x in (
                            lambda arr: (arr / np.linalg.norm(arr)).tolist()
                        )(np.asarray([math.sin(k * 0.41 + len(b)) for k in range(512)], dtype=np.float32))
                    ],
                )

                scale_filter = CandidateFilter(location_ids=[scale_loc.public_id])
                # Measure BOTH with live checksum verification (safe default) and without checksum I/O
                chk_totals, chk_db, chk_chk, chk_sim, chk_reval = [], [], [], [], []
                noch_totals = []
                for _ in range(5):
                    r_chk = search_text_to_image(
                        searcher, "synthetic scale item", scale_filter,
                        verify_checksums=True, text_encode_fn=fast_text_enc,
                    )
                    assert r_chk.scored_item_count == target_n
                    chk_totals.append(r_chk.timings.total_ms)
                    chk_db.append(r_chk.timings.db_retrieval_ms)
                    chk_chk.append(r_chk.timings.checksum_validation_ms)
                    chk_sim.append(r_chk.timings.similarity_scoring_ms)
                    chk_reval.append(r_chk.timings.revalidation_ms)

                    r_noch = search_text_to_image(
                        searcher, "synthetic scale item", scale_filter,
                        verify_checksums=False, text_encode_fn=fast_text_enc,
                    )
                    noch_totals.append(r_noch.timings.total_ms)

                with CaptureQueriesContext(connection) as qctx_scale:
                    _ = search_text_to_image(
                        searcher, "synthetic scale item", scale_filter,
                        verify_checksums=True, text_encode_fn=fast_text_enc,
                    )

                scale_results.append({
                    "gallery_vectors": target_n,
                    "db_queries_checksum_enabled": len(qctx_scale),
                    "with_live_checksum_mean_ms": round(statistics.mean(chk_totals), 2),
                    "db_retrieval_mean_ms": round(statistics.mean(chk_db), 2),
                    "checksum_validation_mean_ms": round(statistics.mean(chk_chk), 2),
                    "similarity_scoring_mean_ms": round(statistics.mean(chk_sim), 2),
                    "revalidation_mean_ms": round(statistics.mean(chk_reval), 2),
                    "without_checksum_io_mean_ms": round(statistics.mean(noch_totals), 2),
                })

            peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
            clear_shared_encoders()
            return {
                "gallery_items_count": len(gallery),
                "refresh_summary": refresh_res.__dict__,
                "cold_load_ms": cold_load_ms,
                "peak_process_rss_mb": peak_rss_mb,
                "captured_db_queries_per_search": {
                    "clip_direct_10_items": len(qctx_direct),
                    "clip_alternatives_10_items": len(qctx_alt),
                },
                "parity": {
                    "db_vector_vs_reencoded_preview_max_abs_diff": preview_roundtrip_max_diff,
                    "phase49_npz_comparison": npz_parity,
                    "scoring_single_vs_matrix": scoring_parity,
                },
                "phase48_calibration_cohort_32_queries": phase48_cohort_results,
                "original_dataset_calibration_external_queries": orig_dataset_cal_results,
                "pg16_retrieval_scale_synthetic": scale_results,
            }


def main():
    out = run_benchmark()
    out_path = PROJECT_ROOT / "experiments/private_outputs/phase_4_11_benchmark_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
