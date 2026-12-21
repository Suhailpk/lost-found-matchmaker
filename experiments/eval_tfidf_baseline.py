"""Synthetic bilingual evaluation and scaling benchmark for Phase 4.7 TF-IDF keywords.

Run using the isolated AI environment:
    .venv-ai/bin/python experiments/eval_tfidf_baseline.py
"""
from __future__ import annotations

import json
import resource
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from matching.keywords import fit_keywords, score_keywords  # noqa: E402


@dataclass(frozen=True)
class BenchItem:
    item_public_id: UUID
    publication_revision: UUID
    category_public_id: UUID
    category_code: str
    category_name_en: str
    category_name_ml: str
    description_en: str
    description_ml: str
    location_public_id: UUID
    location_label: str
    found_on: date | None
    has_photo_exception: bool = False
    previews: tuple = ()


@dataclass(frozen=True)
class BenchFilters:
    location_ids: tuple[UUID, ...]
    category_id: UUID | None = None
    found_from: date | None = None
    found_until: date | None = None
    include_unknown_dates: bool | None = True
    expanded: bool = False
    report_id: UUID | None = None


@dataclass(frozen=True)
class BenchSnapshot:
    candidates: tuple[BenchItem, ...]
    effective_filters: BenchFilters


def build_synthetic_corpus() -> tuple[BenchSnapshot, list[tuple[str, str, str, UUID | None]]]:
    """Return 24 realistic synthetic bilingual items + 28 independent queries (22 positive, 6 negative)."""
    loc = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
    rev = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    cat_uid = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")

    raw_items = [
        ("00000000-0000-0000-0000-000000000001", "backpacks", "Backpack", "ബാഗ്", "Black Nike backpack with a red zip", "ചുവന്ന സിപ്പുള്ള കറുത്ത നൈക്ക് ബാഗ്"),
        ("00000000-0000-0000-0000-000000000002", "backpacks", "Backpack", "ബാഗ്", "Navy blue Wildcraft school bag with side pocket", "സൈഡ് പോക്കറ്റുള്ള നേവി ബ്ലൂ വൈൽഡ്ക്രാഫ്റ്റ് ബാഗ്"),
        ("00000000-0000-0000-0000-000000000003", "water_bottles", "Water Bottle", "കുപ്പി", "Transparent Milton plastic water bottle 1L", "സുതാര്യമായ മിൽട്ടൺ പ്ലാസ്റ്റിക് വെള്ളക്കുപ്പി"),
        ("00000000-0000-0000-0000-000000000004", "water_bottles", "Water Bottle", "കുപ്പി", "Blue Cello stainless steel thermos bottle", "നീല സെല്ലോ സ്റ്റീൽ തെർമോസ് കുപ്പി"),
        ("00000000-0000-0000-0000-000000000005", "umbrellas", "Umbrella", "കുട", "Pink compact folding umbrella with silver handle", "വെള്ളി പിടിയുള്ള പിങ്ക് മടക്കു കുട"),
        ("00000000-0000-0000-0000-000000000006", "umbrellas", "Umbrella", "കുട", "Black three-fold Popy umbrella in cloth cover", "തുണി കവറിലുള്ള കറുത്ത പോപ്പി കുട"),
        ("00000000-0000-0000-0000-000000000007", "wallets", "Wallet", "വാലറ്റ്", "Brown leather bifold wallet with torn stitch", "തവിട്ട് ലെതർ ബൈഫോൾഡ് വാലറ്റ്"),
        ("00000000-0000-0000-0000-000000000008", "wallets", "Wallet", "വാലറ്റ്", "Black canvas velcro wallet without logo", "ലോഗോ ഇല്ലാത്ത കറുത്ത ക്യാൻവാസ് വാലറ്റ്"),
        ("00000000-0000-0000-0000-000000000009", "wireless_earbuds", "Earbuds", "ഇയർബഡ്സ്", "Black OnePlus Nord wireless earbuds charging case", "കറുത്ത വൺപ്ലസ് നോർഡ് വയർലെസ് ഇയർബഡ്സ് കേസ്"),
        ("00000000-0000-0000-0000-000000000010", "wireless_earbuds", "Earbuds", "ഇയർബഡ്സ്", "White boAt Airdopes charging case with scuff mark", "വെള്ള ബോട്ട് എയർഡോപ്സ് ചാർജിംഗ് കേസ്"),
        ("00000000-0000-0000-0000-000000000011", "watches", "Watch", "വാച്ച്", "Pink Casio analog wristwatch size 38 strap", "പിങ്ക് കാസിയോ അനലോഗ് വാച്ച്"),
        ("00000000-0000-0000-0000-000000000012", "watches", "Watch", "വാച്ച്", "Silver metal strap Titan wristwatch rectangular dial", "വെള്ളി മെറ്റൽ സ്ട്രാപ്പ് ടൈറ്റൻ വാച്ച്"),
        ("00000000-0000-0000-0000-000000000013", "power_banks", "Power Bank", "പവർ ബാങ്ക്", "White Mi 10000mAh power bank dual USB port", "വെള്ള എംഐ പതിനായിരം പവർ ബാങ്ക്"),
        ("00000000-0000-0000-0000-000000000014", "power_banks", "Power Bank", "പവർ ബാങ്ക്", "Black Anker matte power bank with Type-C cable", "ടൈപ്പ് സി കേബിളുള്ള കറുത്ത ആങ്കർ പവർ ബാങ്ക്"),
        ("00000000-0000-0000-0000-000000000015", "chargers", "Charger", "ചാർജർ", "White Samsung 25W fast adapter with USB-C cord", "വെള്ള സാംസങ് 25W ഫാസ്റ്റ് ചാർജർ"),
        ("00000000-0000-0000-0000-000000000016", "headphones", "Headphones", "ഹെഡ്ഫോൺ", "Grey Sony WH over-ear headphones folded", "ചാരനിറമുള്ള സോണി ഓവർ ഇയർ ഹെഡ്ഫോൺ"),
        ("00000000-0000-0000-0000-000000000017", "books", "Book", "പുസ്തകം", "Green hardcover physics textbook second edition", "പച്ച ഹാർഡ്കവർ ഫിസിക്സ് പുസ്തകം"),
        ("00000000-0000-0000-0000-000000000018", "notebooks", "Notebook", "നോട്ട്ബുക്ക്", "Yellow spiral ruled notebook Classmate cover", "മഞ്ഞ സ്പൈറൽ റൂൾഡ് നോട്ട്ബുക്ക്"),
        ("00000000-0000-0000-0000-000000000019", "keys", "Keys", "താക്കോൽ", "Two brass door keys on blue keychain ring", "നീല കീചെയിനിൽ രണ്ട് പിച്ചള താക്കോലുകൾ"),
        ("00000000-0000-0000-0000-000000000020", "footwear", "Footwear", "ചെരുപ്പ്", "Brown wedge sandals worn sole left heel mark", "തവിട്ട് വെഡ്ജ് ചെരുപ്പ്"),
        ("00000000-0000-0000-0000-000000000021", "wallets", "Wallet", "വാലറ്റ്", "Hermès orange leather cardholder slim sleeve", "ഓറഞ്ച് ലെതർ കാർഡ് ഹോൾഡർ"),
        ("00000000-0000-0000-0000-000000000022", "umbrellas", "Umbrella", "കുട", "Red long wooden handle cane umbrella", "ചുവന്ന മരപ്പിടിയുള്ള നീളൻ കുട"),
        ("00000000-0000-0000-0000-000000000023", "water_bottles", "Water Bottle", "കുപ്പി", "Green matte sipper water bottle gym cap", "പച്ച മാറ്റ് സിപ്പർ വെള്ളക്കുപ്പി"),
        ("00000000-0000-0000-0000-000000000024", "backpacks", "Backpack", "ബാഗ്", "Grey laptop bag waterproof fabric front zip", "ചാരനിറമുള്ള ലാപ്ടോപ്പ് ബാഗ്"),
    ]
    items = tuple(
        BenchItem(
            item_public_id=UUID(uid),
            publication_revision=rev,
            category_public_id=cat_uid,
            category_code=code,
            category_name_en=cen,
            category_name_ml=cml,
            description_en=den,
            description_ml=dml,
            location_public_id=loc,
            location_label="Main Desk",
            found_on=date(2026, 3, 15),
        )
        for uid, code, cen, cml, den, dml in raw_items
    )
    snap = BenchSnapshot(candidates=items, effective_filters=BenchFilters(location_ids=(loc,)))

    # (query_id, lang, query_text, expected_uuid_or_None)
    queries: list[tuple[str, str, str, UUID | None]] = [
        # English positives (6)
        ("Q01", "en", "black nike backpack red zip", UUID(raw_items[0][0])),
        ("Q02", "en", "stainless steel blue cello thermos", UUID(raw_items[3][0])),
        ("Q03", "en", "brown leather bifold wallet", UUID(raw_items[6][0])),
        ("Q04", "en", "oneplus nord wireless earbuds case", UUID(raw_items[8][0])),
        ("Q05", "en", "samsung 25w usb-c adapter", UUID(raw_items[14][0])),
        ("Q06", "en", "brass door keys blue keychain", UUID(raw_items[18][0])),
        # Malayalam positives including NFD decomposed form (6)
        ("Q07", "ml", "നീല സ്റ്റീൽ കുപ്പി", UUID(raw_items[3][0])),
        ("Q08", "ml", "തവിട്ട് ലെതർ വാലറ്റ്", UUID(raw_items[6][0])),
        ("Q09", "ml", "പിങ്ക് മടക്കു കുട", UUID(raw_items[4][0])),
        ("Q10", "ml", unicodedata.normalize("NFD", "ചുവന്ന മരപ്പിടിയുള്ള നീളൻ കുട"), UUID(raw_items[21][0])),
        ("Q11", "ml", "ചാരനിറമുള്ള ലാപ്ടോപ്പ് ബാഗ്", UUID(raw_items[23][0])),
        ("Q12", "ml", "മഞ്ഞ സ്പൈറൽ നോട്ട്ബുക്ക്", UUID(raw_items[17][0])),
        # Manglish positives (5)
        ("Q13", "manglish", "karutha bag chuvanna zip", UUID(raw_items[0][0])),
        ("Q14", "manglish", "neela kuppi steel", UUID(raw_items[3][0])),
        ("Q15", "manglish", "vellam kudikkunna bottle pink kuda", UUID(raw_items[4][0])),
        ("Q16", "manglish", "thavittu leather wallet", UUID(raw_items[6][0])),
        ("Q17", "manglish", "manja notebook spiral", UUID(raw_items[17][0])),
        # Mixed English+Malayalam / accented / typos (5)
        ("Q18", "mixed", "കറുത്ത Nike ബാഗ്", UUID(raw_items[0][0])),
        ("Q19", "mixed", "OnePlus ഇയർബഡ്സ് കറുപ്പ്", UUID(raw_items[8][0])),
        ("Q20", "mixed", "Hermès cardholder sleeve", UUID(raw_items[20][0])),
        # Q21-Q22: Misspelled queries with no exact fallback tokens to test char vs word n-grams.
        ("Q21", "typo_partial", "wristwach", UUID(raw_items[10][0])),
        ("Q22", "typo_partial", "wildcrft schoool", UUID(raw_items[1][0])),
        # Absent / negative queries (6)
        ("Q23", "negative", "gold diamond necklace velvet box", None),
        ("Q24", "negative", "സ്വർണ്ണ മാല വെൽവെറ്റ് ബോക്സ്", None),
        ("Q25", "negative", "canon dslr camera lens cap", None),
        ("Q26", "negative", "blue leather backpack", None),  # Wrong colour combination / distractor check
        ("Q27", "negative", "motorcycle helmet visor", None),
        ("Q28", "negative", "stethoscope clinic apron", None),
    ]
    return snap, queries


def evaluate_methods() -> dict:
    snap, queries = build_synthetic_corpus()
    idx = fit_keywords(snap)
    methods = ("literal_raw", "literal_nfc", "word", "char", "combined")

    results: dict[str, dict] = {}
    for method in methods:
        pos_total = 0
        top1 = 0
        top3 = 0
        rr_sum = 0.0
        zero_sig_pos = 0
        neg_total = 0
        neg_pos_score = 0
        latencies = []
        per_lang: dict[str, dict[str, float]] = {}

        neg_scores_max = []
        pos_top_scores = []

        for _, lang, qtext, expected in queries:
            out = score_keywords(qtext, idx, snapshot=snap, method=method)
            latencies.append(out.total_ms)
            ranked_ids = [r.item_public_id for r in out.ranked]
            max_s = out.ranked[0].score if out.ranked else 0.0
            if expected is not None:
                pos_total += 1
                pos_top_scores.append(max_s)
                lang_stats = per_lang.setdefault(lang, {"total": 0, "top1": 0, "top3": 0, "rr": 0.0, "zero_signal": 0})
                lang_stats["total"] += 1
                if out.zero_signal:
                    zero_sig_pos += 1
                    lang_stats["zero_signal"] += 1
                if expected in ranked_ids[:1]:
                    top1 += 1
                    lang_stats["top1"] += 1
                if expected in ranked_ids[:3]:
                    top3 += 1
                    lang_stats["top3"] += 1
                    rank_pos = ranked_ids[:3].index(expected) + 1
                    rr_sum += 1.0 / rank_pos
                    lang_stats["rr"] += 1.0 / rank_pos
            else:
                neg_total += 1
                neg_scores_max.append(max_s)
                if not out.zero_signal:
                    neg_pos_score += 1

        results[method] = {
            "pos_total": pos_total,
            "top1_count": top1,
            "top1_acc": round(top1 / pos_total, 4),
            "top3_count": top3,
            "top3_acc": round(top3 / pos_total, 4),
            "mrr3": round(rr_sum / pos_total, 4),
            "positive_coverage": round((pos_total - zero_sig_pos) / pos_total, 4),
            "zero_signal_positive": zero_sig_pos,
            "neg_total": neg_total,
            "neg_positive_score_count": neg_pos_score,
            "neg_positive_score_rate": round(neg_pos_score / neg_total, 4),
            "mean_pos_top_score": round(sum(pos_top_scores) / len(pos_top_scores), 4),
            "mean_neg_max_score": round(sum(neg_scores_max) / len(neg_scores_max), 4),
            "mean_latency_ms": round(sum(latencies) / len(latencies), 3),
            "per_language": {
                k: {
                    "total": v["total"],
                    "top1": f"{v['top1']}/{v['total']}",
                    "top3": f"{v['top3']}/{v['total']}",
                    "mrr3": round(v["rr"] / v["total"], 4),
                    "zero_signal": v["zero_signal"],
                }
                for k, v in per_lang.items()
            },
        }
    return {
        "corpus_items": len(snap.candidates),
        "positive_queries": sum(1 for *_, e in queries if e is not None),
        "negative_queries": sum(1 for *_, e in queries if e is None),
        "word_vocab_size": idx.word_vocab_size,
        "char_vocab_size": idx.char_vocab_size,
        "sparse_bytes": idx.sparse_bytes,
        "methods": results,
    }


def benchmark_scales() -> list[dict]:
    base_snap, _ = build_synthetic_corpus()
    base_items = base_snap.candidates
    loc = base_snap.effective_filters.location_ids[0]
    scales = []
    sample_queries = [
        "black nike backpack red zip",
        "നീല സ്റ്റീൽ കുപ്പി",
        "karutha bag chuvanna zip",
        "കറുത്ത Nike ബാഗ്",
        "wristwach casio 38",
    ]
    for target_n in (30, 100, 300):
        expanded_items = []
        for i in range(target_n):
            src = base_items[i % len(base_items)]
            uid = UUID(f"10000000-0000-0000-0000-{i + 1:012d}")
            expanded_items.append(
                BenchItem(
                    item_public_id=uid,
                    publication_revision=src.publication_revision,
                    category_public_id=src.category_public_id,
                    category_code=src.category_code,
                    category_name_en=src.category_name_en,
                    category_name_ml=src.category_name_ml,
                    description_en=f"{src.description_en} batch item {i + 1}",
                    description_ml=f"{src.description_ml} നമ്പർ {i + 1}",
                    location_public_id=loc,
                    location_label=src.location_label,
                    found_on=src.found_on,
                )
            )
        snap = BenchSnapshot(candidates=tuple(expanded_items), effective_filters=base_snap.effective_filters)
        # Warm 1 call then time cleanly
        idx = fit_keywords(snap)
        prep_times, vec_times, score_times, total_times = [], [], [], []
        for q in sample_queries * 4:
            out = score_keywords(q, idx, snapshot=snap, method="combined")
            prep_times.append(out.preprocessing_ms)
            vec_times.append(out.vectorization_ms)
            score_times.append(out.scoring_ms)
            total_times.append(out.total_ms)
        rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        scales.append({
            "items": target_n,
            "fit_ms": round(idx.fit_ms, 2),
            "word_matrix_shape": list(idx.word_matrix.shape),
            "char_matrix_shape": list(idx.char_matrix.shape),
            "word_nnz": int(idx.word_matrix.nnz),
            "char_nnz": int(idx.char_matrix.nnz),
            "sparse_kb": round(idx.sparse_bytes / 1024.0, 2),
            "preprocessing_ms": round(sum(prep_times) / len(prep_times), 3),
            "vectorization_ms": round(sum(vec_times) / len(vec_times), 3),
            "scoring_ms": round(sum(score_times) / len(score_times), 3),
            "total_query_ms": round(sum(total_times) / len(total_times), 3),
            "process_peak_rss_mb": round(rss_mb, 2),
        })
    return scales


if __name__ == "__main__":
    report = {
        "synthetic_evaluation": evaluate_methods(),
        "scale_benchmarks": benchmark_scales(),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
