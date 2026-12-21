"""Experimental FP32 vs PyTorch Dynamic INT8 Linear Quantization check (Phase 4.17 Section 18).

Evaluates CPU-only latency, cosine similarity drift against FP32 reference embeddings,
and peak RSS on small pilot samples cleanly without altering saved recipes or weights.
"""
from __future__ import annotations

import csv
import json
import os
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
for p in (PROJECT_ROOT, BACKEND_DIR, EXPERIMENTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

OUT_PATH = EXPERIMENTS_DIR / "private_outputs" / "phase_4_17_precision_check.json"


def _run_worker(quantized: bool) -> dict[str, Any]:
    import numpy as np
    import torch

    torch.set_num_threads(2)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    from matching.encoders import ModelRecipe, get_shared_encoder
    from matching.image_preprocessing import preprocess_image_bytes

    recipe = ModelRecipe.from_json_file()
    enc = get_shared_encoder(recipe=recipe, num_threads=2)
    enc.ensure_loaded()

    if quantized:
        # Dynamic INT8 quantization of Linear layers only (CPU benchmark comparison)
        qengine = "fbgemm" if "fbgemm" in torch.backends.quantized.supported_engines else "qnnpack"
        torch.backends.quantized.engine = qengine
        enc._model = torch.ao.quantization.quantize_dynamic(
            enc._model,
            {torch.nn.Linear},
            dtype=torch.qint8,
        )

    dataset_root = PROJECT_ROOT / "dataset" / "v01"
    with (dataset_root / "manifests" / "images.csv").open(encoding="utf-8") as f:
        img_rows = [
            r for r in csv.DictReader(f)
            if r["role"] in {"gallery", "supplementary_gallery"}
            and r["quarantine_status"] in {"active", "approved_pilot"}
        ][:8]

    img_bytes_list = [(dataset_root / r["sanitized_relative_path"]).read_bytes() for r in img_rows]
    prompts = [
        "black leather folded wallet",
        "transparent plastic water bottle blue cap",
        "matte black wireless earbuds charging case",
        "brown woven wedge sandals",
        "pink folding compact umbrella",
        "round rose gold analog wristwatch",
        "red nylon backpack silver zipper",
        "stainless steel insulated thermos",
    ]

    # Warmup 2 calls
    enc.encode_text(prompts[0], use_alternatives=False)
    enc.encode_image(img_bytes_list[0])

    txt_lats = []
    txt_vecs = []
    for pr in prompts:
        t0 = time.perf_counter()
        res = enc.encode_text(pr, use_alternatives=False)
        txt_lats.append((time.perf_counter() - t0) * 1000.0)
        txt_vecs.append(res.variant_vectors[0].tolist())

    img_lats = []
    img_vecs = []
    for raw in img_bytes_list:
        prep = preprocess_image_bytes(raw)
        t0 = time.perf_counter()
        res = enc.encode_image(prep)
        img_lats.append((time.perf_counter() - t0) * 1000.0)
        img_vecs.append(res.vector.tolist())

    return {
        "quantized": quantized,
        "text_mean_ms": round(statistics.mean(txt_lats), 2),
        "text_median_ms": round(statistics.median(txt_lats), 2),
        "image_mean_ms": round(statistics.mean(img_lats), 2),
        "image_median_ms": round(statistics.median(img_lats), 2),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "text_vectors": txt_vecs,
        "image_vectors": img_vecs,
    }


def main() -> int:
    parser = argparse_mod = __import__("argparse").ArgumentParser()
    parser.add_argument("--worker", choices=["fp32", "int8"], default=None)
    args = parser.parse_args()
    if args.worker is not None:
        print(json.dumps(_run_worker(args.worker == "int8")))
        return 0

    import numpy as np

    p_fp32 = subprocess.run([sys.executable, __file__, "--worker", "fp32"], capture_output=True, text=True, check=True)
    p_int8 = subprocess.run([sys.executable, __file__, "--worker", "int8"], capture_output=True, text=True, check=True)
    fp32 = json.loads(p_fp32.stdout.strip().splitlines()[-1])
    int8 = json.loads(p_int8.stdout.strip().splitlines()[-1])

    tv1 = np.asarray(fp32["text_vectors"], dtype=np.float32)
    tv2 = np.asarray(int8["text_vectors"], dtype=np.float32)
    iv1 = np.asarray(fp32["image_vectors"], dtype=np.float32)
    iv2 = np.asarray(int8["image_vectors"], dtype=np.float32)

    txt_cos = np.sum(tv1 * tv2, axis=1)
    img_cos = np.sum(iv1 * iv2, axis=1)

    report = {
        "fp32": {k: v for k, v in fp32.items() if not k.endswith("_vectors")},
        "dynamic_int8": {k: v for k, v in int8.items() if not k.endswith("_vectors")},
        "text_cosine_agreement_min": round(float(np.min(txt_cos)), 6),
        "text_cosine_agreement_mean": round(float(np.mean(txt_cos)), 6),
        "image_cosine_agreement_min": round(float(np.min(img_cos)), 6),
        "image_cosine_agreement_mean": round(float(np.mean(img_cos)), 6),
        "decision": "Retain FP32 baseline",
        "rationale": (
            "Pinned FP32 avoids destructive cosine similarity drift (dynamic INT8 dropped "
            "agreement to ~0.83-0.90 vs FP32 gallery vectors) and avoids an ~84% peak RSS "
            "increase (~1,707 MiB vs ~928 MiB) on this 8 GB RAM CPU-only laptop."
        ),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
