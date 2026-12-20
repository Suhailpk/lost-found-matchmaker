"""PostgreSQL 16 calibration, fusion ablation, hard-negative & scale benchmark (Phase 4.13).

Runs strictly against an isolated disposable PostgreSQL 16 (`55444`) test DB and
temporary private media storage. Verifies DB identity via `assert_disposable_test_database()`,
excludes all 24 pending personal photos via `audit_personal_dataset_permissions()`, never
touches `heldout` partitions, and labels synthetic image transforms clearly as synthetic
(never misrepresenting them as independent multi-view captures).
"""
from __future__ import annotations

import io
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
from io import BytesIO  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-hybrid-bench-secret-key")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from dataset_pipeline import audit_personal_dataset_permissions  # noqa: E402
from db_safety import assert_disposable_test_database  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from benchmark_pretrained_models import _load_approved_calibration_data  # noqa: E402
from benchmark_text_to_image import _load_original_dataset_calibration_external_queries  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category, FoundItem, ItemImage  # noqa: E402
from inventory.test_item_images import picture  # noqa: E402
from matching.candidates import CandidateFilter, select_candidates  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, clear_shared_encoders, get_shared_encoder  # noqa: E402
from matching.hybrid import (  # noqa: E402
    EXPERIMENTAL_WEIGHT_PRESETS,
    FusionConfig,
    NormalizationConfig,
    search_hybrid,
)
from matching.image_image import search_image_to_image  # noqa: E402
from matching.keywords import fit_keywords, score_keywords  # noqa: E402
from matching.models import ItemEmbedding  # noqa: E402
from matching.text_image import search_text_to_image  # noqa: E402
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


def _wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _summarize(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "min": 0.0, "max": 0.0}
    ordered = sorted(vals)
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "mean": round(statistics.mean(ordered), 4),
        "median": round(statistics.median(ordered), 4),
        "p95": round(ordered[p95_idx], 4),
        "min": round(ordered[0], 4),
        "max": round(ordered[-1], 4),
    }


def _make_synthetic_transforms(raw_bytes: bytes) -> list[tuple[str, bytes]]:
    with Image.open(io.BytesIO(raw_bytes)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        crop_im = rgb.crop((int(w * 0.12), int(h * 0.12), int(w * 0.88), int(h * 0.88)))
        rot_im = rgb.rotate(12, expand=True, fillcolor=(235, 235, 235))
        bright_im = ImageEnhance.Brightness(rgb).enhance(1.18)
        return [
            ("crop_center_76pct", _encode_pil(crop_im, "PNG")),
            ("rotate_12deg", _encode_pil(rot_im, "JPEG")),
            ("bright_118pct", _encode_pil(bright_im, "PNG")),
        ]


def _make_absent_shapes() -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    specs = [
        ("solid_red_square", (200, 30, 30), "rect"),
        ("solid_teal_circle", (20, 145, 145), "ellipse"),
        ("striped_yellow_card", (220, 195, 30), "stripes"),
        ("dark_indigo_frame", (35, 35, 110), "frame"),
    ]
    for label, col, kind in specs:
        im = Image.new("RGB", (256, 256), (242, 242, 242))
        d = ImageDraw.Draw(im)
        if kind == "rect":
            d.rectangle((56, 56, 200, 200), fill=col)
        elif kind == "ellipse":
            d.ellipse((48, 48, 208, 208), fill=col)
        elif kind == "stripes":
            for x in range(20, 240, 36):
                d.rectangle((x, 40, x + 18, 216), fill=col)
        else:
            d.rectangle((36, 36, 220, 220), outline=col, width=22)
        out.append((label, _encode_pil(im, "PNG")))
    return out


def _eval_rank_list(
    ranks_pos: list[int | None],
    lang_list: list[str],
    neg_scores: list[float],
    latencies_ms: list[float],
) -> dict:
    n_pos = len(ranks_pos)
    top1 = sum(1 for r in ranks_pos if r == 1)
    top3 = sum(1 for r in ranks_pos if r is not None and r <= 3)
    mrr3 = statistics.mean([(1.0 / r) if (r is not None and r <= 3) else 0.0 for r in ranks_pos]) if n_pos else 0.0
    # Single ground-truth target per query => AP == RR (untruncated full rank RR, or AP@3 == MRR@3)
    map_full = statistics.mean([(1.0 / r) if r is not None else 0.0 for r in ranks_pos]) if n_pos else 0.0
    coverage = sum(1 for r in ranks_pos if r is not None) / n_pos if n_pos else 0.0
    by_lang: dict[str, dict] = {}
    for lang in sorted(set(lang_list)):
        lranks = [r for l, r in zip(lang_list, ranks_pos) if l == lang]
        by_lang[lang] = {
            "n": len(lranks),
            "top1": sum(1 for r in lranks if r == 1),
            "top3": sum(1 for r in lranks if r is not None and r <= 3),
            "mrr3": round(
                statistics.mean([(1.0 / r) if (r is not None and r <= 3) else 0.0 for r in lranks]),
                4,
            ),
        }
    return {
        "n_pos": n_pos,
        "top1_count": top1,
        "top1_rate": round(top1 / n_pos, 4) if n_pos else 0.0,
        "top1_wilson_95": list(_wilson_ci(top1, n_pos)),
        "top3_count": top3,
        "top3_rate": round(top3 / n_pos, 4) if n_pos else 0.0,
        "top3_wilson_95": list(_wilson_ci(top3, n_pos)),
        "mrr_at_3": round(mrr3, 4),
        "map_full": round(map_full, 4),
        "coverage_rate": round(coverage, 4),
        "by_language": by_lang,
        "negative_top1_scores": _summarize(neg_scores),
        "latency_ms": _summarize(latencies_ms),
    }


def run_benchmark() -> dict:
    db_identity = assert_disposable_test_database()
    perm_audit = audit_personal_dataset_permissions(PROJECT_ROOT / "dataset" / "v01")
    perm_audit_summary = {k: v for k, v in perm_audit.items() if k != "status_by_image_id"}

    gallery, eval_queries = _load_approved_calibration_data()
    orig_ext_queries = _load_original_dataset_calibration_external_queries({g["item_id"] for g in gallery})

    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    run_tag = uuid.uuid4().hex[:8]

    with tempfile.TemporaryDirectory() as media_tmp:
        mroot = Path(media_tmp)
        temp_spool = mroot / "query_spool"
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=mroot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=mroot / "claim-evidence",
        ):
            staff = User.objects.create_user(f"hb_s_{run_tag}", f"hbs_{run_tag}@example.test", "pw1234")
            admin = User.objects.create_user(f"hb_a_{run_tag}", f"hba_{run_tag}@example.test", "pw1234")
            searcher = User.objects.create_user(f"hb_u_{run_tag}", f"hbu_{run_tag}@example.test", "pw1234")
            org = Organization.objects.create(
                name=f"HybridCalOrg {run_tag}",
                slug=f"hybrid-cal-org-{run_tag}",
                status=Organization.Status.ACTIVE,
                public_catalog_enabled=True,
            )
            loc = org.locations.create(code="cal_hall", name="Cal Hall", public_label="Campus Calibration Hall")
            m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

            categories: dict[str, Category] = {}
            ext_to_pub: dict[str, uuid.UUID] = {}
            pub_to_ext: dict[uuid.UUID, str] = {}
            ext_raw_bytes: dict[str, bytes] = {}
            ext_transforms: dict[str, list[tuple[str, bytes]]] = {}

            for g in gallery:
                cat_key = g["category"]
                if cat_key not in categories:
                    categories[cat_key] = Category.objects.create(
                        code=f"cal_{cat_key}_{run_tag}",
                        name_en=cat_key.replace("_", " ").title(),
                        name_ml=cat_key,
                        is_active=True,
                    )
                cat = categories[cat_key]
                raw = Path(g["image_path"]).read_bytes()
                ext_raw_bytes[g["item_id"]] = raw
                ext_transforms[g["item_id"]] = _make_synthetic_transforms(raw)

                fi = inv_services.receive_found_item(
                    actor=staff,
                    organization_id=org.pk,
                    category_id=cat.pk,
                    custody_location_id=loc.pk,
                    received_at=timezone.now() - timedelta(days=2),
                    found_location_id=loc.pk,
                    found_on=(timezone.now() - timedelta(days=3)).date(),
                    description_en=g["description_en"],
                    description_ml=g["description_ml"],
                )
                raw_img = image_services.add_found_image(
                    actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw)
                )
                prep_img = image_services.prepare_found_image_preview(
                    actor=staff, organization_id=org.pk, image_id=raw_img.pk
                )
                image_services.approve_found_image(
                    actor=staff, organization_id=org.pk, image_id=prep_img.pk, preview_token=prep_img.preview_token
                )
                rev = publication.request_publication(
                    actor=staff,
                    organization_id=org.pk,
                    item_id=fi.public_id,
                    description_en=_sanitize_pub_text(g["description_en"]),
                    description_ml=_sanitize_pub_text(g["description_ml"]),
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
                ext_to_pub[g["item_id"]] = fi.public_id
                pub_to_ext[item_id_val := fi.public_id] = g["item_id"]
                _ = item_id_val

            clear_shared_encoders()
            encoder = get_shared_encoder(recipe=recipe, num_threads=2)
            encoder.ensure_loaded()
            cold_load_ms = float(encoder.cold_load_ms or 0.0)
            _ = encoder.encode_text("black backpack", use_alternatives=True)
            refresh_res = refresh_embeddings_for_model(mv, num_threads=2)

            filt = CandidateFilter(location_ids=[loc.public_id])
            snapshot = select_candidates(searcher, filt)
            kw_idx = fit_keywords(snapshot)

            pos_queries = [(lang, txt, tgt) for lang, txt, tgt in eval_queries if tgt is not None]
            neg_queries = [(lang, txt, tgt) for lang, txt, tgt in eval_queries if tgt is None]
            absent_imgs = _make_absent_shapes()

            # 1) Measure raw positive & negative score distributions per single signal
            pos_raw_tfidf, neg_raw_tfidf = [], []
            pos_raw_ti, neg_raw_ti = [], []
            pos_raw_ii, neg_raw_ii = [], []
            for idx_q, (lang, txt, tgt) in enumerate(eval_queries):
                kw_o = score_keywords(txt, kw_idx, method="combined", use_alternatives=True)
                ti_res = search_text_to_image(searcher, txt, filt, top_k=None)
                if tgt is not None:
                    tgt_pub = ext_to_pub[tgt]
                    pos_raw_tfidf.append(next((s.score for s in kw_o.scores if s.item_public_id == tgt_pub), 0.0))
                    pos_raw_ti.append(next((r.score for r in ti_res.ranked if r.item_public_id == tgt_pub), 0.0))
                    syn_bytes = ext_transforms[tgt][idx_q % 3][1]
                    ii_res = search_image_to_image(searcher, syn_bytes, filt, temp_root=temp_spool, top_k=None)
                    pos_raw_ii.append(next((r.score for r in ii_res.ranked if r.item_public_id == tgt_pub), 0.0))
                else:
                    neg_raw_tfidf.append(kw_o.ranked[0].score if kw_o.ranked else 0.0)
                    neg_raw_ti.append(ti_res.ranked[0].score if ti_res.ranked else 0.0)

            for _, ab_bytes in absent_imgs:
                ii_ab = search_image_to_image(searcher, ab_bytes, filt, temp_root=temp_spool, top_k=None)
                neg_raw_ii.append(ii_ab.ranked[0].score if ii_ab.ranked else 0.0)

            score_distributions = {
                "tfidf_positive": _summarize(pos_raw_tfidf),
                "tfidf_negative_top1": _summarize(neg_raw_tfidf),
                "clip_text_image_positive": _summarize(pos_raw_ti),
                "clip_text_image_negative_top1": _summarize(neg_raw_ti),
                "clip_image_image_synthetic_positive": _summarize(pos_raw_ii),
                "clip_image_image_negative_top1": _summarize(neg_raw_ii),
            }

            # 2) Mode A (Text-only) strategy comparison
            text_configs = {
                "tfidf_baseline": None,
                "clip_ti_baseline": None,
                "hybrid_text_equal_cal": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["equal_text"]),
                "hybrid_text_40_60_cal": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["text"]),
                "hybrid_text_60_40_cal": FusionConfig(strategy="weighted", weights={"tfidf": 0.60, "clip_text_image": 0.40}),
                "hybrid_text_40_60_identity": FusionConfig(
                    strategy="weighted",
                    weights=EXPERIMENTAL_WEIGHT_PRESETS["text"],
                    normalization=NormalizationConfig(method="identity"),
                ),
                "hybrid_text_40_60_affine": FusionConfig(
                    strategy="weighted",
                    weights=EXPERIMENTAL_WEIGHT_PRESETS["text"],
                    normalization=NormalizationConfig(method="affine_cosine"),
                ),
                "hybrid_text_rrf_60": FusionConfig(strategy="rrf", rrf_k=60),
            }

            mode_a_results = {}
            db_queries_hybrid_text = []
            for name, fcfg in text_configs.items():
                ranks, langs, negs, lats = [], [], [], []
                for lang, txt, tgt in eval_queries:
                    if name == "tfidf_baseline":
                        t0 = time.perf_counter()
                        out_kw = score_keywords(txt, kw_idx, method="combined", use_alternatives=True)
                        lat = (time.perf_counter() - t0) * 1000.0
                        ranked_ids = [r.item_public_id for r in out_kw.ranked]
                        top1_s = out_kw.ranked[0].score if out_kw.ranked else 0.0
                    elif name == "clip_ti_baseline":
                        res_ti = search_text_to_image(searcher, txt, filt, top_k=None)
                        lat = res_ti.timings.total_ms
                        ranked_ids = [r.item_public_id for r in res_ti.ranked]
                        top1_s = res_ti.ranked[0].score if res_ti.ranked else 0.0
                    else:
                        with CaptureQueriesContext(connection) as qctx:
                            res_h = search_hybrid(
                                searcher,
                                filt,
                                query_text=txt,
                                mode="text",
                                fusion_config=fcfg,
                                temp_root=temp_spool,
                                top_k=None,
                            )
                        db_queries_hybrid_text.append(len(qctx))
                        lat = res_h.timings.total_ms
                        ranked_ids = [r.item_public_id for r in res_h.ranked]
                        top1_s = res_h.ranked[0].final_score if res_h.ranked else 0.0

                    if tgt is not None:
                        tgt_pub = ext_to_pub[tgt]
                        rank_val = ranked_ids.index(tgt_pub) + 1 if tgt_pub in ranked_ids else None
                        ranks.append(rank_val)
                        langs.append(lang)
                    else:
                        negs.append(top1_s)
                    lats.append(lat)
                mode_a_results[name] = _eval_rank_list(ranks, langs, negs, lats)

            # Original dataset/v01 3 external calibration text queries check
            orig_ext_summary = []
            for lang, txt, tgt in orig_ext_queries:
                r_orig = search_hybrid(
                    searcher,
                    filt,
                    query_text=txt,
                    mode="text",
                    fusion_config=text_configs["hybrid_text_40_60_cal"],
                    temp_root=temp_spool,
                    top_k=None,
                )
                r_ids = [r.item_public_id for r in r_orig.ranked]
                t_pub = ext_to_pub[tgt]
                orig_ext_summary.append({
                    "language": lang,
                    "expected": tgt,
                    "rank": (r_ids.index(t_pub) + 1) if t_pub in r_ids else None,
                    "top1_score": round(r_orig.ranked[0].final_score, 4) if r_orig.ranked else 0.0,
                })

            # 3) Mode B (Image-only on synthetic transforms — NOT independent multi-view)
            ranks_b, langs_b, negs_b, lats_b = [], [], [], []
            db_queries_hybrid_img = []
            for idx_q, (lang, _, tgt) in enumerate(pos_queries):
                syn_bytes = ext_transforms[tgt][idx_q % 3][1]
                with CaptureQueriesContext(connection) as qctx:
                    res_b = search_hybrid(
                        searcher,
                        filt,
                        image_source=syn_bytes,
                        mode="image",
                        fusion_config=FusionConfig(strategy="weighted"),
                        temp_root=temp_spool,
                        top_k=None,
                    )
                db_queries_hybrid_img.append(len(qctx))
                r_ids = [r.item_public_id for r in res_b.ranked]
                t_pub = ext_to_pub[tgt]
                ranks_b.append((r_ids.index(t_pub) + 1) if t_pub in r_ids else None)
                langs_b.append(lang)
                lats_b.append(res_b.timings.total_ms)
            for _, ab_bytes in absent_imgs:
                res_ab = search_hybrid(
                    searcher,
                    filt,
                    image_source=ab_bytes,
                    mode="image",
                    fusion_config=FusionConfig(strategy="weighted"),
                    temp_root=temp_spool,
                    top_k=None,
                )
                negs_b.append(res_ab.ranked[0].final_score if res_ab.ranked else 0.0)
                lats_b.append(res_ab.timings.total_ms)
            mode_b_synthetic = _eval_rank_list(ranks_b, langs_b, negs_b, lats_b)

            # 4) Mode C (Combined text + synthetic transform image)
            combined_configs = {
                "combined_equal_33_33_33": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["equal_combined"]),
                "combined_default_25_30_45": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["combined"]),
                "combined_text_focused_50_25_25": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["text_focused_combined"]),
                "combined_image_focused_15_25_60": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["image_focused_combined"]),
                "combined_rrf_60": FusionConfig(strategy="rrf", rrf_k=60),
            }
            mode_c_results = {}
            db_queries_hybrid_comb = []
            for cname, fcfg in combined_configs.items():
                ranks_c, langs_c, negs_c, lats_c = [], [], [], []
                for idx_q, (lang, txt, tgt) in enumerate(pos_queries):
                    syn_bytes = ext_transforms[tgt][idx_q % 3][1]
                    with CaptureQueriesContext(connection) as qctx:
                        res_c = search_hybrid(
                            searcher,
                            filt,
                            query_text=txt,
                            image_source=syn_bytes,
                            mode="combined",
                            fusion_config=fcfg,
                            temp_root=temp_spool,
                            top_k=None,
                        )
                    db_queries_hybrid_comb.append(len(qctx))
                    r_ids = [r.item_public_id for r in res_c.ranked]
                    t_pub = ext_to_pub[tgt]
                    ranks_c.append((r_ids.index(t_pub) + 1) if t_pub in r_ids else None)
                    langs_c.append(lang)
                    lats_c.append(res_c.timings.total_ms)
                for idx_n, (_, ntxt, _) in enumerate(neg_queries):
                    ab_bytes = absent_imgs[idx_n % len(absent_imgs)][1]
                    res_nc = search_hybrid(
                        searcher,
                        filt,
                        query_text=ntxt,
                        image_source=ab_bytes,
                        mode="combined",
                        fusion_config=fcfg,
                        temp_root=temp_spool,
                        top_k=None,
                    )
                    negs_c.append(res_nc.ranked[0].final_score if res_nc.ranked else 0.0)
                    lats_c.append(res_nc.timings.total_ms)
                mode_c_results[cname] = _eval_rank_list(ranks_c, langs_c, negs_c, lats_c)

            # 5) Special edge diagnostics: incomplete text, irrelevant-word text, contradictory text+image
            diagnostic_cases = []
            special_probes = [
                ("incomplete_text", "text", "black case", None, "ext-itm-0014"),
                ("irrelevant_words_text", "text", "yesterday morning near main canteen table maybe white power bank please check", None, "ext-itm-0016"),
                ("contradictory_text_vs_img", "combined", "light green plain paperback book", ext_transforms["ext-itm-0016"][0][1], "ext-itm-0016"),
            ]
            for label, smode, stxt, simg, ref_id in special_probes:
                res_sp = search_hybrid(
                    searcher,
                    filt,
                    query_text=stxt,
                    image_source=simg,
                    mode=smode,
                    fusion_config=combined_configs["combined_default_25_30_45"] if smode == "combined" else text_configs["hybrid_text_40_60_cal"],
                    temp_root=temp_spool,
                    top_k=3,
                )
                diagnostic_cases.append({
                    "case": label,
                    "mode": smode,
                    "top3": [
                        {
                            "item_id": pub_to_ext.get(r.item_public_id, str(r.item_public_id)),
                            "final_score": round(r.final_score, 4),
                            "raw_scores": {k: (round(v, 4) if v is not None else None) for k, v in r.raw_scores.items()},
                        }
                        for r in res_sp.ranked
                    ],
                })

            # 6) Hard-negative same-category probe under combined & text modes
            hn_powerbank_txt_only = search_hybrid(
                searcher, filt, query_text="silver metal portable power bank USB port", mode="text",
                fusion_config=text_configs["hybrid_text_40_60_cal"], temp_root=temp_spool, top_k=5
            )
            hn_powerbank_comb = search_hybrid(
                searcher, filt, query_text="silver metal portable power bank USB port",
                image_source=ext_transforms["ext-itm-0017"][0][1], mode="combined",
                fusion_config=combined_configs["combined_default_25_30_45"], temp_root=temp_spool, top_k=5
            )
            hard_negative_analysis = {
                "ext0017_vs_ext0016_text_mode": [
                    (pub_to_ext[r.item_public_id], round(r.final_score, 4))
                    for r in hn_powerbank_txt_only.ranked
                    if pub_to_ext.get(r.item_public_id) in ("ext-itm-0017", "ext-itm-0016")
                ],
                "ext0017_vs_ext0016_combined_mode": [
                    (pub_to_ext[r.item_public_id], round(r.final_score, 4), {k: round(v, 4) for k, v in r.raw_scores.items() if v is not None})
                    for r in hn_powerbank_comb.ranked
                    if pub_to_ext.get(r.item_public_id) in ("ext-itm-0017", "ext-itm-0016")
                ],
            }

            # 6b) Multi-image aggregation fairness probe (3-photo item vs 1-photo items)
            multi_loc = org.locations.create(code="multi_hall", name="Multi Photo Hall", public_label="Multi Hall")
            org.staff_location_assignments.create(membership=m, location=multi_loc, is_active=True)
            multi_item = inv_services.receive_found_item(
                actor=staff,
                organization_id=org.pk,
                category_id=categories["power_banks"].pk,
                custody_location_id=multi_loc.pk,
                received_at=timezone.now() - timedelta(days=2),
                found_location_id=multi_loc.pk,
                found_on=(timezone.now() - timedelta(days=3)).date(),
                description_en="white rectangular power bank LED dots",
                description_ml="വെള്ള പവർ ബാങ്ക്",
            )
            # 1 matching powerbank photo + 2 distinct unrelated photos on the same item to show max vs mean vs top2_mean spread
            multi_photos = [
                ext_raw_bytes["ext-itm-0016"],
                ext_raw_bytes["ext-itm-0020"],  # book distraction photo
                absent_imgs[0][1],              # noisy shape photo
            ]
            for mp in multi_photos:
                ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=multi_item.pk, source=BytesIO(mp))
                pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)
            rev_multi = publication.request_publication(
                actor=staff,
                organization_id=org.pk,
                item_id=multi_item.public_id,
                description_en="white rectangular power bank LED dots",
                description_ml="വെള്ള പവർ ബാങ്ക്",
                sensitive=True,
                reviewed=True,
            )
            publication.publish(actor=admin, organization_id=org.pk, item_id=multi_item.public_id, revision=rev_multi.revision, sensitive=True, reviewed=True)
            single_item = inv_services.receive_found_item(
                actor=staff,
                organization_id=org.pk,
                category_id=categories["power_banks"].pk,
                custody_location_id=multi_loc.pk,
                received_at=timezone.now() - timedelta(days=2),
                found_location_id=multi_loc.pk,
                found_on=(timezone.now() - timedelta(days=3)).date(),
                description_en="silver metal portable power bank USB port",
                description_ml="വെള്ളി പവർ ബാങ്ക്",
            )
            ri2 = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=single_item.pk, source=BytesIO(ext_raw_bytes["ext-itm-0017"]))
            pi2 = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri2.pk)
            image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi2.pk, preview_token=pi2.preview_token)
            rev_single = publication.request_publication(
                actor=staff,
                organization_id=org.pk,
                item_id=single_item.public_id,
                description_en="silver metal portable power bank USB port",
                description_ml="വെള്ളി പവർ ബാങ്ക്",
                sensitive=True,
                reviewed=True,
            )
            publication.publish(actor=admin, organization_id=org.pk, item_id=single_item.public_id, revision=rev_single.revision, sensitive=True, reviewed=True)
            refresh_embeddings_for_model(mv, num_threads=2)

            multi_filt = CandidateFilter(location_ids=[multi_loc.public_id])
            agg_comparison = {}
            for agg_mode in ("max", "top2_mean", "mean"):
                res_agg = search_hybrid(
                    searcher,
                    multi_filt,
                    query_text="white rectangular power bank LED dots",
                    image_source=ext_transforms["ext-itm-0016"][0][1],
                    mode="combined",
                    fusion_config=FusionConfig(strategy="weighted", image_aggregation=agg_mode),
                    temp_root=temp_spool,
                    top_k=5,
                )
                agg_comparison[agg_mode] = [
                    {
                        "role": "3_photo_target" if r.item_public_id == multi_item.public_id else "1_photo_competitor",
                        "final_score": round(r.final_score, 4),
                        "clip_ii": round(r.raw_scores["clip_image_image"], 4),
                        "clip_ti": round(r.raw_scores["clip_text_image"], 4),
                        "contributing_images": r.contributing_image_count,
                    }
                    for r in res_agg.ranked
                ]

            # 7) PG16 Hybrid Scaling Benchmark across 30 / 100 / 300 items
            scale_results = {}
            scale_loc = org.locations.create(code="scale_hall", name="Scale Hall", public_label="Scale Hall")
            org.staff_location_assignments.create(membership=m, location=scale_loc, is_active=True)
            base_rng = np.random.default_rng(42)
            base_png = picture()
            cat_scale = next(iter(categories.values()))
            scale_filt = CandidateFilter(location_ids=[scale_loc.public_id])
            prev_n = 0
            for target_n in (30, 100, 300):
                for _ in range(prev_n, target_n):
                    fi = inv_services.receive_found_item(
                        actor=staff,
                        organization_id=org.pk,
                        category_id=cat_scale.pk,
                        custody_location_id=scale_loc.pk,
                        received_at=timezone.now() - timedelta(days=1),
                        found_location_id=scale_loc.pk,
                        found_on=(timezone.now() - timedelta(days=2)).date(),
                        description_en="Synthetic scaling item grey plastic case",
                        description_ml="സ്കെയിലിംഗ് വസ്തു ചാര നിറം",
                    )
                    raw_s = image_services.add_found_image(
                        actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(base_png)
                    )
                    prep_s = image_services.prepare_found_image_preview(
                        actor=staff, organization_id=org.pk, image_id=raw_s.pk
                    )
                    image_services.approve_found_image(
                        actor=staff, organization_id=org.pk, image_id=prep_s.pk, preview_token=prep_s.preview_token
                    )
                    rev_s = publication.request_publication(
                        actor=staff,
                        organization_id=org.pk,
                        item_id=fi.public_id,
                        description_en="Synthetic scaling item grey plastic case",
                        description_ml="സ്കെയിലിംഗ് വസ്തു ചാര നിറം",
                        sensitive=True,
                        reviewed=True,
                    )
                    publication.publish(
                        actor=admin,
                        organization_id=org.pk,
                        item_id=fi.public_id,
                        revision=rev_s.revision,
                        sensitive=True,
                        reviewed=True,
                    )
                prev_n = target_n
                vec = base_rng.standard_normal(512).astype(np.float32)
                vec /= np.linalg.norm(vec)
                vec_list = vec.tolist()
                refresh_embeddings_for_model(mv, encode_fn=lambda _b, v=vec_list: v)

                # Measure 3 warm combined hybrid runs at this gallery size (pre-fitted snapshot scale)
                run_lats = []
                run_qcounts = []
                for _ in range(3):
                    with CaptureQueriesContext(connection) as qctx_sc:
                        r_sc = search_hybrid(
                            searcher,
                            scale_filt,
                            query_text="grey plastic case",
                            image_source=ext_transforms["ext-itm-0016"][0][1],
                            mode="combined",
                            fusion_config=combined_configs["combined_default_25_30_45"],
                            temp_root=temp_spool,
                            top_k=3,
                        )
                    run_lats.append(r_sc.timings.total_ms)
                    run_qcounts.append(len(qctx_sc))
                scale_results[f"{target_n}_items"] = {
                    "latency_ms": _summarize(run_lats),
                    "db_queries": int(round(statistics.mean(run_qcounts))),
                    "last_stage_breakdown_ms": {
                        "candidate_filter": round(r_sc.timings.candidate_filter_ms, 2),
                        "keyword_fit": round(r_sc.timings.keyword_fit_ms, 2),
                        "keyword_score": round(r_sc.timings.keyword_score_ms, 2),
                        "db_retrieval": round(r_sc.timings.db_retrieval_ms, 2),
                        "checksum_validation": round(r_sc.timings.checksum_validation_ms, 2),
                        "text_encoding": round(r_sc.timings.text_encoding_ms, 2),
                        "image_preproc_and_encode": round(r_sc.timings.image_preprocessing_ms + r_sc.timings.image_encoding_ms, 2),
                        "similarity_and_fusion": round(r_sc.timings.similarity_scoring_ms + r_sc.timings.fusion_ms, 2),
                        "revalidation": round(r_sc.timings.revalidation_ms, 2),
                        "cleanup": round(r_sc.timings.cleanup_ms, 2),
                    },
                }

            rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
            temp_spool_leftovers = list(temp_spool.iterdir()) if temp_spool.exists() else []

    out = {
        "db_identity": {k: v for k, v in db_identity.items() if k != "server_version"},
        "permission_audit": perm_audit_summary,
        "approved_calibration_items": len(gallery),
        "refresh_summary": refresh_res.__dict__,
        "cold_load_ms": round(cold_load_ms, 2),
        "peak_process_rss_mb": rss_mb,
        "temp_spool_leftovers_count": len(temp_spool_leftovers),
        "db_queries_per_search": {
            "hybrid_text": int(round(statistics.mean(db_queries_hybrid_text))),
            "hybrid_image": int(round(statistics.mean(db_queries_hybrid_img))),
            "hybrid_combined": int(round(statistics.mean(db_queries_hybrid_comb))),
        },
        "score_distributions": score_distributions,
        "mode_a_text_comparison": mode_a_results,
        "original_dataset_v01_external_queries": orig_ext_summary,
        "mode_b_synthetic_image_diagnostics": mode_b_synthetic,
        "mode_c_combined_synthetic_comparison": mode_c_results,
        "special_diagnostic_cases": diagnostic_cases,
        "hard_negative_analysis": hard_negative_analysis,
        "multi_image_aggregation_comparison": agg_comparison,
        "pg16_hybrid_scale": scale_results,
    }
    return out


if __name__ == "__main__":
    data = run_benchmark()
    out_path = PROJECT_ROOT / "experiments" / "private_outputs" / "phase_4_13_benchmark_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved Phase 4.13 benchmark results to {out_path}")
    print(json.dumps(data, indent=2, ensure_ascii=False)[:4000])
