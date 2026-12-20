"""PostgreSQL 16 image-to-image parity, duplicate-guard, hard-negative & scale benchmark (Phase 4.12).

Runs strictly on disposable PostgreSQL 16 (`55444`) and temporary media storage.
Evaluates ONLY approved `licensed_external` calibration items and clearly labelled
synthetic diagnostics. Respects pending owner approvals on all 24 personal photos and
never accesses held-out partition records.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import resource
import statistics
import sys
import tempfile
import unicodedata
import uuid
from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-i2i-bench-secret-key")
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
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from benchmark_pretrained_models import _load_approved_calibration_data  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category  # noqa: E402
from inventory.test_item_images import picture  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version, vectors_as_float32  # noqa: E402
from matching.encoders import (  # noqa: E402
    EncodedImageEmbedding,
    ModelRecipe,
    clear_shared_encoders,
    get_shared_encoder,
)
from matching.image_image import (  # noqa: E402
    EvaluationPhotoRecord,
    check_evaluation_pair_independence,
    search_image_to_image,
)
from matching.image_preprocessing import PreprocessedImageMetadata  # noqa: E402
from matching.models import ItemEmbedding  # noqa: E402
from matching.similarity import cosine_similarity_matrix, cosine_similarity_pair  # noqa: E402
from organizations.models import Organization, OrganizationMembership  # noqa: E402

User = get_user_model()


def _sanitize_pub_text(value: str) -> str:
    kept = "".join(
        ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " "
        for ch in value
    )
    return re.sub(r"\s+", " ", kept).strip()[:240]


def _encode_pil(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _summarize_ms(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"mean_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(vals)
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "mean_ms": round(statistics.mean(ordered), 2),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
    }


def _audit_personal_permissions() -> dict:
    with (PROJECT_ROOT / "dataset/v01/manifests/owner_review_checklist.csv").open(encoding="utf-8") as f:
        checklist = list(csv.DictReader(f))
    with (PROJECT_ROOT / "dataset/v01/manifests/images.csv").open(encoding="utf-8") as f:
        imgs = [r for r in csv.DictReader(f) if r.get("source_type") != "licensed_public"]
    pending = sum(
        1
        for r in checklist
        if r.get("rights_status") == "pending" or r.get("privacy_reviewed") == "pending"
    )
    return {
        "total_personal_photos": len(imgs),
        "checklist_rows": len(checklist),
        "approved_count": len(checklist) - pending,
        "pending_count": pending,
        "real_multiview_evaluation_status": "pending_owner_confirmation",
        "personal_groups_count": len({r["item_id"] for r in checklist}),
        "calibration_personal_photos": sum(1 for r in imgs if r["partition"] == "calibration"),
        "heldout_personal_photos": sum(1 for r in imgs if r["partition"] == "heldout"),
        "unique_source_sha256": len({r["checksum_sha256"] for r in imgs}),
        "unique_dhash": len({r["dhash"] for r in imgs}),
    }


def run_benchmark() -> dict:
    perm_audit = _audit_personal_permissions()
    gallery, _ = _load_approved_calibration_data()
    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    run_tag = uuid.uuid4().hex[:8]

    # 1) Duplicate-source exclusion verification across synthetic lineage scenarios
    dup_checks = []
    ref_g = EvaluationPhotoRecord("img-1", "itm-1", "cap-1", "1" * 64, "2" * 64)
    for label, cand_q in [
        ("independent_capture", EvaluationPhotoRecord("img-2", "itm-1", "cap-2", "3" * 64, "4" * 64)),
        ("identical_image_id", EvaluationPhotoRecord("img-1", "itm-1", "cap-9", "3" * 64, "4" * 64)),
        ("same_capture_identity", EvaluationPhotoRecord("img-3", "itm-1", "cap-1", "3" * 64, "4" * 64)),
        ("identical_source_sha256", EvaluationPhotoRecord("img-4", "itm-1", "cap-9", "1" * 64, "4" * 64)),
        ("identical_derivative_sha256", EvaluationPhotoRecord("img-5", "itm-1", "cap-9", "3" * 64, "2" * 64)),
        ("derived_transformation", EvaluationPhotoRecord("img-6", "itm-1", "cap-9", "3" * 64, "4" * 64, "img-1")),
    ]:
        ok, reason = check_evaluation_pair_independence(cand_q, ref_g)
        dup_checks.append({"scenario": label, "accepted": ok, "reason": reason})

    with tempfile.TemporaryDirectory() as media_tmp:
        mroot = Path(media_tmp)
        temp_spool = mroot / "query_spool"
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=mroot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=mroot / "claim-evidence",
        ):
            staff = User.objects.create_user(f"bi_s_{run_tag}", f"bis_{run_tag}@example.test", "pw1234")
            admin = User.objects.create_user(f"bi_a_{run_tag}", f"bia_{run_tag}@example.test", "pw1234")
            searcher = User.objects.create_user(f"bi_u_{run_tag}", f"biu_{run_tag}@example.test", "pw1234")

            org = Organization.objects.create(
                name=f"I2I Bench {run_tag}", slug=f"i2i-bench-{run_tag}",
                status=Organization.Status.ACTIVE, public_catalog_enabled=True,
            )
            loc = org.locations.create(code="i2i_desk", name="I2I Desk", public_label="Campus Help Desk")
            m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

            categories = {}
            pub_to_ext = {}
            ext_to_cat = {}
            for item in gallery:
                if item["category"] not in categories:
                    categories[item["category"]] = Category.objects.create(
                        code=f"bi_{item['category']}_{run_tag}",
                        name_en=item["category"].replace("_", " ").title(),
                        name_ml=item["category"],
                        is_active=True,
                    )
                cat = categories[item["category"]]
                img_bytes = Path(item["image_path"]).read_bytes()
                fi = inv_services.receive_found_item(
                    actor=staff, organization_id=org.pk, category_id=cat.pk, custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2), found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en=item["description_en"], description_ml=item["description_ml"],
                )
                raw = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=io.BytesIO(img_bytes))
                prep = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=raw.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=prep.pk, preview_token=prep.preview_token)
                rev = publication.request_publication(
                    actor=staff, organization_id=org.pk, item_id=fi.public_id,
                    description_en=_sanitize_pub_text(item["description_en"]),
                    description_ml=_sanitize_pub_text(item["description_ml"]),
                    sensitive=True, reviewed=True,
                )
                publication.publish(
                    actor=admin, organization_id=org.pk, item_id=fi.public_id,
                    revision=rev.revision, sensitive=True, reviewed=True,
                )
                fi.refresh_from_db()
                pub_to_ext[fi.public_id] = item["item_id"]
                ext_to_cat[item["item_id"]] = item["category"]

            # Cold-load encoder once & embed all 10 PG16 gallery photos
            encoder = get_shared_encoder(recipe=recipe, num_threads=2)
            encoder.ensure_loaded()
            cold_load_ms = round(float(encoder.cold_load_ms or 0.0), 2)
            refresh_res = refresh_embeddings_for_model(mv, num_threads=2)

            db_embs = list(
                ItemEmbedding.objects.filter(model_version=mv, status=ItemEmbedding.Status.READY)
                .select_related("image", "image__found_item", "model_version")
                .order_by("id")
            )
            db_ext_order = [pub_to_ext[e.image.found_item.public_id] for e in db_embs]
            db_mat = vectors_as_float32(db_embs, expected_model_version=mv)

            # Warmup once
            _ = encoder.encode_image(Path(gallery[0]["image_path"]).read_bytes())

            # Parity vs offline preview re-encoding & same-category/cross-category pairwise matrix
            reenc_vecs = []
            for emb in db_embs:
                with emb.image.public_derivative.open("rb") as fh:
                    reenc_vecs.append(encoder.encode_image(fh.read()).vector)
            reenc_mat = np.stack(reenc_vecs, axis=0)
            preview_roundtrip_max_diff = float(np.max(np.abs(db_mat - reenc_mat)))

            pairwise_i2i = cosine_similarity_matrix(db_mat, db_mat, expected_dimensions=512)
            idx_by_ext = {eid: idx for idx, eid in enumerate(db_ext_order)}
            hard_negative_same_category = {
                "backpacks_ext0001_vs_ext0002": round(float(pairwise_i2i[idx_by_ext["ext-itm-0001"], idx_by_ext["ext-itm-0002"]]), 4),
                "powerbanks_ext0016_vs_ext0017": round(float(pairwise_i2i[idx_by_ext["ext-itm-0016"], idx_by_ext["ext-itm-0017"]]), 4),
            }
            cross_cat_scores = [
                float(pairwise_i2i[i, j])
                for i in range(len(db_ext_order))
                for j in range(len(db_ext_order))
                if i != j and ext_to_cat[db_ext_order[i]] != ext_to_cat[db_ext_order[j]]
            ]

            # 2) Clearly labelled synthetic transformation diagnostics across 10 external items
            #    (NEVER reported as independent same-object capture accuracy)
            filt = CandidateFilter(location_ids=[loc.public_id])
            synth_transforms = []
            stage_lists = {
                "candidate_filter_ms": [],
                "input_validation_ms": [],
                "image_preprocessing_ms": [],
                "query_encoding_ms": [],
                "db_retrieval_ms": [],
                "checksum_validation_ms": [],
                "similarity_scoring_ms": [],
                "aggregation_ms": [],
                "revalidation_ms": [],
                "cleanup_ms": [],
                "total_ms": [],
            }
            per_transform_hits = Counter()
            synth_pos_scores = []

            for g in gallery:
                with Image.open(g["image_path"]) as im:
                    rgb = im.convert("RGB")
                    w, h = rgb.size
                    crop_im = rgb.crop((w // 8, h // 8, 7 * w // 8, 7 * h // 8))
                    rot_im = rgb.rotate(15, expand=True, fillcolor=(245, 245, 245))
                    bright_im = ImageEnhance.Brightness(rgb).enhance(0.8)
                    variants = [
                        ("crop_75pct", _encode_pil(crop_im, fmt="JPEG")),
                        ("rotate_15deg", _encode_pil(rot_im, fmt="PNG")),
                        ("brightness_080", _encode_pil(bright_im, fmt="JPEG")),
                    ]
                    crop_im.close()
                    rot_im.close()
                    bright_im.close()

                for tname, tbytes in variants:
                    res = search_image_to_image(
                        searcher, tbytes, filt, temp_root=temp_spool, num_threads=2
                    )
                    assert list(temp_spool.iterdir()) == []
                    ranked_ext = [pub_to_ext[r.item_public_id] for r in res.ranked]
                    rank_pos = ranked_ext.index(g["item_id"]) + 1 if g["item_id"] in ranked_ext else None
                    per_transform_hits["total"] += 1
                    if rank_pos == 1:
                        per_transform_hits["top1"] += 1
                    if rank_pos is not None and rank_pos <= 3:
                        per_transform_hits["top3"] += 1
                        per_transform_hits["rr_sum"] += 1.0 / rank_pos
                    synth_pos_scores.append(float(res.ranked[0].score))
                    for k in stage_lists:
                        stage_lists[k].append(getattr(res.timings, k))
                    synth_transforms.append({
                        "item_id": g["item_id"],
                        "transform": tname,
                        "rank": rank_pos,
                        "top1_score": round(float(res.ranked[0].score), 4),
                        "predicted_top1": ranked_ext[0],
                    })

            with CaptureQueriesContext(connection) as qctx_real:
                _ = search_image_to_image(searcher, synth_transforms and variants[0][1], filt, temp_root=temp_spool, num_threads=2)

            # 3) Absent-object synthetic query negatives against the 10-item PG16 gallery
            absent_specs = [
                ("solid_red_square", (180, 40, 40)),
                ("solid_teal_circle", (20, 150, 160)),
                ("striped_yellow_card", (220, 190, 40)),
                ("dark_indigo_frame", (25, 30, 90)),
            ]
            absent_max_scores = []
            for label, rgb_col in absent_specs:
                im = Image.new("RGB", (224, 224), (245, 245, 245))
                draw = ImageDraw.Draw(im)
                draw.rectangle((48, 48, 176, 176), fill=rgb_col)
                q_bytes = _encode_pil(im, fmt="PNG")
                im.close()
                r_abs = search_image_to_image(searcher, q_bytes, filt, temp_root=temp_spool, num_threads=2)
                absent_max_scores.append({
                    "label": label,
                    "max_sim": round(float(r_abs.ranked[0].score), 4),
                    "top1_item": pub_to_ext[r_abs.ranked[0].item_public_id],
                })

            # 4) Synthetic PG16 scaling benchmark at N = 30, 100, 300 gallery vectors
            scale_loc = org.locations.create(code="i2i_scale_desk", name="Scale Desk", public_label="Scale Campus Desk")
            org.staff_location_assignments.create(membership=m, location=scale_loc, is_active=True)
            scale_cat = Category.objects.create(code=f"i2i_scale_{run_tag}", name_en="Scale Item", name_ml="സാധനം", is_active=True)
            sample_jpg = picture(color=(60, 120, 180))
            fixed_q_vec = np.asarray([math.sin(k * 0.29 + 0.7) for k in range(512)], dtype=np.float32)
            fixed_q_vec = fixed_q_vec / np.float32(np.linalg.norm(fixed_q_vec))

            def fast_img_enc(_path: Path) -> EncodedImageEmbedding:
                return EncodedImageEmbedding(
                    vector=fixed_q_vec,
                    metadata=PreprocessedImageMetadata(
                        input_digest="e" * 64, image_format="JPEG",
                        original_width=64, original_height=64,
                        oriented_width=64, oriented_height=64,
                        source_mode="RGB", had_alpha=False, had_exif_or_metadata=False,
                    ),
                    recipe_version=recipe.recipe_version,
                    recipe_code=mv.code,
                    model_name=mv.model_name,
                    model_revision=mv.model_revision,
                    preprocessing_ms=0.1,
                    encoding_ms=0.1,
                )

            scale_results = []
            prev_n = 0
            for target_n in (30, 100, 300):
                for _ in range(prev_n, target_n):
                    fi = inv_services.receive_found_item(
                        actor=staff, organization_id=org.pk, category_id=scale_cat.pk, custody_location_id=scale_loc.pk,
                        received_at=timezone.now() - timedelta(days=2), found_location_id=scale_loc.pk,
                        description_en="Synthetic scale item", description_ml="സാധനം",
                    )
                    raw = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=io.BytesIO(sample_jpg))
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
                    encode_fn=lambda b: (
                        lambda a: (a / np.linalg.norm(a)).tolist()
                    )(np.asarray([math.sin(k * 0.41 + len(b)) for k in range(512)], dtype=np.float32)),
                )

                scale_filter = CandidateFilter(location_ids=[scale_loc.public_id])
                totals, db_ts, chk_ts, sim_ts, rev_ts = [], [], [], [], []
                for _ in range(5):
                    r_sc = search_image_to_image(
                        searcher, sample_jpg, scale_filter, temp_root=temp_spool, image_encode_fn=fast_img_enc,
                    )
                    assert r_sc.scored_item_count == target_n
                    totals.append(r_sc.timings.total_ms)
                    db_ts.append(r_sc.timings.db_retrieval_ms)
                    chk_ts.append(r_sc.timings.checksum_validation_ms)
                    sim_ts.append(r_sc.timings.similarity_scoring_ms)
                    rev_ts.append(r_sc.timings.revalidation_ms)
                with CaptureQueriesContext(connection) as qctx_scale:
                    _ = search_image_to_image(
                        searcher, sample_jpg, scale_filter, temp_root=temp_spool, image_encode_fn=fast_img_enc,
                    )
                scale_results.append({
                    "gallery_vectors": target_n,
                    "db_queries": len(qctx_scale),
                    "total_mean_ms": round(statistics.mean(totals), 2),
                    "db_retrieval_mean_ms": round(statistics.mean(db_ts), 2),
                    "checksum_validation_mean_ms": round(statistics.mean(chk_ts), 2),
                    "similarity_scoring_mean_ms": round(statistics.mean(sim_ts), 2),
                    "revalidation_mean_ms": round(statistics.mean(rev_ts), 2),
                })

            peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
            clear_shared_encoders()
            total_s = per_transform_hits["total"]
            return {
                "personal_dataset_permissions": perm_audit,
                "duplicate_source_guard_checks": dup_checks,
                "approved_external_gallery_items": len(gallery),
                "refresh_summary": refresh_res.__dict__,
                "cold_load_ms": cold_load_ms,
                "peak_process_rss_mb": peak_rss_mb,
                "db_queries_per_real_search": len(qctx_real),
                "preview_roundtrip_max_abs_diff": preview_roundtrip_max_diff,
                "hard_negative_same_category_cosines": hard_negative_same_category,
                "cross_category_pairwise_cosines": {
                    "pairs": len(cross_cat_scores),
                    "min": round(min(cross_cat_scores), 4),
                    "mean": round(statistics.mean(cross_cat_scores), 4),
                    "median": round(statistics.median(cross_cat_scores), 4),
                    "max": round(max(cross_cat_scores), 4),
                },
                "synthetic_transformation_diagnostics": {
                    "note": "Derived synthetic crop/rotate/brightness transforms on approved external calibration items (NOT independent same-object multi-view accuracy).",
                    "total_queries": total_s,
                    "top1_count": per_transform_hits["top1"],
                    "top3_count": per_transform_hits["top3"],
                    "mrr3": round(per_transform_hits["rr_sum"] / total_s, 4),
                    "pos_top1_scores": {
                        "min": round(min(synth_pos_scores), 4),
                        "mean": round(statistics.mean(synth_pos_scores), 4),
                        "median": round(statistics.median(synth_pos_scores), 4),
                        "max": round(max(synth_pos_scores), 4),
                    },
                    "latency_breakdown": {k: _summarize_ms(v) for k, v in stage_lists.items()},
                    "misses": [r for r in synth_transforms if r["rank"] != 1],
                },
                "synthetic_absent_object_negatives": absent_max_scores,
                "pg16_retrieval_scale_synthetic": scale_results,
            }


def main():
    out = run_benchmark()
    out_path = PROJECT_ROOT / "experiments/private_outputs/phase_4_12_benchmark_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
