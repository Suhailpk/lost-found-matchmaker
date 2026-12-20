"""Sequential CPU & retrieval benchmark for permitted pretrained candidates (Phase 4.8).

Downloads minimal safetensors/config/tokenizer files into ignored `models/candidates/`,
verifies SHA-256 digests, enforces offline inference (HF_HUB_OFFLINE=1) in an isolated
subprocess per candidate, and measures latency, peak RSS, and multilingual text-to-image
retrieval against the 10 approved `licensed_external` calibration items (without ever
touching pending personal photos or held-out partitions).
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import resource
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
MODELS_DIR = PROJECT_ROOT / "models" / "candidates"

CANDIDATES = {
    "tinyclip_8m": {
        "repo_id": "wkcn/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M",
        "revision": "a2a8c6eaa254422543d63464b7438192cb117cf2",
        "license": "MIT",
        "kind": "clip",
    },
    "openclip_vit_b32": {
        "repo_id": "laion/CLIP-ViT-B-32-laion2B-s34B-b79K",
        "revision": "1a25a446712ba5ee05982a381eed697ef9b435cf",
        "license": "MIT",
        "kind": "clip",
    },
    "siglip_b16_224": {
        "repo_id": "google/siglip-base-patch16-224",
        "revision": "7fd15f0689c78d69c75bc50d53db3a9e5233a51b",
        "license": "Apache-2.0",
        "kind": "siglip",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_upstream_lfs_sha256(repo_id: str, target_file: str = "model.safetensors") -> tuple[str, str]:
    url = f"https://huggingface.co/api/models/{repo_id}?blobs=true"
    req = urllib.request.Request(url, headers={"User-Agent": "lost-found-matchmaker/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    rev = data["sha"]
    for s in data.get("siblings", []):
        if s.get("rfilename") == target_file:
            return rev, (s.get("lfs", {}) or {}).get("sha256", "")
    raise RuntimeError(f"{target_file} not found in {repo_id}")


def download_candidate(slug: str) -> dict:
    from huggingface_hub import snapshot_download

    spec = CANDIDATES[slug]
    repo_id = spec["repo_id"]
    upstream_rev, expected_sha = fetch_upstream_lfs_sha256(repo_id, "model.safetensors")
    target_dir = MODELS_DIR / slug
    target_dir.mkdir(parents=True, exist_ok=True)

    allow_patterns = [
        "config.json",
        "preprocessor_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
        "vocab.json",
        "merges.txt",
        "spiece.model",
        "model.safetensors",
    ]
    snapshot_download(
        repo_id=repo_id,
        revision=upstream_rev,
        local_dir=str(target_dir),
        allow_patterns=allow_patterns,
        local_dir_use_symlinks=False,
    )
    weights_path = target_dir / "model.safetensors"
    actual_sha = sha256_file(weights_path)
    if expected_sha and actual_sha != expected_sha:
        raise RuntimeError(f"Checksum mismatch for {repo_id}: {actual_sha} != {expected_sha}")

    total_bytes = sum(p.stat().st_size for p in target_dir.rglob("*") if p.is_file())
    return {
        "slug": slug,
        "repo_id": repo_id,
        "revision": upstream_rev,
        "license": spec["license"],
        "weights_sha256": actual_sha,
        "expected_upstream_sha256": expected_sha,
        "weights_bytes": weights_path.stat().st_size,
        "artifact_dir_bytes": total_bytes,
    }


def _load_approved_calibration_data():
    """Load only the 10 approved licensed_external calibration photos + synthetic multilingual queries."""
    items_path = PROJECT_ROOT / "dataset/v01/manifests/items.csv"
    imgs_path = PROJECT_ROOT / "dataset/v01/manifests/images.csv"
    with items_path.open(encoding="utf-8") as f:
        items = {
            r["item_id"]: r
            for r in csv.DictReader(f)
            if r["source_cohort"] == "licensed_external" and r["partition"] == "calibration"
        }
    with imgs_path.open(encoding="utf-8") as f:
        imgs = [
            r
            for r in csv.DictReader(f)
            if r["source_type"] == "licensed_public"
            and r["partition"] == "calibration"
            and r["quarantine_status"] == "approved_pilot"
        ]
    gallery = []
    for im in imgs:
        iid = im["item_id"]
        it = items[iid]
        gallery.append({
            "item_id": iid,
            "image_path": str(PROJECT_ROOT / "dataset/v01" / im["sanitized_relative_path"]),
            "category": it["category"],
            "description_en": it["description_en"],
            "description_ml": it["description_ml"],
        })
    gallery.sort(key=lambda r: r["item_id"])

    # Independent descriptive queries mapped strictly to the 10 approved external items (never heldout).
    eval_queries = [
        # English (10)
        ("en", "olive brown canvas backpack leather straps", "ext-itm-0001"),
        ("en", "grey roll top laptop backpack", "ext-itm-0002"),
        ("en", "brown leather folded wallet", "ext-itm-0010"),
        ("en", "silver black wired over ear headphones", "ext-itm-0012"),
        ("en", "matte black wireless earbuds charging case", "ext-itm-0014"),
        ("en", "white rectangular power bank LED dots", "ext-itm-0016"),
        ("en", "silver metal portable power bank USB port", "ext-itm-0017"),
        ("en", "brown leather strap analog wristwatch", "ext-itm-0019"),
        ("en", "light green plain paperback book", "ext-itm-0020"),
        ("en", "silver metal keyring wooden sandal charm", "ext-itm-0024"),
        # Malayalam (6)
        ("ml", "തവിട്ട് ലെതർ വാലറ്റ്", "ext-itm-0010"),
        ("ml", "കറുത്ത വയർലെസ് ഇയർബഡ്സ് കേസ്", "ext-itm-0014"),
        ("ml", "വെള്ള പവർ ബാങ്ക്", "ext-itm-0016"),
        ("ml", "പച്ച പുസ്തകം", "ext-itm-0020"),
        ("ml", "തവിട്ട് സ്ട്രാപ്പുള്ള വാച്ച്", "ext-itm-0019"),
        ("ml", "ബ്രൗൺ ക്യാൻവാസ് ബാഗ്", "ext-itm-0001"),
        # Manglish (5)
        ("manglish", "thavittu leather wallet", "ext-itm-0010"),
        ("manglish", "vella power bank", "ext-itm-0016"),
        ("manglish", "pacha pusthakam book", "ext-itm-0020"),
        ("manglish", "karutha earbuds case", "ext-itm-0014"),
        ("manglish", "thavittu strap watch", "ext-itm-0019"),
        # Mixed (4)
        ("mixed", "കറുത്ത Sennheiser ഹെഡ്ഫോൺ", "ext-itm-0012"),
        ("mixed", "വെള്ളി metal താക്കോൽ keyring", "ext-itm-0024"),
        ("mixed", "grey roll-top ബാഗ്", "ext-itm-0002"),
        ("mixed", "തവിട്ട് leather watch", "ext-itm-0019"),
        # Short / misspelled (3)
        ("short_typo", "hedphones", "ext-itm-0012"),
        ("short_typo", "earbud case", "ext-itm-0014"),
        ("short_typo", "wristwach", "ext-itm-0019"),
        # Negative / absent (4)
        ("negative", "gold diamond necklace velvet box", None),
        ("negative", "സ്വർണ്ണ മാല", None),
        ("negative", "canon dslr camera lens", None),
        ("negative", "motorcycle helmet visor", None),
    ]
    return gallery, eval_queries


def run_worker_benchmark(slug: str) -> dict:
    """Executed inside an isolated subprocess with HF_HUB_OFFLINE=1."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["OMP_NUM_THREADS"] = "2"
    os.environ["MKL_NUM_THREADS"] = "2"

    import numpy as np
    import torch
    from PIL import Image
    from transformers import AutoModel, AutoProcessor

    torch.set_num_threads(2)
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from matching.text_preprocessing import preprocess_text

    spec = CANDIDATES[slug]
    model_dir = MODELS_DIR / slug

    t0 = time.perf_counter()
    processor = AutoProcessor.from_pretrained(str(model_dir), local_files_only=True)
    model = AutoModel.from_pretrained(str(model_dir), local_files_only=True)
    model.eval()
    cold_load_ms = (time.perf_counter() - t0) * 1000.0

    gallery, eval_queries = _load_approved_calibration_data()
    n_params = sum(p.numel() for p in model.parameters())

    def encode_image(img_path: str) -> np.ndarray:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            inputs = processor(images=rgb, return_tensors="pt")
        with torch.inference_mode():
            feats = model.get_image_features(**inputs)
        vec = feats[0].detach().cpu().numpy().astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm

    def encode_text(text: str) -> np.ndarray:
        pad_mode = "max_length" if spec["kind"] == "siglip" else True
        inputs = processor(text=[text], return_tensors="pt", padding=pad_mode, truncation=True)
        with torch.inference_mode():
            feats = model.get_text_features(**inputs)
        vec = feats[0].detach().cpu().numpy().astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm

    # Warmup
    _ = encode_image(gallery[0]["image_path"])
    _ = encode_text("black backpack")

    # Measure batch=1 latencies across 10 images & 10 texts
    img_times, txt_times = [], []
    gallery_vecs = []
    for item in gallery:
        ti = time.perf_counter()
        v = encode_image(item["image_path"])
        img_times.append((time.perf_counter() - ti) * 1000.0)
        gallery_vecs.append(v)
    gallery_mat = np.stack(gallery_vecs, axis=0)

    sample_texts = [q[1] for q in eval_queries[:10]]
    for st in sample_texts:
        tt = time.perf_counter()
        _ = encode_text(st)
        txt_times.append((time.perf_counter() - tt) * 1000.0)

    # Repeatability tolerance check
    v_a = encode_image(gallery[0]["image_path"])
    v_b = encode_image(gallery[0]["image_path"])
    repeat_diff = float(np.max(np.abs(v_a - v_b)))

    # Evaluate raw query text vs Phase 4.5 bounded alternatives (max-pool across up to 3 variants)
    mode_results = {}
    for variant_mode in ("direct", "prep_alternatives"):
        pos_total = 0
        top1 = 0
        top3 = 0
        rr_sum = 0.0
        per_lang = {}
        neg_scores = []
        pos_scores = []

        for lang, qtext, expected in eval_queries:
            if variant_mode == "direct":
                variants = [qtext]
            else:
                variants = list(preprocess_text(qtext).alternatives)

            q_vecs = np.stack([encode_text(v) for v in variants], axis=0)
            sims = (q_vecs @ gallery_mat.T).max(axis=0)
            order = np.argsort(-sims)
            ranked_ids = [gallery[idx]["item_id"] for idx in order]
            top_score = float(sims[order[0]])

            if expected is not None:
                pos_total += 1
                pos_scores.append(top_score)
                ls = per_lang.setdefault(lang, {"total": 0, "top1": 0, "top3": 0, "rr": 0.0})
                ls["total"] += 1
                if expected in ranked_ids[:1]:
                    top1 += 1
                    ls["top1"] += 1
                if expected in ranked_ids[:3]:
                    top3 += 1
                    ls["top3"] += 1
                    rr = 1.0 / (ranked_ids[:3].index(expected) + 1)
                    rr_sum += rr
                    ls["rr"] += rr
            else:
                neg_scores.append(top_score)

        mode_results[variant_mode] = {
            "pos_total": pos_total,
            "top1": f"{top1}/{pos_total} ({top1 / pos_total:.3f})",
            "top3": f"{top3}/{pos_total} ({top3 / pos_total:.3f})",
            "mrr3": round(rr_sum / pos_total, 4),
            "mean_pos_top1_sim": round(sum(pos_scores) / len(pos_scores), 4),
            "mean_neg_max_sim": round(sum(neg_scores) / len(neg_scores), 4),
            "per_language": {
                k: {
                    "top1": f"{v['top1']}/{v['total']}",
                    "top3": f"{v['top3']}/{v['total']}",
                    "mrr3": round(v["rr"] / v["total"], 4),
                }
                for k, v in per_lang.items()
            },
        }

    # Diagnostic image-to-image check: same-category different objects vs cross-category
    # (Backpacks ext-0 vs ext-1; Power banks ext-5 vs ext-6)
    i2i_sim_matrix = gallery_mat @ gallery_mat.T
    same_cat_backpack = float(i2i_sim_matrix[0, 1])
    same_cat_powerbank = float(i2i_sim_matrix[5, 6])
    cross_cat_bag_key = float(i2i_sim_matrix[0, 9])

    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    img_sorted = sorted(img_times)
    txt_sorted = sorted(txt_times)
    return {
        "slug": slug,
        "repo_id": spec["repo_id"],
        "kind": spec["kind"],
        "license": spec["license"],
        "embedding_dim": int(gallery_mat.shape[1]),
        "param_count": int(n_params),
        "cold_load_ms": round(cold_load_ms, 2),
        "image_ms": {
            "mean": round(statistics.mean(img_times), 2),
            "median": round(statistics.median(img_times), 2),
            "p95": round(img_sorted[min(len(img_sorted) - 1, int(0.95 * len(img_sorted)))], 2),
        },
        "text_ms": {
            "mean": round(statistics.mean(txt_times), 2),
            "median": round(statistics.median(txt_times), 2),
            "p95": round(txt_sorted[min(len(txt_sorted) - 1, int(0.95 * len(txt_sorted)))], 2),
        },
        "peak_rss_mb": round(rss_mb, 2),
        "repeat_max_abs_diff": repeat_diff,
        "i2i_diagnostic": {
            "same_category_diff_backpacks": round(same_cat_backpack, 4),
            "same_category_diff_powerbanks": round(same_cat_powerbank, 4),
            "cross_category_bag_vs_keys": round(cross_cat_bag_key, 4),
        },
        "t2i_calibration": mode_results,
    }


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(run_worker_benchmark(sys.argv[2]), ensure_ascii=False))
        return

    slugs = sys.argv[1:] if len(sys.argv) > 1 else list(CANDIDATES.keys())
    all_reports = []
    for slug in slugs:
        print(f">>> Downloading & verifying {slug} ...", file=sys.stderr)
        dl_info = download_candidate(slug)
        print(f">>> Running isolated offline CPU benchmark for {slug} ...", file=sys.stderr)
        proc = subprocess.run(
            [sys.executable, __file__, "--worker", slug],
            capture_output=True,
            text=True,
            check=True,
        )
        bench = json.loads(proc.stdout)
        bench["artifact"] = dl_info
        all_reports.append(bench)
    print(json.dumps(all_reports, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
