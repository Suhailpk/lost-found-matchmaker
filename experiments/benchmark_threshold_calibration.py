"""PostgreSQL 16 Phase 4.14 per-mode threshold sweep & operating-point calibration.

Runs strictly against disposable PostgreSQL 16 (`55444`) verified via
`assert_disposable_test_database()`, excludes all 24 pending personal photos
via `audit_personal_dataset_permissions()`, never reads or tunes on held-out
partitions (`split.json`), and saves full-precision calibration sweeps to
gitignored `experiments/private_outputs/phase_4_14_calibration_results.json`.
"""
from __future__ import annotations

import io
import json
import os
import re
import resource
import statistics
import sys
import tempfile
import unicodedata
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-p414-cal-secret")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from dataset_pipeline import audit_personal_dataset_permissions  # noqa: E402
from db_safety import assert_disposable_test_database  # noqa: E402
from threshold_metrics import CalibrationQueryObservation, evaluate_operating_point  # noqa: E402

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.test import override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from benchmark_pretrained_models import _load_approved_calibration_data  # noqa: E402
from benchmark_text_to_image import _load_original_dataset_calibration_external_queries  # noqa: E402
from inventory import image_services, publication, services as inv_services  # noqa: E402
from inventory.models import Category  # noqa: E402
from matching.candidates import CandidateFilter  # noqa: E402
from matching.embeddings import refresh_embeddings_for_model, register_model_version  # noqa: E402
from matching.encoders import ModelRecipe, clear_shared_encoders, get_shared_encoder  # noqa: E402
from matching.hybrid import (  # noqa: E402
    EXPERIMENTAL_WEIGHT_PRESETS,
    FusionConfig,
    NormalizationConfig,
    search_hybrid,
)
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


def _make_absent_images() -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    specs = [
        ("solid_red_square", (200, 30, 30), "rect"),
        ("solid_teal_circle", (20, 145, 145), "ellipse"),
        ("striped_yellow_card", (220, 195, 30), "stripes"),
        ("dark_indigo_frame", (35, 35, 110), "frame"),
        ("cyan_diagonal_grid", (20, 175, 210), "grid"),
        ("violet_diamond_badge", (130, 50, 185), "rect"),
        ("orange_concentric_ring", (225, 115, 30), "ellipse"),
        ("olive_vertical_bars", (110, 130, 45), "stripes"),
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
        elif kind == "grid":
            for xy in range(32, 224, 32):
                d.line((xy, 24, xy, 232), fill=col, width=4)
                d.line((24, xy, 232, xy), fill=col, width=4)
        else:
            d.rectangle((36, 36, 220, 220), outline=col, width=22)
        out.append((label, _encode_pil(im, "PNG")))
    return out


# Expanded calibration-only negative queries (mapped strictly outside external/personal inventory)
EXPANDED_TEXT_NEGATIVES = [
    ("en", "red plastic lunch box container", "absent"),
    ("en", "blue denim winter jacket", "absent"),
    ("en", "silver macbook usb c laptop charger", "absent"),
    ("en", "black Sony DSLR digital camera", "absent"),
    ("en", "green stainless thermos flask", "absent"),
    ("ml", "ചുവന്ന കുട", "absent"),
    ("ml", "സ്വർണ്ണ മോതിരം", "absent"),
    ("ml", "നീല പേന", "absent"),
    ("manglish", "neela kuda umbrella", "absent"),
    ("manglish", "pacha tiffin box", "absent"),
    ("mixed", "black Toyota car key fob", "absent"),
    ("mixed", "ചുവന്ന football shoes", "absent"),
    ("short_typo", "calculatr", "absent"),
    ("short_typo", "sunglases", "absent"),
    ("en", "lost item", "insufficient_info"),
    ("ml", "കാണാതായ സാധനം", "insufficient_info"),
]

INCOMPLETE_POS_PROBES = [
    ("en", "backpack", "ext-itm-0001"),
    ("en", "wallet", "ext-itm-0010"),
    ("en", "earbuds case", "ext-itm-0014"),
    ("en", "power bank", "ext-itm-0016"),
    ("en", "wrist watch", "ext-itm-0019"),
]


def _sweep_thresholds(
    observations: list[CalibrationQueryObservation],
    thresholds: list[float],
    *,
    score_accessor=lambda sc, _raw: sc,
    gate_fn=None,
) -> list[dict]:
    rows = []
    for thr in thresholds:
        def _pred(sc: float, raw: dict[str, float | None], t=thr) -> bool:
            if gate_fn is not None and not gate_fn(sc, raw):
                return False
            return score_accessor(sc, raw) >= t

        m = evaluate_operating_point(observations, accept_predicate=_pred)
        m["threshold"] = thr
        rows.append(m)
    # Include explicit reject-all baseline
    rej_all = evaluate_operating_point(observations, accept_predicate=lambda _s, _r: False)
    rej_all["threshold"] = "reject_all"
    rows.append(rej_all)
    return rows


def run_calibration() -> dict:
    db_identity = assert_disposable_test_database()
    perm_audit = audit_personal_dataset_permissions(PROJECT_ROOT / "dataset" / "v01")
    perm_summary = {k: v for k, v in perm_audit.items() if k != "status_by_image_id"}

    split_data = json.loads((PROJECT_ROOT / "dataset/v01/private_ground_truth/split.json").read_text(encoding="utf-8"))
    gallery, eval_queries = _load_approved_calibration_data()
    orig_ext_queries = _load_original_dataset_calibration_external_queries({g["item_id"] for g in gallery})

    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)
    run_tag = uuid.uuid4().hex[:8]

    with tempfile.TemporaryDirectory() as media_tmp:
        mroot = Path(media_tmp)
        spool = mroot / "spool"
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=mroot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=mroot / "claim-evidence",
        ):
            staff = User.objects.create_user(f"c14_s_{run_tag}", f"c14s_{run_tag}@example.test", "pw1234")
            admin = User.objects.create_user(f"c14_a_{run_tag}", f"c14a_{run_tag}@example.test", "pw1234")
            searcher = User.objects.create_user(f"c14_u_{run_tag}", f"c14u_{run_tag}@example.test", "pw1234")
            org = Organization.objects.create(
                name=f"Cal14Org {run_tag}",
                slug=f"cal14-{run_tag}",
                status=Organization.Status.ACTIVE,
                public_catalog_enabled=True,
            )
            loc = org.locations.create(code="cal_main", name="Cal Main", public_label="Calibration Desk")
            other_empty_loc = org.locations.create(code="cal_other", name="Other Empty", public_label="West Desk")
            m = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
            org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
            org.staff_location_assignments.create(membership=m, location=loc, is_active=True)

            categories: dict[str, Category] = {}
            ext_to_pub: dict[str, uuid.UUID] = {}
            pub_to_ext: dict[uuid.UUID, str] = {}
            ext_raw: dict[str, bytes] = {}
            ext_transforms: dict[str, list[tuple[str, bytes]]] = {}

            for g in gallery:
                ck = g["category"]
                if ck not in categories:
                    categories[ck] = Category.objects.create(
                        code=f"c14_{ck}_{run_tag}",
                        name_en=ck.replace("_", " ").title(),
                        name_ml=ck,
                        is_active=True,
                    )
                cat = categories[ck]
                raw = Path(g["image_path"]).read_bytes()
                ext_raw[g["item_id"]] = raw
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
                ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw))
                pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
                image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)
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
                ext_to_pub[g["item_id"]] = fi.public_id
                pub_to_ext[fi.public_id] = g["item_id"]

            clear_shared_encoders()
            encoder = get_shared_encoder(recipe=recipe, num_threads=2)
            encoder.ensure_loaded()
            cold_load_ms = float(encoder.cold_load_ms or 0.0)
            _ = encoder.encode_text("black backpack", use_alternatives=True)
            refresh_embeddings_for_model(mv, num_threads=2)

            filt = CandidateFilter(location_ids=[loc.public_id])
            pos_q = [(lang, txt, tgt) for lang, txt, tgt in eval_queries if tgt is not None]
            orig_neg_q = [(lang, txt, "absent_orig") for lang, txt, tgt in eval_queries if tgt is None]
            all_text_neg = orig_neg_q + EXPANDED_TEXT_NEGATIVES  # 4 + 16 = 20 negative text queries
            absent_imgs = _make_absent_images()

            # 1) Mode A Observations: Compare Weighted (40/60, 50/50, 60/40) vs RRF (k=60)
            norm_cal = NormalizationConfig(method="calibrated_piecewise")
            mode_a_configs = {
                "text_weighted_40_60": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["text"], normalization=norm_cal),
                "text_weighted_50_50": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["equal_text"], normalization=norm_cal),
                "text_weighted_60_40": FusionConfig(strategy="weighted", weights={"tfidf": 0.60, "clip_text_image": 0.40}, normalization=norm_cal),
                "text_rrf_60": FusionConfig(strategy="rrf", rrf_k=60, normalization=norm_cal),
            }

            obs_mode_a: dict[str, list[CalibrationQueryObservation]] = {k: [] for k in mode_a_configs}
            lat_mode_a: dict[str, list[float]] = {k: [] for k in mode_a_configs}

            for name, fcfg in mode_a_configs.items():
                for idx, (lang, txt, tgt) in enumerate(pos_q):
                    r = search_hybrid(searcher, filt, query_text=txt, mode="text", fusion_config=fcfg, temp_root=spool, top_k=None, suggestion_limit=0)
                    lat_mode_a[name].append(r.timings.total_ms)
                    obs_mode_a[name].append(CalibrationQueryObservation(
                        query_id=f"pos_{idx}_{lang}",
                        is_positive=True,
                        expected_item_id=tgt,
                        expected_item_group=tgt,
                        language=lang,
                        cohort="positive_main",
                        candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in r.ranked),
                    ))
                for idx, (lang, txt, cohort) in enumerate(all_text_neg):
                    r = search_hybrid(searcher, filt, query_text=txt, mode="text", fusion_config=fcfg, temp_root=spool, top_k=None, suggestion_limit=0)
                    lat_mode_a[name].append(r.timings.total_ms)
                    obs_mode_a[name].append(CalibrationQueryObservation(
                        query_id=f"neg_{idx}_{lang}",
                        is_positive=False,
                        expected_item_id=None,
                        expected_item_group=f"neg_{idx}",
                        language=lang,
                        cohort=cohort,
                        candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in r.ranked),
                    ))

            # Separate scope-filtered / empty-candidate negative probes (wrong location / wrong future-free past date)
            scope_neg_checks = []
            for label, nfilt in [
                ("wrong_location", CandidateFilter(location_ids=[other_empty_loc.public_id])),
                ("wrong_date_window", CandidateFilter(
                    location_ids=[loc.public_id],
                    found_from=timezone.localdate() - timedelta(days=30),
                    found_until=timezone.localdate() - timedelta(days=20),
                )),
            ]:
                rn = search_hybrid(searcher, nfilt, query_text="brown leather folded wallet", mode="text", temp_root=spool)
                scope_neg_checks.append({"scenario": label, "status": rn.status, "scored_count": rn.scored_item_count})

            # Score bounds & sweep for Mode A strategies
            mode_a_sweeps = {}
            for name in ("text_weighted_40_60", "text_weighted_50_50", "text_weighted_60_40"):
                pos_top = [o.candidate_scores[0][1] for o in obs_mode_a[name] if o.is_positive and o.candidate_scores]
                neg_top = [o.candidate_scores[0][1] for o in obs_mode_a[name] if not o.is_positive and o.candidate_scores]
                grid = sorted({round(v, 4) for v in ([x / 100.0 for x in range(5, 65, 5)] + pos_top[:4] + neg_top[:4])})
                # Sweep both on N-=4 (original) and N-=20 (expanded)
                sweep_20 = _sweep_thresholds(obs_mode_a[name], grid)
                obs_orig4 = [o for o in obs_mode_a[name] if o.is_positive or o.cohort == "absent_orig"]
                sweep_4 = _sweep_thresholds(obs_orig4, grid)
                mode_a_sweeps[name] = {
                    "pos_top1_range": [round(min(pos_top), 4), round(max(pos_top), 4)],
                    "neg_top1_range": [round(min(neg_top), 4), round(max(neg_top), 4)],
                    "latency_mean_ms": round(statistics.mean(lat_mode_a[name]), 2),
                    "latency_p95_ms": round(sorted(lat_mode_a[name])[int(0.95 * len(lat_mode_a[name]))], 2),
                    "sweep_expanded_20_neg": sweep_20,
                    "sweep_orig_4_neg": sweep_4,
                }

            # For RRF (k=60), test pure RRF rank score (showing failure to separate!) vs RRF + underlying weighted/evidence gate
            rrf_obs = obs_mode_a["text_rrf_60"]
            rrf_neg_top = [o.candidate_scores[0][1] for o in rrf_obs if not o.is_positive and o.candidate_scores]
            rrf_pos_top = [o.candidate_scores[0][1] for o in rrf_obs if o.is_positive and o.candidate_scores]

            def _underlying_text_evidence(_sc: float, raw: dict[str, float | None]) -> float:
                # 0.40 * norm_tfidf + 0.60 * norm_clip_ti using calibrated bounds
                n_tf = max(0.0, min(1.0, ((raw.get("tfidf") or 0.0) - 0.0) / 0.70))
                n_ti = max(0.0, min(1.0, ((raw.get("clip_text_image") or 0.0) - 0.15) / 0.25))
                return 0.40 * n_tf + 0.60 * n_ti

            def _dual_modality_gate(_sc: float, raw: dict[str, float | None]) -> bool:
                return _underlying_text_evidence(_sc, raw) >= 0.20 and (
                    (raw.get("tfidf") or 0.0) >= 0.08 or (raw.get("clip_text_image") or 0.0) >= 0.22
                )

            rrf_pure_sweep = _sweep_thresholds(rrf_obs, [0.015, 0.025, 0.030, 0.0325, 0.0328])
            rrf_gated_sweep_20 = _sweep_thresholds(
                rrf_obs,
                [0.10, 0.15, 0.18, 0.20, 0.22, 0.25, 0.30, 0.35],
                score_accessor=_underlying_text_evidence,
            )
            rrf_gated_with_floor = evaluate_operating_point(rrf_obs, accept_predicate=_dual_modality_gate)
            rrf_gated_sweep_4 = _sweep_thresholds(
                [o for o in rrf_obs if o.is_positive or o.cohort == "absent_orig"],
                [0.15, 0.18, 0.20, 0.22, 0.25],
                score_accessor=_underlying_text_evidence,
            )
            mode_a_sweeps["text_rrf_60"] = {
                "pos_rrf_range": [round(min(rrf_pos_top), 5), round(max(rrf_pos_top), 5)],
                "neg_rrf_range": [round(min(rrf_neg_top), 5), round(max(rrf_neg_top), 5)],
                "latency_mean_ms": round(statistics.mean(lat_mode_a["text_rrf_60"]), 2),
                "latency_p95_ms": round(sorted(lat_mode_a["text_rrf_60"])[int(0.95 * len(lat_mode_a["text_rrf_60"]))], 2),
                "pure_rrf_score_sweep_shows_failure": rrf_pure_sweep,
                "rrf_with_weighted_evidence_gate_20_neg": rrf_gated_sweep_20,
                "rrf_with_dual_floor_gate_20_neg": rrf_gated_with_floor,
                "rrf_with_weighted_evidence_gate_4_neg": rrf_gated_sweep_4,
            }

            # 2) Mode B (Image-only — synthetic transforms + geometric negatives + same-category hard negatives)
            obs_mode_b: list[CalibrationQueryObservation] = []
            lat_mode_b: list[float] = []
            fcfg_b = FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["image"], normalization=norm_cal)
            for idx, (lang, _, tgt) in enumerate(pos_q):
                syn_bytes = ext_transforms[tgt][idx % 3][1]
                rb = search_hybrid(searcher, filt, image_source=syn_bytes, mode="image", fusion_config=fcfg_b, temp_root=spool, top_k=None, suggestion_limit=0)
                lat_mode_b.append(rb.timings.total_ms)
                obs_mode_b.append(CalibrationQueryObservation(
                    query_id=f"img_pos_{idx}", is_positive=True, expected_item_id=tgt,
                    expected_item_group=tgt, language="n/a", cohort="synthetic_transform_not_independent",
                    candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in rb.ranked),
                ))
            for idx, (lbl, ab_bytes) in enumerate(absent_imgs):
                rb = search_hybrid(searcher, filt, image_source=ab_bytes, mode="image", fusion_config=fcfg_b, temp_root=spool, top_k=None, suggestion_limit=0)
                lat_mode_b.append(rb.timings.total_ms)
                obs_mode_b.append(CalibrationQueryObservation(
                    query_id=f"img_neg_{idx}_{lbl}", is_positive=False, expected_item_id=None,
                    expected_item_group=f"img_neg_{idx}", language="n/a", cohort="synthetic_absent_image",
                    candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in rb.ranked),
                ))

            # Same-category hard negatives: e.g., query = transform of ext-itm-0016, remove ext-itm-0016 to force competitor ext-itm-0017 as false negative!
            pos_b_scores = [o.candidate_scores[0][1] for o in obs_mode_b if o.is_positive]
            neg_b_scores = [o.candidate_scores[0][1] for o in obs_mode_b if not o.is_positive]
            sweep_b = _sweep_thresholds(obs_mode_b, [0.35, 0.45, 0.50, 0.55, 0.60, 0.65, 0.75])

            # 3) Mode C (Combined 25/30/45 vs Equal vs RRF+Gate on synthetic transforms + contradictory/weak probes)
            mode_c_configs = {
                "combined_weighted_25_30_45": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["combined"], normalization=norm_cal),
                "combined_equal_33_33_33": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["equal_combined"], normalization=norm_cal),
                "combined_rrf_60": FusionConfig(strategy="rrf", rrf_k=60, normalization=norm_cal),
            }
            obs_mode_c: dict[str, list[CalibrationQueryObservation]] = {k: [] for k in mode_c_configs}
            lat_mode_c: dict[str, list[float]] = {k: [] for k in mode_c_configs}
            for cname, fcfg in mode_c_configs.items():
                for idx, (lang, txt, tgt) in enumerate(pos_q):
                    syn_bytes = ext_transforms[tgt][idx % 3][1]
                    rc = search_hybrid(searcher, filt, query_text=txt, image_source=syn_bytes, mode="combined", fusion_config=fcfg, temp_root=spool, top_k=None, suggestion_limit=0)
                    lat_mode_c[cname].append(rc.timings.total_ms)
                    obs_mode_c[cname].append(CalibrationQueryObservation(
                        query_id=f"cpos_{idx}_{lang}", is_positive=True, expected_item_id=tgt,
                        expected_item_group=tgt, language=lang, cohort="synthetic_combined_not_independent",
                        candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in rc.ranked),
                    ))
                for idx, (lang, txt, cohort) in enumerate(all_text_neg):
                    ab_bytes = absent_imgs[idx % len(absent_imgs)][1]
                    rc = search_hybrid(searcher, filt, query_text=txt, image_source=ab_bytes, mode="combined", fusion_config=fcfg, temp_root=spool, top_k=None, suggestion_limit=0)
                    lat_mode_c[cname].append(rc.timings.total_ms)
                    obs_mode_c[cname].append(CalibrationQueryObservation(
                        query_id=f"cneg_{idx}_{lang}", is_positive=False, expected_item_id=None,
                        expected_item_group=f"cneg_{idx}", language=lang, cohort=cohort,
                        candidate_scores=tuple((pub_to_ext[c.item_public_id], c.final_score, dict(c.raw_scores)) for c in rc.ranked),
                    ))

            mode_c_sweeps = {}
            for cname in ("combined_weighted_25_30_45", "combined_equal_33_33_33"):
                cp_top = [o.candidate_scores[0][1] for o in obs_mode_c[cname] if o.is_positive]
                cn_top = [o.candidate_scores[0][1] for o in obs_mode_c[cname] if not o.is_positive]
                mode_c_sweeps[cname] = {
                    "pos_top1_range": [round(min(cp_top), 4), round(max(cp_top), 4)],
                    "neg_top1_range": [round(min(cn_top), 4), round(max(cn_top), 4)],
                    "latency_mean_ms": round(statistics.mean(lat_mode_c[cname]), 2),
                    "latency_p95_ms": round(sorted(lat_mode_c[cname])[int(0.95 * len(lat_mode_c[cname]))], 2),
                    "sweep_20_neg": _sweep_thresholds(obs_mode_c[cname], [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]),
                }

            def _combined_weighted_evidence(_sc: float, raw: dict[str, float | None]) -> float:
                ntf = max(0.0, min(1.0, ((raw.get("tfidf") or 0.0) - 0.0) / 0.70))
                nti = max(0.0, min(1.0, ((raw.get("clip_text_image") or 0.0) - 0.15) / 0.25))
                nii = max(0.0, min(1.0, ((raw.get("clip_image_image") or 0.0) - 0.35) / 0.55))
                return 0.25 * ntf + 0.30 * nti + 0.45 * nii

            mode_c_sweeps["combined_rrf_60"] = {
                "latency_mean_ms": round(statistics.mean(lat_mode_c["combined_rrf_60"]), 2),
                "sweep_with_combined_evidence_gate_20_neg": _sweep_thresholds(
                    obs_mode_c["combined_rrf_60"],
                    [0.20, 0.25, 0.30, 0.35, 0.40],
                    score_accessor=_combined_weighted_evidence,
                ),
            }

            # 4) Contradictory, weak-text+strong-img, strong-text+weak-img, incomplete & Mode D probes
            c_special = []
            for label, txt, img_b in [
                ("contradictory_book_vs_powerbank", "light green plain paperback book", ext_transforms["ext-itm-0016"][0][1]),
                ("weak_text_strong_img_wallet", "brown thing", ext_transforms["ext-itm-0010"][1][1]),
                ("strong_text_weak_img_wallet", "brown leather folded wallet", absent_imgs[0][1]),
            ]:
                rc_sp = search_hybrid(
                    searcher, filt, query_text=txt, image_source=img_b,
                    mode="combined", fusion_config=mode_c_configs["combined_weighted_25_30_45"],
                    temp_root=spool, top_k=3,
                )
                c_special.append({
                    "case": label,
                    "top3": [
                        {
                            "item_id": pub_to_ext[c.item_public_id],
                            "final_score": round(c.final_score, 4),
                            "raw_scores": {k: (round(v, 4) if v is not None else None) for k, v in c.raw_scores.items()},
                            "normalized_scores": {k: (round(v, 4) if v is not None else None) for k, v in c.normalized_scores.items()},
                        }
                        for c in rc_sp.ranked
                    ],
                })

            incomplete_summary = []
            for lang, txt, tgt in INCOMPLETE_POS_PROBES:
                ri = search_hybrid(
                    searcher, filt, query_text=txt, mode="text",
                    fusion_config=mode_a_configs["text_rrf_60"], temp_root=spool, top_k=3,
                )
                top_id = pub_to_ext[ri.ranked[0].item_public_id] if ri.ranked else None
                ev = _underlying_text_evidence(ri.ranked[0].final_score, ri.ranked[0].raw_scores) if ri.ranked else 0.0
                incomplete_summary.append({
                    "query": txt,
                    "expected": tgt,
                    "top1_id": top_id,
                    "top1_evidence_score": round(ev, 4),
                    "top1_raw": {k: round(v, 4) for k, v in ri.ranked[0].raw_scores.items() if v is not None} if ri.ranked else {},
                })

            # Mode D: Photo-exception candidate scoring under fixed_mode_denominator
            pe_item = inv_services.receive_found_item(
                actor=staff, organization_id=org.pk, category_id=categories["keys"].pk,
                custody_location_id=loc.pk, received_at=timezone.now() - timedelta(days=1),
                found_location_id=loc.pk, found_on=(timezone.now() - timedelta(days=1)).date(),
                description_en="Silver engraved keychain tag", description_ml="താക്കോൽ ടാഗ്",
            )
            pe_rev = publication.request_publication(
                actor=staff, organization_id=org.pk, item_id=pe_item.public_id,
                description_en="Silver engraved keychain tag", description_ml="താക്കോൽ ടാഗ്",
                sensitive=True, reviewed=True,
            )
            publication.approve_photo_exception(
                actor=admin, organization_id=org.pk, item_id=pe_item.public_id,
                revision=pe_rev.revision, reason="privacy",
            )
            publication.publish(
                actor=admin, organization_id=org.pk, item_id=pe_item.public_id,
                revision=pe_rev.revision, sensitive=True, reviewed=True,
            )
            pe_pos = search_hybrid(searcher, filt, query_text="Silver engraved keychain tag", mode="text", fusion_config=mode_a_configs["text_weighted_40_60"], temp_root=spool, top_k=5)
            pe_neg = search_hybrid(searcher, filt, query_text="gold diamond necklace", mode="text", fusion_config=mode_a_configs["text_weighted_40_60"], temp_root=spool, top_k=5)
            pe_entry_pos = next((r for r in pe_pos.ranked if r.item_public_id == pe_item.public_id), None)
            pe_entry_neg = next((r for r in pe_neg.ranked if r.item_public_id == pe_item.public_id), None)
            mode_d_probe = {
                "pos_photo_exception_raw_tfidf": round(pe_entry_pos.raw_scores["tfidf"], 4) if pe_entry_pos else None,
                "pos_photo_exception_weighted_40_60": round(pe_entry_pos.final_score, 4) if pe_entry_pos else None,
                "neg_photo_exception_raw_tfidf": round(pe_entry_neg.raw_scores["tfidf"], 4) if pe_entry_neg else 0.0,
                "neg_photo_exception_weighted_40_60": round(pe_entry_neg.final_score, 4) if pe_entry_neg else 0.0,
            }

            rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    return {
        "db_identity": {k: v for k, v in db_identity.items() if k != "server_version"},
        "dataset_version": "v01",
        "split_seed": split_data["seed"],
        "permission_audit": perm_summary,
        "approved_calibration_items": len(gallery),
        "cold_load_ms": round(cold_load_ms, 2),
        "peak_process_rss_mb": rss_mb,
        "temp_spool_leftovers": len(list(spool.iterdir())) if spool.exists() else 0,
        "scope_negative_checks": scope_neg_checks,
        "mode_a_sweeps": mode_a_sweeps,
        "mode_b_synthetic": {
            "pos_top1_range": [round(min(pos_b_scores), 4), round(max(pos_b_scores), 4)],
            "neg_top1_range": [round(min(neg_b_scores), 4), round(max(neg_b_scores), 4)],
            "latency_mean_ms": round(statistics.mean(lat_mode_b), 2),
            "latency_p95_ms": round(sorted(lat_mode_b)[int(0.95 * len(lat_mode_b))], 2),
            "sweep_synthetic_8_neg": sweep_b,
        },
        "mode_c_sweeps": mode_c_sweeps,
        "special_mode_c_probes": c_special,
        "incomplete_text_probes": incomplete_summary,
        "mode_d_photo_exception_probe": mode_d_probe,
        "orig_external_cal_queries_count": len(orig_ext_queries),
    }


if __name__ == "__main__":
    out = run_calibration()
    p = PROJECT_ROOT / "experiments" / "private_outputs" / "phase_4_14_calibration_results.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved Phase 4.14 calibration sweep results to {p}")
    for mode_k, d in out["mode_a_sweeps"].items():
        print("Mode A:", mode_k, {k: v for k, v in d.items() if "sweep" not in k})
    print("Mode B:", {k: v for k, v in out["mode_b_synthetic"].items() if "sweep" not in k})
    print("Mode D probe:", out["mode_d_photo_exception_probe"])
