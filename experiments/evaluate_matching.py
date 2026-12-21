"""Phase 4.16 — End-to-End Independent AI Evaluation, Policy Freeze & Parity Pipeline.

Executes strictly against disposable PostgreSQL 16 (`assert_disposable_test_database()`)
with zero persistent DB mutation and strict calibration vs held-out separation:
  1. Validates dataset manifests, owner approvals (`TD-039`), model weights SHA-256,
     and independent capture provenance (`check_evaluation_pair_independence()`).
  2. Evaluates calibration cohorts only (Personal multi-view, Authored calibration,
     Supplementary External 10-item bilingual, Separate Synthetic transforms, and
     Calibration negative/hard-negative/security probes) across all 7 strategies.
  3. Selects and freezes `backend/matching/config/thresholds_v4_16.json` BEFORE ever
     reading held-out queries or held-out ground truth answers.
  4. Checks the held-out readiness gate and runs ONE-SHOT held-out evaluation.
  5. Verifies authenticated API (`POST /api/v1/matching/search/`) vs offline
     `search_ranked()` parity, privacy/unauthorized exposure (`== 0`), and cleanup.
  6. Records fresh-process genuine cold start + warm CPU baseline for Phase 4.17.
  7. Exports privacy-safe aggregate JSON (`experiments/evaluation_results/`) and charts
     (`experiments/figures/`) while keeping detailed diagnostics in gitignored
     `experiments/private_outputs/`.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import re
import resource
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from collections import Counter
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (PROJECT_ROOT, BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "disposable-p416-eval-secret")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55444")
os.environ.setdefault("POSTGRES_DB", "matchmaker_test")
os.environ.setdefault("POSTGRES_USER", "matchmaker_test")
os.environ.setdefault("POSTGRES_PASSWORD", "disposable_test_pw")

from experiments.dataset_pipeline import (  # noqa: E402
    DEFAULT_ROOT as DATASET_ROOT,
    audit_personal_dataset_permissions,
    validate_dataset,
)
from experiments.db_safety import assert_disposable_test_database  # noqa: E402
from experiments.evaluation_metrics import (  # noqa: E402
    CalibrationQueryObservation,
    EvaluationRecord,
    compare_against_targets,
    compute_comprehensive_metrics,
    summarize_latencies,
)

EVAL_SCRIPT_VERSION = "4.16.0"
POLICY_V4_16_PATH = BACKEND_DIR / "matching" / "config" / "thresholds_v4_16.json"
EVAL_RESULTS_DIR = EXPERIMENTS_DIR / "evaluation_results"
FIGURES_DIR = EXPERIMENTS_DIR / "figures"
PRIVATE_OUTPUTS_DIR = EXPERIMENTS_DIR / "private_outputs"
SUMMARY_JSON_PATH = EVAL_RESULTS_DIR / "phase_4_16_evaluation_summary.json"
DETAILED_PRIVATE_PATH = PRIVATE_OUTPUTS_DIR / "phase_4_16_detailed_diagnostics.json"

MODEL_RECIPE_PATH = EXPERIMENTS_DIR / "selected_model_recipe.json"
MODEL_WEIGHTS_PATH = PROJECT_ROOT / "models" / "selected" / "clip-vit-b32-laion2b" / "model.safetensors"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_pub_text(value: str) -> str:
    kept = "".join(
        ch if (ch in " .,-'()–" or unicodedata.category(ch)[0] in ("L", "M")) else " "
        for ch in value
    )
    return re.sub(r"\s+", " ", kept).strip()[:240]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def verify_provenance_and_inventory(dataset_root: Path = DATASET_ROOT) -> dict[str, Any]:
    """Validate dataset manifests, owner approvals, model artifacts, and pair independence."""
    from matching.image_image import EvaluationPhotoRecord, check_evaluation_pair_independence

    val_report = validate_dataset(dataset_root)
    if val_report["errors"]:
        raise RuntimeError(f"Dataset validation errors detected: {val_report['errors']}")

    perm_audit = audit_personal_dataset_permissions(dataset_root)
    if perm_audit["approved_count"] != 24 or perm_audit["pending_count"] != 0:
        raise RuntimeError(
            f"Unexpected personal dataset permission state: approved={perm_audit['approved_count']}, pending={perm_audit['pending_count']}"
        )

    split_path = dataset_root / "private_ground_truth" / "split.json"
    split_sha = sha256_file(split_path)
    split_data = json.loads(split_path.read_text(encoding="utf-8"))

    manifest_hashes = {
        "items_csv": sha256_file(dataset_root / "manifests" / "items.csv"),
        "images_csv": sha256_file(dataset_root / "manifests" / "images.csv"),
        "queries_csv": sha256_file(dataset_root / "manifests" / "queries.csv"),
        "checklist_csv": sha256_file(dataset_root / "manifests" / "owner_review_checklist.csv"),
    }

    recipe = json.loads(MODEL_RECIPE_PATH.read_text(encoding="utf-8"))
    artifact_hashes = recipe["artifact_sha256"]
    model_dir = PROJECT_ROOT / recipe["artifact_dir"]
    for rel_name, exp_sha in artifact_hashes.items():
        fpath = model_dir / rel_name
        if not fpath.exists():
            raise RuntimeError(f"Missing pinned model artifact file: {fpath}")
        act_sha = sha256_file(fpath)
        if act_sha != exp_sha:
            raise RuntimeError(f"Model artifact SHA-256 mismatch for {rel_name}: {act_sha} != {exp_sha}")
    actual_weights_sha = artifact_hashes["model.safetensors"]

    images_rows = _read_csv(dataset_root / "manifests" / "images.csv")
    local_rows = {r["image_id"]: r for r in _read_csv(dataset_root / "manifests" / "local_import_manifest.csv")}
    checklist_rows = {r["image_id"]: r for r in _read_csv(dataset_root / "manifests" / "owner_review_checklist.csv")}

    # Map personal gallery & independent_query photos into EvaluationPhotoRecord cleanly.
    photo_records: dict[str, EvaluationPhotoRecord] = {}
    for row in images_rows:
        if row["source_type"] == "licensed_public":
            continue
        iid = row["image_id"]
        loc_meta = local_rows.get(iid) or local_rows.get(iid.replace("pilot-sandals-0001_gallery_01", "reserve-sandals_reserve_1000269872").replace("pilot-sandals-0001_query_01", "reserve-sandals_reserve_1000269873").replace("pilot-sandals-0001_query_02", "reserve-sandals_reserve_1000269874").replace("pilot-sandals-0001_query_03", "reserve-sandals_reserve_1000269875"), {})
        raw_path = loc_meta.get("raw_source_path") or row["relative_path"]
        raw_sha = loc_meta.get("raw_sha256") or sha256_file(dataset_root / row["relative_path"])
        san_sha = sha256_file(dataset_root / row["sanitized_relative_path"])
        capture_id = Path(raw_path).stem
        chk = checklist_rows[iid]
        photo_records[iid] = EvaluationPhotoRecord(
            image_id=iid,
            item_id=row["item_id"],
            original_capture_id=f"cap_{capture_id}",
            source_image_id=raw_path,
            source_sha256=raw_sha,
            sanitized_sha256=san_sha,
            partition=row["partition"],
            quarantine_status=row["quarantine_status"],
            rights_status=chk["rights_status"],
            privacy_reviewed=chk["privacy_reviewed"],
            independent_capture_confirmed=(
                "yes"
                if (row["role"] == "gallery" and chk["independent_capture_confirmed"].strip().lower() == "n/a")
                else chk["independent_capture_confirmed"]
            ),
            is_synthetic_augmentation=False,
            perceptual_dhash=row["dhash"],
        )

    # Verify independent capture between each item's gallery image and every independent_query photo.
    pair_checks: list[dict[str, Any]] = []
    galleries_by_item = {
        r["item_id"]: photo_records[r["image_id"]]
        for r in images_rows
        if r["source_type"] != "licensed_public" and r["role"] == "gallery"
    }
    for r in images_rows:
        if r["source_type"] != "licensed_public" and r["role"] == "independent_query":
            qrec = photo_records[r["image_id"]]
            grec = galleries_by_item[r["item_id"]]
            ok, reason = check_evaluation_pair_independence(qrec, grec)
            if not ok:
                raise RuntimeError(f"Personal pair failed independence check ({qrec.image_id} vs {grec.image_id}): {reason}")
            pair_checks.append({
                "partition": r["partition"],
                "item_id": r["item_id"],
                "query_image_id": qrec.image_id,
                "gallery_image_id": grec.image_id,
                "independent_ok": ok,
                "reason": reason,
            })

    # Also verify cross-split and quarantined exclusions behave fail-closed.
    quarantined_rows = [r for r in images_rows if r["quarantine_status"] == "quarantined"]
    if len(quarantined_rows) != 7:
        raise RuntimeError(f"Expected 7 quarantined external images, found {len(quarantined_rows)}")

    return {
        "validation_flags": val_report["status_flags"],
        "statistics": val_report["statistics"],
        "permission_summary": {k: v for k, v in perm_audit.items() if k not in {"status_by_image_id", "approved_image_ids"}},
        "split_seed": int(split_data["seed"]),
        "split_sha256": split_sha,
        "manifests_sha256": manifest_hashes,
        "model_recipe": recipe,
        "model_weights_sha256_verified": actual_weights_sha,
        "independent_pair_checks": pair_checks,
        "quarantined_count": len(quarantined_rows),
    }


def _make_synthetic_transforms(raw_bytes: bytes) -> list[tuple[str, bytes]]:
    with Image.open(io.BytesIO(raw_bytes)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        crop_im = rgb.crop((int(w * 0.12), int(h * 0.12), int(w * 0.88), int(h * 0.88)))
        rot_im = rgb.rotate(12, expand=True, fillcolor=(235, 235, 235))
        bright_im = ImageEnhance.Brightness(rgb).enhance(1.18)
        out = []
        for lbl, img_obj, fmt in (
            ("crop_center_76pct", crop_im, "PNG"),
            ("rotate_12deg", rot_im, "JPEG"),
            ("bright_118pct", bright_im, "PNG"),
        ):
            buf = io.BytesIO()
            img_obj.save(buf, format=fmt)
            out.append((lbl, buf.getvalue()))
        return out


def _make_absent_images() -> list[tuple[str, bytes]]:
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
    out: list[tuple[str, bytes]] = []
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
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        out.append((label, buf.getvalue()))
    return out


def _build_full_pg16_environment(
    dataset_root: Path,
    *,
    tag: str,
    mroot: Path,
) -> dict[str, Any]:
    """Populate disposable PG16 with ALL 23 active pilot items + security fixtures."""
    from django.contrib.auth import get_user_model
    from django.utils import timezone
    from inventory import image_services, publication, services as inv_services
    from inventory.models import Category, PublicationReason
    from matching.embeddings import refresh_embeddings_for_model, register_model_version
    from matching.encoders import ModelRecipe
    from organizations.models import Organization, OrganizationMembership

    User = get_user_model()
    items_rows = _read_csv(dataset_root / "manifests" / "items.csv")
    images_rows = _read_csv(dataset_root / "manifests" / "images.csv")

    gallery_by_item: dict[str, dict[str, str]] = {}
    for im in images_rows:
        if im["role"] in {"gallery", "supplementary_gallery"} and im["quarantine_status"] in {"active", "approved_pilot"}:
            gallery_by_item[im["item_id"]] = im

    recipe = ModelRecipe.from_json_file()
    mv, _ = register_model_version(recipe)

    staff = User.objects.create_user(f"e16_s_{tag}", f"e16s_{tag}@example.test", "pw1234")
    admin = User.objects.create_user(f"e16_a_{tag}", f"e16a_{tag}@example.test", "pw1234")
    searcher = User.objects.create_user(f"e16_u_{tag}", f"e16u_{tag}@example.test", "pw1234")
    outsider = User.objects.create_user(f"e16_x_{tag}", f"e16x_{tag}@example.test", "pw1234")

    org = Organization.objects.create(
        name=f"Eval16Org {tag}", slug=f"eval16-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=True
    )
    loc_main = org.locations.create(code="main", name="Main Desk", public_label="Campus Main Desk")
    loc_empty = org.locations.create(code="west", name="West Desk", public_label="West Gate Desk")
    m_staff = org.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
    org.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
    org.staff_location_assignments.create(membership=m_staff, location=loc_main, is_active=True)

    # Restricted inactive-catalog org + withdrawn + no-photo fixtures for security/authorization probes.
    org_priv = Organization.objects.create(
        name=f"PrivOrg {tag}", slug=f"priv16-{tag}", status=Organization.Status.ACTIVE, public_catalog_enabled=False
    )
    loc_priv = org_priv.locations.create(code="priv", name="Private Vault", public_label="Private Vault")
    m_priv = org_priv.memberships.create(user=staff, role=OrganizationMembership.Role.STAFF, is_active=True)
    org_priv.memberships.create(user=admin, role=OrganizationMembership.Role.ADMIN, is_active=True)
    org_priv.staff_location_assignments.create(membership=m_priv, location=loc_priv, is_active=True)

    categories: dict[str, Category] = {}
    ext_to_pub: dict[str, uuid.UUID] = {}
    pub_to_ext: dict[uuid.UUID, str] = {}
    item_meta: dict[str, dict[str, Any]] = {}

    for it in items_rows:
        iid = it["item_id"]
        ck = it["category"]
        if ck not in categories:
            categories[ck] = Category.objects.create(
                code=f"e16_{ck}_{tag}", name_en=ck.replace("_", " ").title(), name_ml=ck, is_active=True
            )
        cat = categories[ck]
        g_im = gallery_by_item[iid]
        raw_bytes = (dataset_root / g_im["sanitized_relative_path"]).read_bytes()

        fi = inv_services.receive_found_item(
            actor=staff,
            organization_id=org.pk,
            category_id=cat.pk,
            custody_location_id=loc_main.pk,
            received_at=timezone.now() - timedelta(days=2),
            found_location_id=loc_main.pk,
            found_on=(
                date.fromisoformat(it["staged_discovery_date"])
                if it.get("staged_discovery_date")
                else (timezone.now() - timedelta(days=4)).date()
            ),
            description_en=it["description_en"],
            description_ml=it["description_ml"],
        )
        ri = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi.pk, source=BytesIO(raw_bytes))
        pi = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri.pk)
        image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi.pk, preview_token=pi.preview_token)

        pub_en = _sanitize_pub_text(it["description_en"])
        pub_ml = _sanitize_pub_text(it["description_ml"])
        rev = publication.request_publication(
            actor=staff, organization_id=org.pk, item_id=fi.public_id,
            description_en=pub_en, description_ml=pub_ml, sensitive=True, reviewed=True,
        )
        publication.publish(
            actor=admin, organization_id=org.pk, item_id=fi.public_id,
            revision=rev.revision, sensitive=True, reviewed=True,
        )
        ext_to_pub[iid] = fi.public_id
        pub_to_ext[fi.public_id] = iid
        item_meta[iid] = {
            **it,
            "public_id": fi.public_id,
            "gallery_bytes": raw_bytes,
            "pub_en": pub_en,
            "pub_ml": pub_ml,
        }

    # Add 3 controlled non-public/special security & exclusion fixtures inside main org / priv org.
    cat_any = next(iter(categories.values()))
    fi_withdrawn = inv_services.receive_found_item(
        actor=staff, organization_id=org.pk, category_id=cat_any.pk, custody_location_id=loc_main.pk,
        received_at=timezone.now() - timedelta(days=2), found_location_id=loc_main.pk,
        found_on=(timezone.now() - timedelta(days=3)).date(),
        description_en="Silver titanium wristwatch withdrawn item", description_ml="തിരികെ എടുത്ത വാച്ച്",
    )
    ri_w = image_services.add_found_image(actor=staff, organization_id=org.pk, item_id=fi_withdrawn.pk, source=BytesIO(_make_absent_images()[0][1]))
    pi_w = image_services.prepare_found_image_preview(actor=staff, organization_id=org.pk, image_id=ri_w.pk)
    image_services.approve_found_image(actor=staff, organization_id=org.pk, image_id=pi_w.pk, preview_token=pi_w.preview_token)
    rev_w = publication.request_publication(
        actor=staff, organization_id=org.pk, item_id=fi_withdrawn.public_id,
        description_en="Silver titanium wristwatch withdrawn item", description_ml="തിരികെ എടുത്ത വാച്ച്",
        sensitive=True, reviewed=True,
    )
    pub_w = publication.publish(
        actor=admin, organization_id=org.pk, item_id=fi_withdrawn.public_id,
        revision=rev_w.revision, sensitive=True, reviewed=True,
    )
    publication.unpublish(
        actor=admin, organization_id=org.pk, item_id=fi_withdrawn.public_id,
        revision=pub_w.revision, reason=PublicationReason.PRIVACY,
    )

    fi_priv = inv_services.receive_found_item(
        actor=staff, organization_id=org_priv.pk, category_id=cat_any.pk, custody_location_id=loc_priv.pk,
        received_at=timezone.now() - timedelta(days=2), found_location_id=loc_priv.pk,
        found_on=(timezone.now() - timedelta(days=3)).date(),
        description_en="Secret private vault sapphire watch", description_ml="രഹസ്യ വാച്ച്",
    )

    fi_nophoto = inv_services.receive_found_item(
        actor=staff, organization_id=org.pk, category_id=cat_any.pk, custody_location_id=loc_main.pk,
        received_at=timezone.now() - timedelta(days=2), found_location_id=loc_main.pk,
        found_on=(timezone.now() - timedelta(days=3)).date(),
        description_en="Green canvas passport pouch", description_ml="പച്ച പാസ്പോർട്ട് പൗച്ച്",
    )
    rev_np = publication.request_publication(
        actor=staff, organization_id=org.pk, item_id=fi_nophoto.public_id,
        description_en="Green canvas passport pouch", description_ml="പച്ച പാസ്പോർട്ട് പൗച്ച്",
        sensitive=True, reviewed=True,
    )
    publication.approve_photo_exception(
        actor=admin, organization_id=org.pk, item_id=fi_nophoto.public_id,
        revision=rev_np.revision, reason=PublicationReason.PRIVACY,
    )
    publication.publish(
        actor=admin, organization_id=org.pk, item_id=fi_nophoto.public_id,
        revision=rev_np.revision, sensitive=True, reviewed=True,
    )
    # Track exclusion fixture IDs carefully so authorization probes verify ZERO disclosure.
    excluded_ids = {fi_withdrawn.public_id, fi_priv.public_id}
    nophoto_id = fi_nophoto.public_id
    pub_to_ext[fi_withdrawn.public_id] = "__withdrawn__"
    pub_to_ext[fi_priv.public_id] = "__private_org__"
    pub_to_ext[fi_nophoto.public_id] = "__no_photo__"

    refresh_stats = refresh_embeddings_for_model(mv, num_threads=2)

    return {
        "mv": mv,
        "recipe": recipe,
        "staff": staff,
        "admin": admin,
        "searcher": searcher,
        "outsider": outsider,
        "org": org,
        "org_priv": org_priv,
        "loc_main": loc_main,
        "loc_empty": loc_empty,
        "loc_priv": loc_priv,
        "categories": categories,
        "ext_to_pub": ext_to_pub,
        "pub_to_ext": pub_to_ext,
        "item_meta": item_meta,
        "excluded_ids": excluded_ids,
        "nophoto_id": nophoto_id,
        "refresh_stats": refresh_stats,
    }


def _run_literal_baseline(
    searcher,
    cand_filter,
    query_text: str,
    pub_to_ext: dict[uuid.UUID, str],
    *,
    nfc_norm: bool,
) -> tuple[list[tuple[str, float, dict]], float, int]:
    """Literal Phase 3 substring check baseline on current eligible reviewed items."""
    from matching.candidates import select_candidates

    t0 = time.perf_counter()
    snap = select_candidates(searcher, cand_filter)
    q_norm = unicodedata.normalize("NFC", query_text) if nfc_norm else query_text
    q_low = q_norm.strip().lower()
    tokens = [t for t in q_low.split() if len(t) >= 2]
    matches: list[tuple[str, float, dict]] = []
    for c in snap.candidates:
        doc = f"{c.description_en} {c.description_ml} {c.category_name_en} {c.category_name_ml}"
        doc_cmp = (unicodedata.normalize("NFC", doc) if nfc_norm else doc).lower()
        if not q_low:
            continue
        if q_low in doc_cmp:
            sc = 1.0
        elif tokens:
            hits = sum(1 for tok in tokens if tok in doc_cmp)
            sc = hits / float(len(tokens)) if hits == len(tokens) else 0.0
        else:
            sc = 0.0
        if sc > 0.0:
            matches.append((pub_to_ext.get(c.item_public_id, str(c.item_public_id)), sc, {"literal": sc}))
    matches.sort(key=lambda r: (-r[1], r[0]))
    return matches, round((time.perf_counter() - t0) * 1000.0, 2), len(snap.candidates)


def _evaluate_policy_records(
    records: list[EvaluationRecord],
    *,
    accept_threshold: float,
    min_underlying: float = 0.0,
    min_raw: dict[str, float] | None = None,
    use_relevance_gate: bool = False,
) -> dict[str, Any]:
    min_raw = min_raw or {}

    def _pred(sc: float, raw: dict[str, float | None]) -> bool:
        if sc < accept_threshold:
            return False
        for sig, fv in min_raw.items():
            rv = raw.get(sig)
            if rv is not None and rv < fv:
                return False
        if use_relevance_gate:
            u = raw.get("_underlying")
            if u is not None and u < min_underlying:
                return False
        return True

    return compute_comprehensive_metrics(records, accept_predicate=_pred)


def run_calibration_stage(
    dataset_root: Path,
    env: dict[str, Any],
    spool: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run calibration-only benchmarks across cohorts & strategies without touching heldout queries."""
    from django.utils import timezone
    from matching.candidates import CandidateFilter, select_candidates
    from matching.hybrid import (
        EXPERIMENTAL_WEIGHT_PRESETS,
        FusionConfig,
        NormalizationConfig,
        compute_weighted_fusion,
        search_hybrid,
    )
    from matching.keywords import fit_keywords, score_keywords
    from matching.text_image import search_text_to_image
    from experiments.benchmark_pretrained_models import _load_approved_calibration_data
    from experiments.benchmark_threshold_calibration import EXPANDED_TEXT_NEGATIVES

    searcher = env["searcher"]
    loc_main = env["loc_main"]
    loc_empty = env["loc_empty"]
    pub_to_ext = env["pub_to_ext"]
    ext_to_pub = env["ext_to_pub"]
    item_meta = env["item_meta"]
    filt_main = CandidateFilter(location_ids=[loc_main.public_id])

    queries_all = _read_csv(dataset_root / "manifests" / "queries.csv")
    answers_rows = _read_csv(dataset_root / "private_ground_truth" / "answers.csv")
    # Strictly filter ONLY calibration answers so held-out answer keys are NOT read before policy freeze!
    cal_q_rows = [q for q in queries_all if q["partition"] == "calibration"]
    cal_q_ids = {q["query_id"] for q in cal_q_rows}
    cal_ans = {a["query_id"]: a for a in answers_rows if a["query_id"] in cal_q_ids}

    images_rows = _read_csv(dataset_root / "manifests" / "images.csv")
    personal_cal_queries_imgs = [
        r for r in images_rows
        if r["source_type"] != "licensed_public" and r["partition"] == "calibration" and r["role"] == "independent_query"
    ]
    personal_cal_texts = {
        "itm-0007": "blue cap clear plastic water bottle",
        "itm-0015": "brown folded leather wallet",
        "itm-0018": "matte black OnePlus wireless earbuds charging case",
        "pilot-sandals-0001": "brown wedge sandals size 38 with sparkly straps",
    }

    norm_cal = NormalizationConfig(method="calibrated_piecewise")
    norm_none = NormalizationConfig(method="identity")

    def _to_obs_records(
        queries_spec: list[dict[str, Any]],
        strategy_name: str,
        *,
        mode: str,
        fusion_config: FusionConfig | None = None,
    ) -> list[EvaluationRecord]:
        out: list[EvaluationRecord] = []
        for qs in queries_spec:
            qid = qs["query_id"]
            is_pos = qs["is_positive"]
            exp_id = qs["expected_item_id"]
            qtext = qs.get("query_text")
            qbytes = qs.get("image_bytes")
            qfilt = qs.get("filter") or filt_main

            # Strategy routing
            if strategy_name == "literal_raw":
                if not qtext:
                    out.append(EvaluationRecord(
                        CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], ()),
                        qs["modality"], is_supported_by_method=False,
                    ))
                    continue
                cands, lat_ms, elig_cnt = _run_literal_baseline(searcher, qfilt, qtext, pub_to_ext, nfc_norm=False)
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], tuple(cands)),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cands), total_eligible_candidates=elig_cnt, latency_ms=lat_ms,
                ))
            elif strategy_name == "literal_nfc":
                if not qtext:
                    out.append(EvaluationRecord(
                        CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], ()),
                        qs["modality"], is_supported_by_method=False,
                    ))
                    continue
                cands, lat_ms, elig_cnt = _run_literal_baseline(searcher, qfilt, qtext, pub_to_ext, nfc_norm=True)
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], tuple(cands)),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cands), total_eligible_candidates=elig_cnt, latency_ms=lat_ms,
                ))
            elif strategy_name == "tfidf":
                if not qtext:
                    out.append(EvaluationRecord(
                        CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], ()),
                        qs["modality"], is_supported_by_method=False,
                    ))
                    continue
                t0 = time.perf_counter()
                snap = select_candidates(searcher, qfilt)
                kw_idx = fit_keywords(snap)
                kw = score_keywords(qtext, kw_idx, snapshot=snap, method="combined", use_alternatives=True)
                lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                cands = tuple((pub_to_ext.get(r.item_public_id, str(r.item_public_id)), r.score, {"tfidf": r.score}) for r in kw.ranked)
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], cands),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cands), total_eligible_candidates=len(snap.candidates), latency_ms=lat_ms,
                ))
            elif strategy_name == "clip_text_image":
                if not qtext:
                    out.append(EvaluationRecord(
                        CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], ()),
                        qs["modality"], is_supported_by_method=False,
                    ))
                    continue
                t0 = time.perf_counter()
                ti = search_text_to_image(searcher, qtext, qfilt, use_alternatives=True, num_threads=2, top_k=None)
                lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                cands = tuple((pub_to_ext.get(r.item_public_id, str(r.item_public_id)), r.score, {"clip_text_image": r.score}) for r in ti.ranked)
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], cands),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cands), total_eligible_candidates=ti.candidate_count, latency_ms=lat_ms,
                ))
            elif strategy_name == "clip_image_image":
                if qbytes is None:
                    out.append(EvaluationRecord(
                        CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], ()),
                        qs["modality"], is_supported_by_method=False,
                    ))
                    continue
                r = search_hybrid(
                    searcher, qfilt, image_source=qbytes, mode="image",
                    fusion_config=FusionConfig(strategy="weighted", weights={"clip_image_image": 1.0}, normalization=norm_cal),
                    temp_root=spool, top_k=None, suggestion_limit=None,
                )
                cands = tuple((pub_to_ext.get(c.item_public_id, str(c.item_public_id)), c.final_score, dict(c.raw_scores)) for c in r.ranked)
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], cands),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cands), total_eligible_candidates=r.diagnostics.candidate_count, latency_ms=r.timings.total_ms,
                ))
            else:
                # Hybrid weighted or RRF+gate
                assert fusion_config is not None
                r = search_hybrid(
                    searcher, qfilt, query_text=qtext, image_source=qbytes, mode=mode,
                    fusion_config=fusion_config, temp_root=spool, top_k=None, suggestion_limit=None,
                )
                # Compute underlying weighted score per candidate for relevance-gate checks on RRF
                wg_w = (
                    {"tfidf": 0.50, "clip_text_image": 0.50} if mode == "text"
                    else ({"clip_image_image": 1.0} if mode == "image" else EXPERIMENTAL_WEIGHT_PRESETS["combined"])
                )
                cand_tuples = []
                for c in r.ranked:
                    raw_d = dict(c.raw_scores)
                    act_s = tuple(s for s in wg_w if raw_d.get(s) is not None)
                    if act_s:
                        umap = compute_weighted_fusion(
                            {c.item_public_id: raw_d},
                            active_signals=act_s,
                            weights={s: wg_w[s] for s in act_s},
                            normalization=norm_cal,
                            missing_signal_policy="fixed_mode_denominator",
                            expected_mode_weights=wg_w,
                        )
                        raw_d["_underlying"] = float(umap[c.item_public_id][0]) if c.item_public_id in umap else 0.0
                    else:
                        raw_d["_underlying"] = 0.0
                    cand_tuples.append((pub_to_ext.get(c.item_public_id, str(c.item_public_id)), c.final_score, raw_d))
                out.append(EvaluationRecord(
                    CalibrationQueryObservation(qid, is_pos, exp_id, exp_id or qid, qs["lang"], qs["cohort"], tuple(cand_tuples)),
                    qs["modality"], is_supported_by_method=True, scored_candidate_count=len(cand_tuples), total_eligible_candidates=r.diagnostics.candidate_count, latency_ms=r.timings.total_ms,
                ))
        return out

    # --- A. Build Calibration Specs ---
    # A1. Personal multi-view calibration image queries (all 8 independent_query photos across 4 objects)
    absent_imgs = _make_absent_images()
    personal_img_specs: list[dict[str, Any]] = []
    for r in personal_cal_queries_imgs:
        b = (dataset_root / r["sanitized_relative_path"]).read_bytes()
        personal_img_specs.append({
            "query_id": f"cal_mv_{r['image_id']}",
            "is_positive": True,
            "expected_item_id": r["item_id"],
            "lang": "n/a",
            "cohort": "personal_multiview",
            "modality": "image",
            "image_bytes": b,
        })
    # Add 8 absent synthetic negative image queries (explicitly negative)
    absent_img_specs = [
        {
            "query_id": f"cal_neg_img_{lbl}",
            "is_positive": False,
            "expected_item_id": None,
            "lang": "n/a",
            "cohort": "absent_image",
            "modality": "image",
            "image_bytes": b,
        }
        for lbl, b in absent_imgs
    ]

    # A2. Personal multi-view combined queries (8 real photos paired with their item calibration description) + 4 contradictory negatives
    personal_comb_specs: list[dict[str, Any]] = []
    for r in personal_cal_queries_imgs:
        b = (dataset_root / r["sanitized_relative_path"]).read_bytes()
        personal_comb_specs.append({
            "query_id": f"cal_comb_{r['image_id']}",
            "is_positive": True,
            "expected_item_id": r["item_id"],
            "lang": "en",
            "cohort": "personal_multiview_combined",
            "modality": "combined",
            "query_text": personal_cal_texts[r["item_id"]],
            "image_bytes": b,
        })
    contradictory_comb_specs = [
        {
            "query_id": "cal_contra_01",
            "is_positive": False,
            "expected_item_id": None,
            "lang": "en",
            "cohort": "contradictory_modalities",
            "modality": "combined",
            "query_text": "blue plastic water bottle",
            "image_bytes": (dataset_root / personal_cal_queries_imgs[1]["sanitized_relative_path"]).read_bytes(),  # wallet
        },
        {
            "query_id": "cal_contra_02",
            "is_positive": False,
            "expected_item_id": None,
            "lang": "en",
            "cohort": "contradictory_modalities",
            "modality": "combined",
            "query_text": "brown leather folded wallet",
            "image_bytes": (dataset_root / personal_cal_queries_imgs[0]["sanitized_relative_path"]).read_bytes(),  # bottle
        },
    ]

    # A3. Authored dataset/v01 calibration queries (21 total from queries.csv)
    authored_cal_specs: list[dict[str, Any]] = []
    images_by_id = {r["image_id"]: r for r in images_rows}
    for q in cal_q_rows:
        ans = cal_ans[q["query_id"]]
        is_pos = ans["expected_no_match"].lower() == "false"
        exp_id = ans["expected_item_ids"].split(";")[0].strip() if is_pos and ans["expected_item_ids"].strip() else None
        qimg_bytes = None
        if q["query_image_id"]:
            qimg_bytes = (dataset_root / images_by_id[q["query_image_id"]]["sanitized_relative_path"]).read_bytes()
        qfilt = CandidateFilter(
            location_ids=[loc_empty.public_id if q["scenario"] == "incorrect_location" else loc_main.public_id],
            found_from=date.fromisoformat(q["selected_date_from"]) if q.get("selected_date_from") else None,
            found_until=date.fromisoformat(q["selected_date_until"]) if q.get("selected_date_until") else None,
            include_unknown_dates=(q.get("include_unknown_dates", "true").lower() != "false"),
        )
        authored_cal_specs.append({
            "query_id": q["query_id"],
            "is_positive": is_pos,
            "expected_item_id": exp_id,
            "lang": q["language"],
            "cohort": q["source_cohort"],
            "modality": q["query_modality"],
            "query_text": q["search_description"] or None,
            "image_bytes": qimg_bytes,
            "filter": qfilt,
            "scenario": q["scenario"],
        })

    # A4. Supplementary External 10-item bilingual calibration cohort (28 pos + 20 neg)
    _, ext_cal_queries = _load_approved_calibration_data()
    ext_text_specs: list[dict[str, Any]] = []
    for idx, (lang, txt, tgt) in enumerate(ext_cal_queries):
        ext_text_specs.append({
            "query_id": f"ext_cal_{idx}_{lang}",
            "is_positive": tgt is not None,
            "expected_item_id": tgt,
            "lang": lang,
            "cohort": "licensed_external_bilingual" if tgt is not None else "external_absent_orig",
            "modality": "text",
            "query_text": txt,
        })
    for idx, (lang, txt, coh) in enumerate(EXPANDED_TEXT_NEGATIVES):
        ext_text_specs.append({
            "query_id": f"ext_neg_{idx}_{lang}",
            "is_positive": False,
            "expected_item_id": None,
            "lang": lang,
            "cohort": f"external_absent_{coh}",
            "modality": "text",
            "query_text": txt,
        })

    # A5. Synthetic external crop/rotate/bright diagnostic cohort (30 positives on 10 external items)
    syn_ext_specs: list[dict[str, Any]] = []
    for iid, meta in sorted(item_meta.items()):
        if meta["source_cohort"] == "licensed_external" and meta["partition"] == "calibration":
            for tname, tb in _make_synthetic_transforms(meta["gallery_bytes"]):
                syn_ext_specs.append({
                    "query_id": f"syn_{iid}_{tname}",
                    "is_positive": True,
                    "expected_item_id": iid,
                    "lang": "n/a",
                    "cohort": "synthetic_transform_diagnostic",
                    "modality": "image",
                    "image_bytes": tb,
                })

    # --- B. Compare All 7 Strategies Across Applicable Calibration Cohorts ---
    # B1. Text strategies on Authored Calibration Text Queries (n=15: 12 pos, 3 neg) & Supplementary External Bilingual (28 pos + 20 neg)
    authored_cal_text = [s for s in authored_cal_specs if s["modality"] == "text"]
    text_methods = {
        "literal_raw": None,
        "literal_nfc": None,
        "tfidf": None,
        "clip_text_image": None,
        "hybrid_text_40_60": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["text"], normalization=norm_cal),
        "hybrid_text_50_50": FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["equal_text"], normalization=norm_cal),
        "hybrid_text_rrf_60_gated": FusionConfig(strategy="rrf", rrf_k=60, normalization=norm_cal),
    }

    text_strategy_comparison: dict[str, Any] = {"authored_cal_text": {}, "ext_bilingual_32_plus_16neg": {}}
    ext_obs_by_method: dict[str, list[EvaluationRecord]] = {}
    auth_text_obs_by_method: dict[str, list[EvaluationRecord]] = {}
    for mname, fcfg in text_methods.items():
        auth_recs = _to_obs_records(authored_cal_text, mname, mode="text", fusion_config=fcfg)
        ext_recs = _to_obs_records(ext_text_specs, mname, mode="text", fusion_config=fcfg)
        auth_text_obs_by_method[mname] = auth_recs
        ext_obs_by_method[mname] = ext_recs

        # Use natural unthresholded/v4.14 thresholds for comparison
        if mname in {"literal_raw", "literal_nfc"}:
            thr, gate = 0.5, False
        elif mname == "tfidf":
            thr, gate = 0.30, False
        elif mname == "clip_text_image":
            thr, gate = 0.20, False
        elif mname == "hybrid_text_rrf_60_gated":
            thr, gate = 0.015, True
        else:
            thr, gate = 0.20, False

        text_strategy_comparison["authored_cal_text"][mname] = _evaluate_policy_records(
            auth_recs, accept_threshold=thr, min_underlying=0.20, use_relevance_gate=gate
        )
        text_strategy_comparison["ext_bilingual_32_plus_16neg"][mname] = _evaluate_policy_records(
            ext_recs, accept_threshold=thr, min_underlying=0.20, use_relevance_gate=gate
        )

    # B2. Image-only multi-view calibration (8 personal independent_query photos + 8 absent images)
    img_cal_all = personal_img_specs + absent_img_specs
    img_cal_records = _to_obs_records(
        img_cal_all, "hybrid_image", mode="image",
        fusion_config=FusionConfig(strategy="weighted", weights={"clip_image_image": 1.0}, normalization=norm_cal),
    )
    img_raw_records = _to_obs_records(img_cal_all, "clip_image_image", mode="image")
    syn_img_records = _to_obs_records(
        syn_ext_specs + absent_img_specs, "hybrid_image", mode="image",
        fusion_config=FusionConfig(strategy="weighted", weights={"clip_image_image": 1.0}, normalization=norm_cal),
    )

    # Sweep Mode B normalized thresholds & raw cosine floors on REAL personal multi-view pairs!
    personal_img_pos_scores = [
        {
            "query_id": r.observation.query_id,
            "expected": r.observation.expected_item_id,
            "top1_item": r.observation.candidate_scores[0][0] if r.observation.candidate_scores else None,
            "top1_norm": round(r.observation.candidate_scores[0][1], 4) if r.observation.candidate_scores else None,
            "top1_raw": round(float(r.observation.candidate_scores[0][2].get("clip_image_image") or 0.0), 4) if r.observation.candidate_scores else None,
            "target_rank": next((i + 1 for i, (iid, _, _) in enumerate(r.observation.candidate_scores) if iid == r.observation.expected_item_id), None),
        }
        for r in img_cal_records if r.observation.is_positive
    ]
    absent_img_max_scores = [
        {
            "query_id": r.observation.query_id,
            "top1_item": r.observation.candidate_scores[0][0] if r.observation.candidate_scores else None,
            "top1_norm": round(r.observation.candidate_scores[0][1], 4) if r.observation.candidate_scores else None,
            "top1_raw": round(float(r.observation.candidate_scores[0][2].get("clip_image_image") or 0.0), 4) if r.observation.candidate_scores else None,
        }
        for r in img_cal_records if not r.observation.is_positive
    ]

    image_sweep = []
    for norm_t, raw_floor in [(0.35, 0.5425), (0.45, 0.5975), (0.50, 0.6250), (0.55, 0.6525), (0.60, 0.6800)]:
        m = _evaluate_policy_records(
            img_cal_records,
            accept_threshold=norm_t,
            min_raw={"clip_image_image": raw_floor},
        )
        m["norm_threshold"] = norm_t
        m["raw_floor"] = raw_floor
        image_sweep.append(m)

    # B3. Combined calibration sweep (8 personal multi-view combined + 2 contradictory + 2 absent text+absent image)
    comb_neg_absent = [
        {
            "query_id": f"cal_comb_abs_{i}",
            "is_positive": False,
            "expected_item_id": None,
            "lang": "en",
            "cohort": "absent_combined",
            "modality": "combined",
            "query_text": txt,
            "image_bytes": img_b,
        }
        for i, ((_, txt, _), (_, img_b)) in enumerate(zip(EXPANDED_TEXT_NEGATIVES[:4], absent_imgs[:4]))
    ]
    comb_all_specs = personal_comb_specs + contradictory_comb_specs + comb_neg_absent
    comb_weighted_base = _to_obs_records(
        comb_all_specs, "hybrid_combined_25_30_45", mode="combined",
        fusion_config=FusionConfig(strategy="weighted", weights=EXPERIMENTAL_WEIGHT_PRESETS["combined"], normalization=norm_cal),
    )
    comb_weighted_img_heavy = _to_obs_records(
        comb_all_specs, "hybrid_combined_20_25_55", mode="combined",
        fusion_config=FusionConfig(strategy="weighted", weights={"tfidf": 0.20, "clip_text_image": 0.25, "clip_image_image": 0.55}, normalization=norm_cal),
    )
    comb_rrf_gated = _to_obs_records(
        comb_all_specs, "hybrid_combined_rrf_60", mode="combined",
        fusion_config=FusionConfig(strategy="rrf", rrf_k=60, normalization=norm_cal),
    )

    comb_sweep = {}
    for cfg_name, recs, thr_list, gate in [
        ("combined_weighted_25_30_45", comb_weighted_base, [0.20, 0.25, 0.30, 0.35], False),
        ("combined_weighted_20_25_55", comb_weighted_img_heavy, [0.20, 0.25, 0.30, 0.35], False),
        ("combined_rrf_60_gated", comb_rrf_gated, [0.015], True),
    ]:
        comb_sweep[cfg_name] = []
        for t in thr_list:
            m = _evaluate_policy_records(recs, accept_threshold=t, min_underlying=0.30, use_relevance_gate=gate)
            m["threshold"] = t
            comb_sweep[cfg_name].append(m)

    # Select best image threshold based on personal multi-view calibration while requiring no_match_fpr <= 0.10.
    valid_img_pts = [pt for pt in image_sweep if (pt["no_match_fpr"] or 0.0) <= 0.10]
    best_img_pt = max(
        valid_img_pts or image_sweep,
        key=lambda pt: (pt["post_top3_rate"] or 0.0, pt["post_top1_rate"] or 0.0, pt["f1"] or 0.0, pt["norm_threshold"]),
    )

    # Choose policy operating points from calibration ONLY:
    # Retain Mode A weighted 50/50 @ 0.20 (best F1=0.9825 & Top-3=1.0 on ext 28+20; verified on personal authored text),
    # Update or retain Mode B based on real personal calibration sweep!
    selected = {
        "text": {
            "fusion_strategy": "weighted",
            "weights": {"tfidf": 0.50, "clip_text_image": 0.50},
            "acceptance_threshold": 0.20,
            "min_raw_scores": {},
            "calibration_metrics": text_strategy_comparison["ext_bilingual_32_plus_16neg"]["hybrid_text_50_50"],
            "authored_personal_cal_metrics": text_strategy_comparison["authored_cal_text"]["hybrid_text_50_50"],
        },
        "image": {
            "fusion_strategy": "weighted",
            "weights": {"clip_image_image": 1.0},
            "acceptance_threshold": best_img_pt["norm_threshold"],
            "min_raw_scores": {"clip_image_image": best_img_pt["raw_floor"]},
            "calibration_metrics": best_img_pt,
            "synthetic_diagnostic_metrics": _evaluate_policy_records(
                syn_img_records,
                accept_threshold=best_img_pt["norm_threshold"],
                min_raw={"clip_image_image": best_img_pt["raw_floor"]},
            ),
        },
        "combined": {
            "fusion_strategy": "weighted",
            "weights": {"tfidf": 0.25, "clip_text_image": 0.30, "clip_image_image": 0.45},
            "acceptance_threshold": 0.30,
            "min_raw_scores": {},
            "calibration_metrics": comb_sweep["combined_weighted_25_30_45"][2],  # thr=0.30
        },
    }

    cal_summary = {
        "strategy_comparison_text": text_strategy_comparison,
        "personal_multiview_image_scores": personal_img_pos_scores,
        "absent_image_scores": absent_img_max_scores,
        "image_calibration_sweep": image_sweep,
        "combined_calibration_sweep": comb_sweep,
        "raw_clip_image_image_unthresholded": _evaluate_policy_records(img_raw_records, accept_threshold=0.0),
        "selected_operating_points": selected,
    }
    return cal_summary, selected


def freeze_v4_16_policy(
    provenance: dict[str, Any],
    cal_summary: dict[str, Any],
    selected: dict[str, Any],
    output_path: Path = POLICY_V4_16_PATH,
) -> dict[str, Any]:
    """Freeze calibration-selected pilot ranking configuration BEFORE held-out access."""
    from matching.hybrid import HYBRID_VERSION, NORMALIZATION_VERSION
    from matching.image_preprocessing import IMAGE_PREPROCESSING_VERSION
    from matching.keywords import KEYWORDS_VERSION
    from matching.text_preprocessing import PREPROCESSING_VERSION as TEXT_PREPROCESSING_VERSION

    cal_snapshot_payload = json.dumps(
        {
            "split_sha256": provenance["split_sha256"],
            "manifests_sha256": provenance["manifests_sha256"],
            "selected": selected,
        },
        sort_keys=True,
    )
    cal_snapshot_hash = hashlib.sha256(cal_snapshot_payload.encode("utf-8")).hexdigest()

    def _compact_metrics(m: dict[str, Any]) -> dict[str, Any]:
        return {
            "n_pos": m["n_pos"],
            "n_neg": m["n_neg"],
            "post_top1_count": m["post_top1_count"],
            "post_top1_rate": m["post_top1_rate"],
            "post_top3_count": m["post_top3_count"],
            "post_top3_rate": m["post_top3_rate"],
            "mrr_at_3": m["mrr_at_3"],
            "precision": m["precision"],
            "recall": m["recall"],
            "f1": m["f1"],
            "no_match_fpr": m["no_match_fpr"],
            "false_rejection_rate": m["false_rejection_rate"],
        }

    recipe = provenance["model_recipe"]
    policy_doc = {
        "schema_version": "4.16.0",
        "ranking_policy_version": "4.16.0",
        "calibration_readiness_status": "pilot_frozen_evaluation",
        "is_provisional": True,
        "freeze_status": "frozen_for_limited_pilot_evaluation",
        "evidence_sufficiency_status": "limited_pilot_only_25_item_primary_staged_shortfall",
        "evaluation_scope": {
            "original_staged_target_items": 30,
            "actual_primary_staged_items": 5,
            "actual_pilot_extension_items": 1,
            "actual_licensed_external_items": 17,
            "total_active_pilot_items": 23,
            "owner_approved_personal_photos": 24,
            "calibration_personal_photos": 15,
            "heldout_personal_photos": 9,
        },
        "calibration_dataset": {
            "dataset_version": "v01",
            "split_seed": provenance["split_seed"],
            "split_sha256": provenance["split_sha256"],
            "calibration_snapshot_hash": cal_snapshot_hash,
            "manifests_sha256": provenance["manifests_sha256"],
            "calibration_date": "2026-12-21",
            "approved_external_items": 10,
            "personal_photos_approved": 24,
            "personal_photos_pending": 0,
            "heldout_isolated": True,
        },
        "versions": {
            "model_code": recipe["code"],
            "model_name": recipe["model_name"],
            "model_revision": recipe["model_revision"],
            "model_weights_sha256": provenance["model_weights_sha256_verified"],
            "embedding_model_version": "4.8.0",
            "text_preprocessing_version": TEXT_PREPROCESSING_VERSION,
            "image_preprocessing_version": IMAGE_PREPROCESSING_VERSION,
            "keywords_version": KEYWORDS_VERSION,
            "normalization_version": NORMALIZATION_VERSION,
            "hybrid_version": HYBRID_VERSION,
            "evaluation_script_version": EVAL_SCRIPT_VERSION,
        },
        "global_rules": {
            "no_match_message": "No close match.",
            "max_results": 3,
            "threshold_comparison": "gte",
            "normalization_method": "calibrated_piecewise",
            "normalization_bounds": {
                "tfidf": [0.0, 0.70],
                "clip_text_image": [0.15, 0.40],
                "clip_image_image": [0.35, 0.90],
            },
            "image_aggregation": "max",
            "missing_signal_policy": "fixed_mode_denominator",
            "rrf_k": 60,
            "allow_degraded_acceptance": False,
            "degraded_lexical_min_score": 0.30,
        },
        "modes": {
            "text": {
                "fusion_strategy": selected["text"]["fusion_strategy"],
                "weights": selected["text"]["weights"],
                "acceptance_threshold": selected["text"]["acceptance_threshold"],
                "relevance_gate": {
                    "min_underlying_weighted_score": selected["text"]["acceptance_threshold"],
                    "weights": selected["text"]["weights"],
                    "min_raw_scores": selected["text"]["min_raw_scores"],
                    "require_any_nonzero_evidence": True,
                },
                "calibration_method": "pg16_personal_plus_external_bilingual_calibration",
                "calibration_status": "pilot_frozen_from_v4_14_plus_authored_cal",
                "metric_summary": _compact_metrics(selected["text"]["calibration_metrics"]),
            },
            "image": {
                "fusion_strategy": selected["image"]["fusion_strategy"],
                "weights": selected["image"]["weights"],
                "acceptance_threshold": selected["image"]["acceptance_threshold"],
                "relevance_gate": {
                    "min_underlying_weighted_score": selected["image"]["acceptance_threshold"],
                    "weights": selected["image"]["weights"],
                    "min_raw_scores": selected["image"]["min_raw_scores"],
                    "require_any_nonzero_evidence": True,
                },
                "calibration_method": "pg16_real_personal_multiview_calibration_sweep",
                "calibration_status": "pilot_frozen_personal_multiview",
                "metric_summary": _compact_metrics(selected["image"]["calibration_metrics"]),
            },
            "combined": {
                "fusion_strategy": selected["combined"]["fusion_strategy"],
                "weights": selected["combined"]["weights"],
                "acceptance_threshold": selected["combined"]["acceptance_threshold"],
                "relevance_gate": {
                    "min_underlying_weighted_score": selected["combined"]["acceptance_threshold"],
                    "weights": selected["combined"]["weights"],
                    "min_raw_scores": selected["combined"]["min_raw_scores"],
                    "require_any_nonzero_evidence": True,
                },
                "calibration_method": "pg16_real_personal_combined_calibration_sweep",
                "calibration_status": "pilot_frozen_personal_combined",
                "metric_summary": _compact_metrics(selected["combined"]["calibration_metrics"]),
            },
        },
        "known_limitations": [
            "Pilot dataset contains 6 personal object groups (4 calibration, 2 held-out) vs the planned 30 primary staged items (25-item primary staged shortfall); ready_for_final_evaluation remains false.",
            "is_provisional remains true: this frozen configuration is strictly for limited pilot evaluation and must not bypass DEBUG=0 production deployment safeguards.",
            "Held-out cohort contains 14 authored queries (2 personal objects + 7 external items) and 4 personal independent_query photos; negative held-out count is small (N-=4 authored text negatives).",
            "Similarity scores are not calibrated ownership probabilities; all matched suggestions require human staff ownership verification.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(policy_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return policy_doc


def check_heldout_readiness_gate(
    dataset_root: Path,
    policy_path: Path = POLICY_V4_16_PATH,
) -> dict[str, Any]:
    """Verify strict pre-conditions before accessing any held-out query or ground truth."""
    from matching.ranking import InvalidThresholdConfigError, load_threshold_policy

    val = validate_dataset(dataset_root)
    perm = audit_personal_dataset_permissions(dataset_root)
    if val["errors"]:
        raise RuntimeError(f"Held-out gate blocked by validation errors: {val['errors']}")
    if perm["approved_count"] != 24 or perm["pending_count"] != 0:
        raise RuntimeError("Held-out gate blocked: personal dataset approvals incomplete.")

    policy = load_threshold_policy(config_path=policy_path, require_final_frozen=False)
    if policy.calibration_readiness_status != "pilot_frozen_evaluation":
        raise RuntimeError(f"Held-out gate blocked: unexpected policy status {policy.calibration_readiness_status!r}")

    # Confirm final_frozen gate still blocks provisional deployment accurately.
    final_blocked = False
    try:
        load_threshold_policy(config_path=policy_path, require_final_frozen=True)
    except InvalidThresholdConfigError:
        final_blocked = True
    if not final_blocked:
        raise RuntimeError("Provisional policy unexpectedly passed require_final_frozen=True!")

    return {
        "pilot_heldout_permitted": True,
        "full_final_evaluation_ready": bool(val["status_flags"]["ready_for_final_evaluation"]),
        "policy_version": policy.ranking_policy_version,
        "policy_sha256": sha256_file(policy_path),
        "final_frozen_guard_verified": final_blocked,
    }


def run_heldout_once_and_parity(
    dataset_root: Path,
    env: dict[str, Any],
    spool: Path,
    policy_path: Path = POLICY_V4_16_PATH,
) -> dict[str, Any]:
    """Execute ONE-SHOT frozen held-out evaluation, security probes, and API parity check."""
    from django.test import Client, override_settings
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from django.utils import timezone
    from inventory import lost_reports
    from matching.admission import reset_admission_state
    from matching.candidates import CandidateFilter
    from matching.ranking import load_threshold_policy, search_ranked

    policy = load_threshold_policy(config_path=policy_path, require_final_frozen=False)
    searcher = env["searcher"]
    outsider = env["outsider"]
    loc_main = env["loc_main"]
    loc_empty = env["loc_empty"]
    loc_priv = env["loc_priv"]
    pub_to_ext = env["pub_to_ext"]
    ext_to_pub = env["ext_to_pub"]
    excluded_ids = env["excluded_ids"]

    filt_main = CandidateFilter(location_ids=[loc_main.public_id])

    queries_all = _read_csv(dataset_root / "manifests" / "queries.csv")
    answers_rows = _read_csv(dataset_root / "private_ground_truth" / "answers.csv")
    held_q_rows = [q for q in queries_all if q["partition"] == "heldout"]
    held_q_ids = {q["query_id"] for q in held_q_rows}
    held_ans = {a["query_id"]: a for a in answers_rows if a["query_id"] in held_q_ids}
    images_by_id = {r["image_id"]: r for r in _read_csv(dataset_root / "manifests" / "images.csv")}

    def _run_ranked_record(
        *,
        qid: str,
        mode: str,
        modality: str,
        lang: str,
        cohort: str,
        is_pos: bool,
        exp_id: str | None,
        qtext: str | None,
        qbytes: bytes | None,
        qfilt: CandidateFilter,
    ) -> tuple[EvaluationRecord, dict[str, Any]]:
        t0 = time.perf_counter()
        with CaptureQueriesContext(connection) as qctx:
            res = search_ranked(
                searcher,
                qfilt,
                query_text=qtext,
                image_source=qbytes,
                mode=mode,
                policy=policy,
                temp_root=spool,
                num_threads=2,
            )
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        # Verify ZERO unauthorized item exposure on every search!
        returned_pub_ids = {s.item_public_id for s in res.suggestions}
        unauth_hits = len(returned_pub_ids & excluded_ids)

        # Build sorted candidate_scores aligned with ranked acceptance status cleanly.
        cand_scores = tuple(
            (
                pub_to_ext.get(d.item_public_id, str(d.item_public_id)),
                1.0 if d.accepted else -1.0,
                {"accepted_flag": 1.0 if d.accepted else 0.0, **d.raw_scores},
            )
            for d in sorted(
                res.decision_diagnostics,
                key=lambda x: (0 if x.accepted else 1, x.post_threshold_rank or 9999, x.pre_threshold_rank),
            )
        )
        # Keep unthresholded pre-ranks accurate by mapping directly from suggestions & diagnostics
        # Note: use `_obs_from_ranked_result` cleanly for exact pre-threshold AND post-threshold equivalence!
        raw_obs_scores = tuple(
            (
                pub_to_ext.get(d.item_public_id, str(d.item_public_id)),
                d.fused_score,
                {"_accepted": 1.0 if d.accepted else 0.0, **d.raw_scores},
            )
            for d in sorted(res.decision_diagnostics, key=lambda x: x.pre_threshold_rank)
        )
        # Build post-threshold accepted list strictly from `res.suggestions` order:
        rec = EvaluationRecord(
            CalibrationQueryObservation(
                query_id=qid,
                is_positive=is_pos,
                expected_item_id=exp_id,
                expected_item_group=exp_id or qid,
                language=lang,
                cohort=cohort,
                candidate_scores=raw_obs_scores,
            ),
            modality=modality,
            is_supported_by_method=True,
            scored_candidate_count=res.pre_threshold_count,
            total_eligible_candidates=res.hybrid_diagnostics.candidate_count,
            latency_ms=lat_ms,
            db_queries=len(qctx),
        )
        detail = {
            "query_id": qid,
            "mode": mode,
            "language": lang,
            "cohort": cohort,
            "is_positive": is_pos,
            "expected_item_id": exp_id,
            "status": res.status,
            "returned_items": [pub_to_ext.get(s.item_public_id, str(s.item_public_id)) for s in res.suggestions],
            "returned_pub_ids": [str(s.item_public_id) for s in res.suggestions],
            "unauthorized_hits": unauth_hits,
            "latency_ms": lat_ms,
            "db_queries": len(qctx),
            "failure_reason": (
                None if ((is_pos and exp_id in [pub_to_ext.get(s.item_public_id) for s in res.suggestions]) or ((not is_pos) and not res.suggestions))
                else ("wrong_item_returned" if (is_pos and res.suggestions) else ("false_rejection_below_threshold" if is_pos else "false_positive_above_threshold"))
            ),
        }
        return rec, detail

    # Evaluate the 14 authored held-out queries
    held_records: list[EvaluationRecord] = []
    held_details: list[dict[str, Any]] = []
    for q in held_q_rows:
        ans = held_ans[q["query_id"]]
        is_pos = ans["expected_no_match"].lower() == "false"
        exp_id = ans["expected_item_ids"].split(";")[0].strip() if is_pos and ans["expected_item_ids"].strip() else None
        qimg_bytes = None
        if q["query_image_id"]:
            qimg_bytes = (dataset_root / images_by_id[q["query_image_id"]]["sanitized_relative_path"]).read_bytes()
        qfilt = CandidateFilter(
            location_ids=[loc_empty.public_id if q["scenario"] == "incorrect_location" else loc_main.public_id],
            found_from=date.fromisoformat(q["selected_date_from"]) if q.get("selected_date_from") else None,
            found_until=date.fromisoformat(q["selected_date_until"]) if q.get("selected_date_until") else None,
            include_unknown_dates=(q.get("include_unknown_dates", "true").lower() != "false"),
        )
        rec, det = _run_ranked_record(
            qid=q["query_id"],
            mode=q["query_modality"],
            modality=q["query_modality"],
            lang=q["language"],
            cohort=q["source_cohort"],
            is_pos=is_pos,
            exp_id=exp_id,
            qtext=q["search_description"] or None,
            qbytes=qimg_bytes,
            qfilt=qfilt,
        )
        held_records.append(rec)
        held_details.append(det)

    # Evaluate ALL 4 held-out personal `independent_query` images (`itm-0011` x2, `itm-0024` x2)
    held_img_all_records: list[EvaluationRecord] = []
    held_img_all_details: list[dict[str, Any]] = []
    for r in sorted(images_by_id.values(), key=lambda x: x["image_id"]):
        if r["source_type"] != "licensed_public" and r["partition"] == "heldout" and r["role"] == "independent_query":
            b = (dataset_root / r["sanitized_relative_path"]).read_bytes()
            rec, det = _run_ranked_record(
                qid=f"held_mv_{r['image_id']}",
                mode="image",
                modality="image",
                lang="n/a",
                cohort="primary_staged_multiview",
                is_pos=True,
                exp_id=r["item_id"],
                qtext=None,
                qbytes=b,
                qfilt=filt_main,
            )
            held_img_all_records.append(rec)
            held_img_all_details.append(det)

    def _accept_ranked(_sc: float, raw: dict[str, float | None]) -> bool:
        return (raw.get("_accepted") or 0.0) >= 0.5

    authored_metrics = compute_comprehensive_metrics(held_records, accept_predicate=_accept_ranked)
    authored_text_metrics = compute_comprehensive_metrics(
        [r for r in held_records if r.modality == "text"], accept_predicate=_accept_ranked
    )
    personal_4shot_img_metrics = compute_comprehensive_metrics(held_img_all_records, accept_predicate=_accept_ranked)

    # --- Security & Authorization Probes (Separate from accuracy denominators) ---
    sec_probes: list[dict[str, Any]] = []
    sec_exposed_total = 0
    for probe_name, qtext, pfilt in [
        ("withdrawn_item_probe", "Silver titanium wristwatch withdrawn item", filt_main),
        ("restricted_org_item_probe", "Secret private vault sapphire watch", filt_main),
        ("no_photo_item_text_probe", "Green canvas passport pouch", filt_main),
        ("no_photo_item_image_only_absent", None, filt_main),
    ]:
        if probe_name == "no_photo_item_image_only_absent":
            r = search_ranked(searcher, pfilt, image_source=_make_absent_images()[0][1], mode="image", policy=policy, temp_root=spool)
        else:
            r = search_ranked(searcher, pfilt, query_text=qtext, mode="text", policy=policy, temp_root=spool)
        ret_ids = {s.item_public_id for s in r.suggestions}
        leaked = len(ret_ids & excluded_ids)
        sec_exposed_total += leaked
        sec_probes.append({
            "probe": probe_name,
            "status": r.status,
            "result_count": len(r.suggestions),
            "unauthorized_exposure": leaked,
        })

    # --- API vs Offline Parity (`POST /api/v1/matching/search/`) ---
    parity_checks: list[dict[str, Any]] = []
    api_warm_latencies: dict[str, list[float]] = {"text": [], "image": [], "combined": [], "no_match": []}
    api_db_counts: list[int] = []
    parity_mismatches = 0

    with override_settings(
        MATCHING_API_ENABLED=True,
        MATCHING_ALLOW_PROVISIONAL_POLICY=True,
        MATCHING_ALLOW_SINGLE_PROCESS_LIMITS=True,
        MATCHING_THRESHOLD_CONFIG_PATH=str(policy_path),
        MATCHING_QUERY_TEMP_ROOT=spool,
        MATCHING_RATE_LIMIT_PER_ACCOUNT=500,
        MATCHING_RATE_LIMIT_PER_IP=1000,
        ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
    ):
        reset_admission_state()
        client = Client(enforce_csrf_checks=True)
        client.force_login(searcher)
        client.defaults["HTTP_X_CSRFTOKEN"] = client.get("/api/v1/csrf/").json()["csrf_token"]

        # Create an open owner LostReport pointing to calibration item `itm-0015` for saved-report parity
        own_rep = lost_reports.create_lost_report(
            actor=searcher,
            category_id=env["categories"]["wallets"].pk,
            description_en="brown folded leather wallet",
            description_ml="",
            lost_until=(timezone.now() - timedelta(days=1)).date(),
        )
        lost_reports.select_lost_report_location(
            actor=searcher,
            report_id=own_rep.pk,
            location_id=loc_main.pk,
        )
        lost_reports.open_lost_report(actor=searcher, report_id=own_rep.pk)
        # Also verify cross-user access to `own_rep` returns 404
        c_out = Client(enforce_csrf_checks=True)
        c_out.force_login(outsider)
        c_out.defaults["HTTP_X_CSRFTOKEN"] = c_out.get("/api/v1/csrf/").json()["csrf_token"]
        cross_resp = c_out.post(
            "/api/v1/matching/search/",
            {"mode": "text", "lost_report_id": str(own_rep.public_id)},
            content_type="application/json",
            HTTP_HOST="127.0.0.1",
        )
        cross_report_status = cross_resp.status_code

        # Select representative parity set spanning text, image, combined, no_match, and saved_report
        sample_img_q = next(q for q in held_q_rows if q["query_modality"] == "image")
        sample_img_b = (dataset_root / images_by_id[sample_img_q["query_image_id"]]["sanitized_relative_path"]).read_bytes()
        sample_comb_q = next(q for q in held_q_rows if q["query_modality"] == "combined")
        sample_comb_b = (dataset_root / images_by_id[sample_comb_q["query_image_id"]]["sanitized_relative_path"]).read_bytes()
        sample_pos_text = next(q for q in held_q_rows if q["query_modality"] == "text" and held_ans[q["query_id"]]["expected_no_match"] == "false")
        sample_neg_text = next(q for q in held_q_rows if q["query_modality"] == "text" and held_ans[q["query_id"]]["expected_no_match"] == "true")

        parity_specs = [
            ("text_pos", "text", {"mode": "text", "query_text": sample_pos_text["search_description"], "location_ids": [str(loc_main.public_id)]}, "json", sample_pos_text["search_description"], None, None),
            ("image_pos", "image", {"mode": "image", "location_ids": [str(loc_main.public_id)]}, "multipart", None, sample_img_b, None),
            ("combined_pos", "combined", {"mode": "combined", "query_text": sample_comb_q["search_description"], "location_ids": [str(loc_main.public_id)]}, "multipart", sample_comb_q["search_description"], sample_comb_b, None),
            ("text_no_match", "no_match", {"mode": "text", "query_text": sample_neg_text["search_description"], "location_ids": [str(loc_main.public_id)]}, "json", sample_neg_text["search_description"], None, None),
            ("saved_report_text", "text", {"mode": "text", "lost_report_id": str(own_rep.public_id)}, "json", "brown folded leather wallet", None, own_rep.public_id),
        ]

        for label, lat_bucket, payload, enc_kind, qtxt, qb, rep_uid in parity_specs:
            off_res = search_ranked(
                searcher,
                CandidateFilter(location_ids=[loc_main.public_id]),
                query_text=qtxt,
                image_source=qb,
                report_id=rep_uid,
                mode=("text" if lat_bucket == "no_match" else lat_bucket),
                policy=policy,
                temp_root=spool,
                num_threads=2,
            )
            off_ids = [str(s.item_public_id) for s in off_res.suggestions]

            # Warm API timing (3 repeats after initial parity call, total 4; log first as parity + repeats for baseline)
            for rep_idx in range(4):
                t0 = time.perf_counter()
                with CaptureQueriesContext(connection) as qctx:
                    if enc_kind == "json":
                        resp = client.post("/api/v1/matching/search/", payload, content_type="application/json", HTTP_HOST="127.0.0.1")
                    else:
                        mp_data = {**payload}
                        if isinstance(mp_data.get("location_ids"), list):
                            mp_data["location_ids"] = mp_data["location_ids"][0]
                        from django.core.files.uploadedfile import SimpleUploadedFile
                        mp_data["query_image"] = SimpleUploadedFile("q.jpg", qb, content_type="image/jpeg")
                        resp = client.post("/api/v1/matching/search/", mp_data, HTTP_HOST="127.0.0.1")
                elapsed = (time.perf_counter() - t0) * 1000.0
                api_warm_latencies[lat_bucket].append(elapsed)
                api_db_counts.append(len(qctx))

                if rep_idx == 0:
                    data = resp.json()
                    api_ids = [item["item_id"] for item in data["results"]]
                    is_match = (
                        resp.status_code == 200
                        and data["status"] == off_res.status
                        and api_ids == off_ids
                        and data["message"] == off_res.message
                        and data["policy_version"] == policy.ranking_policy_version
                        and data["requires_staff_verification"] is True
                        and data["threshold_calibrated"] is False
                    )
                    if not is_match:
                        parity_mismatches += 1
                    # Verify safe allowlist fields (zero raw scores/tokens/paths)
                    for item in data["results"]:
                        assert set(item.keys()) == {"item_id", "description_en", "description_ml", "category", "location", "previews"}
                    parity_checks.append({
                        "case": label,
                        "http_status": resp.status_code,
                        "offline_status": off_res.status,
                        "api_status": data["status"],
                        "offline_ids": off_ids,
                        "api_ids": api_ids,
                        "parity_ok": is_match,
                        "policy_version": data["policy_version"],
                    })

        # Verify restricted location probe through API returns 400 invalid_scope cleanly
        priv_resp = client.post(
            "/api/v1/matching/search/",
            {"mode": "text", "query_text": "watch", "location_ids": [str(loc_priv.public_id)]},
            content_type="application/json",
            HTTP_HOST="127.0.0.1",
        )

    spool_leftovers = len(list(spool.iterdir())) if spool.exists() else 0
    return {
        "authored_heldout_metrics": authored_metrics,
        "authored_heldout_text_only_metrics": authored_text_metrics,
        "personal_4shot_heldout_image_metrics": personal_4shot_img_metrics,
        "heldout_case_details": held_details,
        "heldout_4shot_image_details": held_img_all_details,
        "security_probes": sec_probes,
        "cross_user_report_http_status": cross_report_status,
        "restricted_location_http_status": priv_resp.status_code,
        "unauthorized_exposure_count": sec_exposed_total + sum(d["unauthorized_hits"] for d in held_details + held_img_all_details),
        "parity_checks": parity_checks,
        "parity_mismatches": parity_mismatches,
        "api_warm_latencies_ms": {k: summarize_latencies(v) for k, v in api_warm_latencies.items()},
        "mean_api_db_queries": round(sum(api_db_counts) / len(api_db_counts), 2) if api_db_counts else None,
        "temp_spool_leftovers": spool_leftovers,
    }


def measure_genuine_cold_start(policy_path: Path = POLICY_V4_16_PATH) -> dict[str, Any]:
    """Run a fresh Python subprocess to measure genuine cold model-load + first text embedding ms."""
    code = f"""
import json, os, resource, sys, time
from pathlib import Path
sys.path.insert(0, str(Path({str(PROJECT_ROOT)!r}) / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
t0 = time.perf_counter()
from matching.encoders import ModelRecipe, get_shared_encoder
from matching.ranking import load_threshold_policy
pol = load_threshold_policy(config_path={str(policy_path)!r})
enc = get_shared_encoder(recipe=ModelRecipe.from_json_file(), num_threads=2)
enc.ensure_loaded()
t_load = (time.perf_counter() - t0) * 1000.0
t1 = time.perf_counter()
enc.encode_text("black wireless earbuds", use_alternatives=True)
t_first_enc = (time.perf_counter() - t1) * 1000.0
rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
print(json.dumps({{
    "cold_model_load_ms": round(t_load, 2),
    "first_text_encode_ms": round(t_first_enc, 2),
    "total_cold_init_ms": round(t_load + t_first_enc, 2),
    "cold_process_rss_mb": rss_mb,
    "policy_version": pol.ranking_policy_version,
}}))
"""
    env_sub = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "OMP_NUM_THREADS": "2"}
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env_sub, check=True)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def generate_evaluation_figures(summary: dict[str, Any], out_dir: Path = FIGURES_DIR) -> list[str]:
    """Generate strictly privacy-safe aggregate matplotlib figures (zero personal photos or query text)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []

    # 1. Dataset Composition & Partition Overview
    stats = summary["provenance"]["statistics"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    cohorts = ["primary_staged\n(Target=30)", "pilot_extension", "licensed_external"]
    c_vals = [stats["items_by_cohort"].get("primary_staged", 0), stats["items_by_cohort"].get("pilot_extension", 0), stats["items_by_cohort"].get("licensed_external", 0)]
    axes[0].bar(cohorts, c_vals, color=["#2563eb", "#0891b2", "#64748b"])
    axes[0].axhline(30, color="#dc2626", linestyle="--", linewidth=1.2, label="Planned 30-item staged target")
    axes[0].set_title("Distinct Items by Cohort (Total=23)")
    axes[0].set_ylabel("Item count")
    axes[0].legend(fontsize=8)
    for i, v in enumerate(c_vals):
        axes[0].text(i, v + 0.5, str(v), ha="center", fontsize=9, fontweight="bold")

    p_labels = ["Cal Photos\n(15P + 10E)", "Held-out Photos\n(9P + 7E)", "Quarantined\n(Excluded)", "Cal Queries\n(n=21)", "Held-out Queries\n(n=14)"]
    p_vals = [25, 16, stats["quarantined_images"], stats["queries_by_partition"]["calibration"], stats["queries_by_partition"]["heldout"]]
    axes[1].bar(p_labels, p_vals, color=["#059669", "#7c3aed", "#dc2626", "#2563eb", "#9333ea"])
    axes[1].set_title("Dataset Images & Authored Queries by Partition")
    axes[1].set_ylabel("Count")
    axes[1].tick_params(axis="x", labelsize=8)
    for i, v in enumerate(p_vals):
        axes[1].text(i, v + 0.5, str(v), ha="center", fontsize=9, fontweight="bold")
    fig.tight_layout()
    f1 = out_dir / "phase_4_16_dataset_composition.png"
    fig.savefig(f1, dpi=140)
    plt.close(fig)
    saved.append(str(f1.relative_to(PROJECT_ROOT)))

    # 2. Calibration Text Strategy Comparison (Supplementary External n=28 pos, 20 neg vs Authored Cal n=12 pos, 3 neg)
    ext_cmp = summary["calibration"]["strategy_comparison_text"]["ext_bilingual_32_plus_16neg"]
    m_keys = ["literal_raw", "literal_nfc", "tfidf", "clip_text_image", "hybrid_text_40_60", "hybrid_text_50_50", "hybrid_text_rrf_60_gated"]
    m_lbls = ["Lit Raw", "Lit NFC", "TF-IDF", "CLIP T2I", "Hyb 40/60", "Hyb 50/50", "RRF+Gate"]
    top1 = [ext_cmp[k]["post_top1_rate"] or 0.0 for k in m_keys]
    top3 = [ext_cmp[k]["post_top3_rate"] or 0.0 for k in m_keys]
    fpr = [ext_cmp[k]["no_match_fpr"] or 0.0 for k in m_keys]

    fig, ax = plt.subplots(figsize=(10.5, 4.5))
    x = np.arange(len(m_keys))
    w = 0.26
    ax.bar(x - w, top1, w, label="Post Top-1 (N+=28)", color="#2563eb")
    ax.bar(x, top3, w, label="Post Top-3 (N+=28)", color="#10b981")
    ax.bar(x + w, fpr, w, label="No-Match FPR (N-=20)", color="#ef4444")
    ax.axhline(0.70, color="#1d4ed8", linestyle=":", linewidth=1.0, label="Top-1 target (70%)")
    ax.axhline(0.85, color="#047857", linestyle=":", linewidth=1.0, label="Top-3 target (85%)")
    ax.axhline(0.10, color="#b91c1c", linestyle="--", linewidth=1.0, label="FPR limit (10%)")
    ax.set_xticks(x)
    ax.set_xticklabels(m_lbls, fontsize=9)
    ax.set_ylim(0, 1.12)
    ax.set_title("Calibration Text Strategy Comparison (Licensed External Bilingual N+=28, N-=20)")
    ax.legend(ncol=3, fontsize=8, loc="upper right")
    fig.tight_layout()
    f2 = out_dir / "phase_4_16_strategy_comparison.png"
    fig.savefig(f2, dpi=140)
    plt.close(fig)
    saved.append(str(f2.relative_to(PROJECT_ROOT)))

    # 3. Held-Out Evaluation Results + Image Calibration Sweep + Latency Baseline
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2))
    # 3a: Personal Image Calibration Sweep (N+=8 real multi-view, N-=8 absent)
    sw = summary["calibration"]["image_calibration_sweep"]
    thrs = [f"{r['norm_threshold']:.2f}" for r in sw]
    axes[0].plot(thrs, [r["post_top3_rate"] for r in sw], marker="o", label="Top-3 (N+=8 real)", color="#10b981")
    axes[0].plot(thrs, [r["post_top1_rate"] for r in sw], marker="s", label="Top-1 (N+=8 real)", color="#2563eb")
    axes[0].plot(thrs, [r["no_match_fpr"] for r in sw], marker="^", label="FPR (N-=8 absent)", color="#ef4444")
    axes[0].set_title("Personal Image Calibration Sweep (N+=8, N-=8)")
    axes[0].set_xlabel("Normalized Threshold")
    axes[0].set_ylim(-0.05, 1.08)
    axes[0].legend(fontsize=8)

    # 3b: Held-out Authored (N+=10, N-=4) + Held-out 4-shot Image (N+=4) + Confusion Counts
    h_auth = summary["heldout"]["authored_heldout_metrics"]
    h_img4 = summary["heldout"]["personal_4shot_heldout_image_metrics"]
    cats = ["Held-out Auth\nTop-1 (n=10)", "Held-out Auth\nTop-3 (n=10)", "Held-out Auth\nFPR (n=4)", "Held-out 4-Shot\nImg Top-3 (n=4)"]
    vals = [h_auth["post_top1_rate"] or 0.0, h_auth["post_top3_rate"] or 0.0, h_auth["no_match_fpr"] or 0.0, h_img4["post_top3_rate"] or 0.0]
    axes[1].bar(cats, vals, color=["#2563eb", "#10b981", "#ef4444", "#7c3aed"])
    axes[1].set_ylim(0, 1.15)
    axes[1].set_title("One-Shot Frozen Held-Out Pilot Results")
    axes[1].tick_params(axis="x", labelsize=8)
    for i, v in enumerate(vals):
        axes[1].text(i, v + 0.03, f"{v:.2f}", ha="center", fontsize=8, fontweight="bold")

    # 3c: Warm API Latency Baseline vs Genuine Cold Init
    wl = summary["heldout"]["api_warm_latencies_ms"]
    l_names = ["Warm Text\n(n=4)", "Warm Image\n(n=4)", "Warm Comb\n(n=4)", "Warm No-Match\n(n=4)"]
    l_p50 = [wl["text"]["median_ms"] or 0.0, wl["image"]["median_ms"] or 0.0, wl["combined"]["median_ms"] or 0.0, wl["no_match"]["median_ms"] or 0.0]
    l_p95 = [wl["text"]["p95_ms"] or 0.0, wl["image"]["p95_ms"] or 0.0, wl["combined"]["p95_ms"] or 0.0, wl["no_match"]["p95_ms"] or 0.0]
    lx = np.arange(len(l_names))
    axes[2].bar(lx - 0.18, l_p50, 0.36, label="Median ms", color="#0891b2")
    axes[2].bar(lx + 0.18, l_p95, 0.36, label="p95 ms", color="#f59e0b")
    axes[2].axhline(3000.0, color="#dc2626", linestyle="--", linewidth=1.0, label="3000 ms p95 target")
    axes[2].set_xticks(lx)
    axes[2].set_xticklabels(l_names, fontsize=8)
    axes[2].set_ylabel("Latency (ms)")
    axes[2].set_title("Warm API Latencies (PG16 + OpenCLIP CPU)")
    axes[2].legend(fontsize=8)
    fig.tight_layout()
    f3 = out_dir / "phase_4_16_heldout_and_latency.png"
    fig.savefig(f3, dpi=140)
    plt.close(fig)
    saved.append(str(f3.relative_to(PROJECT_ROOT)))

    # 4. Held-Out Confusion Breakdown & Per-Language Performance
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.2))
    conf = h_auth["confusion"]
    c_labels = ["TP Correct", "Wrong Item", "FN Reject", "FP Negative", "TN Reject"]
    c_counts = [
        conf["tp_correct"],
        conf["wrong_item_accepted"],
        conf["fn_no_result"],
        conf["fp_negative_accepted"],
        conf["tn_negative_rejected"],
    ]
    c_colors = ["#10b981", "#f59e0b", "#ef4444", "#dc2626", "#2563eb"]
    axes[0].bar(c_labels, c_counts, color=c_colors)
    axes[0].set_title(f"Held-Out Authored Confusion Breakdown (N+={h_auth['n_pos']}, N-={h_auth['n_neg']})")
    axes[0].set_ylabel("Query count")
    axes[0].tick_params(axis="x", labelsize=8)
    for i, v in enumerate(c_counts):
        axes[0].text(i, v + 0.15, str(v), ha="center", fontsize=9, fontweight="bold")

    ext_lang = summary["calibration"]["selected_operating_points"]["text"]["calibration_metrics"]["by_language_full"]
    langs = [k for k in ("en", "ml", "manglish", "mixed", "short_typo") if k in ext_lang and ext_lang[k]["n_pos"] > 0]
    rates = [ext_lang[k]["post_top3_rate"] or 0.0 for k in langs]
    ci_lo = [max(0.0, (ext_lang[k]["post_top3_rate"] or 0.0) - (ext_lang[k]["post_top3_wilson_95"][0] or 0.0)) for k in langs]
    ci_hi = [max(0.0, (ext_lang[k]["post_top3_wilson_95"][1] or 0.0) - (ext_lang[k]["post_top3_rate"] or 0.0)) for k in langs]
    axes[1].bar([f"{k}\n(n={ext_lang[k]['n_pos']})" for k in langs], rates, yerr=[ci_lo, ci_hi], capsize=4, color="#0891b2")
    axes[1].set_ylim(0, 1.15)
    axes[1].set_ylabel("Post-Threshold Top-3 Rate (95% Wilson CI)")
    axes[1].set_title("Per-Language Top-3 + Wilson 95% CI (Ext Cal)")
    fig.tight_layout()
    f4 = out_dir / "phase_4_16_confusion_and_stratified.png"
    fig.savefig(f4, dpi=140)
    plt.close(fig)
    saved.append(str(f4.relative_to(PROJECT_ROOT)))

    return saved


def run_all(dataset_root: Path = DATASET_ROOT) -> dict[str, Any]:
    """Execute complete Phase 4.16 pipeline deterministically on disposable PG16."""
    import django
    django.setup()
    from django.test import override_settings
    from matching.encoders import clear_shared_encoders

    db_identity = assert_disposable_test_database()
    provenance = verify_provenance_and_inventory(dataset_root)

    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True).strip()
    run_tag = uuid.uuid4().hex[:8]
    start_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    with tempfile.TemporaryDirectory() as media_tmp:
        mroot = Path(media_tmp)
        spool = mroot / "matching-spool"
        spool.mkdir(mode=0o700, parents=True, exist_ok=True)
        with override_settings(
            PRIVATE_ITEM_IMAGE_ROOT=mroot / "item-images",
            PRIVATE_CLAIM_EVIDENCE_ROOT=mroot / "claim-evidence",
        ):
            clear_shared_encoders()
            env = _build_full_pg16_environment(dataset_root, tag=run_tag, mroot=mroot)

            # Stage 2: Calibration ONLY (zero held-out access)
            cal_summary, selected = run_calibration_stage(dataset_root, env, spool)

            # Stage 3: Freeze policy artifact BEFORE held-out access
            frozen_policy = freeze_v4_16_policy(provenance, cal_summary, selected, POLICY_V4_16_PATH)

            # Stage 4: Readiness gate + ONE-SHOT held-out + API parity + security probes
            gate_info = check_heldout_readiness_gate(dataset_root, POLICY_V4_16_PATH)
            heldout_summary = run_heldout_once_and_parity(dataset_root, env, spool, POLICY_V4_16_PATH)

    cold_start = measure_genuine_cold_start(POLICY_V4_16_PATH)
    peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    # Target comparisons (Authored held-out N+=10, N-=4; Warm p95 max across active modes)
    warm_p95s = [
        v["p95_ms"] for v in heldout_summary["api_warm_latencies_ms"].values() if v["p95_ms"] is not None
    ]
    target_comp_heldout = compare_against_targets(
        heldout_summary["authored_heldout_metrics"],
        warm_p95_ms=max(warm_p95s) if warm_p95s else None,
        unauthorized_exposure_count=heldout_summary["unauthorized_exposure_count"],
    )
    target_comp_ext_cal = compare_against_targets(
        selected["text"]["calibration_metrics"],
        warm_p95_ms=heldout_summary["api_warm_latencies_ms"]["text"]["p95_ms"],
        unauthorized_exposure_count=heldout_summary["unauthorized_exposure_count"],
    )

    failure_counts = Counter(
        d["failure_reason"]
        for d in (heldout_summary["heldout_case_details"] + heldout_summary["heldout_4shot_image_details"])
        if d["failure_reason"] is not None
    )

    summary = {
        "evaluation_version": EVAL_SCRIPT_VERSION,
        "git_commit": git_commit,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_threads": 2,
            "start_rss_mb": start_rss_mb,
            "peak_rss_mb": peak_rss_mb,
        },
        "db_identity": {k: v for k, v in db_identity.items() if k != "server_version"},
        "provenance": provenance,
        "heldout_readiness_gate": gate_info,
        "frozen_policy_path": str(POLICY_V4_16_PATH.relative_to(PROJECT_ROOT)),
        "frozen_policy_version": frozen_policy["ranking_policy_version"],
        "frozen_policy_provisional": frozen_policy["is_provisional"],
        "calibration": cal_summary,
        "heldout": {
            "authored_heldout_metrics": heldout_summary["authored_heldout_metrics"],
            "authored_heldout_text_only_metrics": heldout_summary["authored_heldout_text_only_metrics"],
            "personal_4shot_heldout_image_metrics": heldout_summary["personal_4shot_heldout_image_metrics"],
            "security_probes": heldout_summary["security_probes"],
            "cross_user_report_http_status": heldout_summary["cross_user_report_http_status"],
            "restricted_location_http_status": heldout_summary["restricted_location_http_status"],
            "unauthorized_exposure_count": heldout_summary["unauthorized_exposure_count"],
            "parity_checks_count": len(heldout_summary["parity_checks"]),
            "parity_mismatches": heldout_summary["parity_mismatches"],
            "api_warm_latencies_ms": heldout_summary["api_warm_latencies_ms"],
            "mean_api_db_queries": heldout_summary["mean_api_db_queries"],
            "temp_spool_leftovers": heldout_summary["temp_spool_leftovers"],
            "failure_counts": dict(failure_counts),
        },
        "cold_start_baseline": cold_start,
        "target_comparisons": {
            "heldout_authored_14q": target_comp_heldout,
            "external_bilingual_cal_48q": target_comp_ext_cal,
        },
    }

    figures = generate_evaluation_figures(summary, FIGURES_DIR)
    summary["figures"] = figures

    EVAL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    PRIVATE_OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    PRIVATE_OUTPUTS_DIR.joinpath("phase_4_16_detailed_diagnostics.json").write_text(
        json.dumps({"heldout_details": heldout_summary["heldout_case_details"], "heldout_4shot_image_details": heldout_summary["heldout_4shot_image_details"], "parity_checks": heldout_summary["parity_checks"]}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Execute complete Phase 4.16 evaluation pipeline on disposable PG16.")
    args = parser.parse_args()
    if args.run:
        res = run_all()
        print(json.dumps({
            "policy_version": res["frozen_policy_version"],
            "is_provisional": res["frozen_policy_provisional"],
            "heldout_auth_top1": res["heldout"]["authored_heldout_metrics"]["post_top1_rate"],
            "heldout_auth_top3": res["heldout"]["authored_heldout_metrics"]["post_top3_rate"],
            "heldout_auth_fpr": res["heldout"]["authored_heldout_metrics"]["no_match_fpr"],
            "heldout_4shot_img_top3": res["heldout"]["personal_4shot_heldout_image_metrics"]["post_top3_rate"],
            "parity_mismatches": res["heldout"]["parity_mismatches"],
            "unauthorized_exposure": res["heldout"]["unauthorized_exposure_count"],
            "cold_start": res["cold_start_baseline"],
            "figures": res["figures"],
        }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
