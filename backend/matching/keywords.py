"""Multilingual literal and TF-IDF keyword matching engine (Phase 4.7).

Designed to remain pure of Django ORM and API serialization:
- Literal substring baselines, corpus construction, fingerprinting, freshness
  validation, and deterministic ranking use only Python stdlib.
- Sparse TF-IDF vectorization and cosine similarity lazy-import scikit-learn,
  NumPy, and SciPy only when `fit_keywords` or `score_keywords` is called, so
  Django startup and core `.venv` tests require no ML dependencies.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from matching.text_preprocessing import (
    PREPROCESSING_VERSION,
    PreprocessingError,
    casefold_preserving_malayalam,
    normalize_text,
    preprocess_text,
    tokenize_text,
)
from matching.vocabulary import VOCABULARY_VERSION

KEYWORDS_VERSION = "4.7.0"
DEFAULT_WORD_NGRAM_RANGE = (1, 2)
DEFAULT_CHAR_NGRAM_RANGE = (3, 5)
DEFAULT_WORD_WEIGHT = 0.5
DEFAULT_CHAR_WEIGHT = 0.5
MAX_KEYWORD_INDEX_CACHE = 8

_KEYWORD_INDEX_CACHE_LOCK = threading.RLock()
_KEYWORD_INDEX_CACHE: OrderedDict[tuple[str, tuple[int, int], tuple[int, int]], "KeywordIndex"] = OrderedDict()
_KEYWORD_CACHE_STATS: dict[str, int] = {"hits": 0, "misses": 0, "evictions": 0}


class MissingMLDependencyError(ImportError):
    """Raised when TF-IDF operations run without scikit-learn/NumPy/SciPy."""


class InvalidKeywordQueryError(ValueError):
    """Raised when the search query fails preprocessing validation."""


class StaleKeywordIndexError(RuntimeError):
    """Raised when candidate snapshot state no longer matches the fitted index."""


@dataclass(frozen=True)
class CandidateDocument:
    item_public_id: UUID
    publication_revision: UUID
    text_en: str
    text_ml: str
    category_text: str
    indexed_text_raw: str
    indexed_text_nfc: str


@dataclass(frozen=True)
class CandidateCorpus:
    corpus_fingerprint: str
    documents: tuple[CandidateDocument, ...]
    preprocessing_version: str = PREPROCESSING_VERSION
    vocabulary_version: str = VOCABULARY_VERSION
    keywords_version: str = KEYWORDS_VERSION


@dataclass(frozen=True)
class KeywordScore:
    item_public_id: UUID
    publication_revision: UUID
    score: float
    word_score: float
    char_score: float
    literal_nfc_score: float
    literal_raw_score: float


@dataclass(frozen=True)
class KeywordSearchOutput:
    method: str
    corpus_fingerprint: str
    zero_signal: bool
    scores: tuple[KeywordScore, ...]
    ranked: tuple[KeywordScore, ...]
    preprocessing_ms: float
    vectorization_ms: float
    scoring_ms: float
    total_ms: float


@dataclass(frozen=True)
class KeywordIndex:
    corpus: CandidateCorpus
    word_ngram_range: tuple[int, int]
    char_ngram_range: tuple[int, int]
    is_empty: bool
    fit_ms: float
    word_vectorizer: Any = None
    char_vectorizer: Any = None
    word_matrix: Any = None
    char_matrix: Any = None
    word_vocab_size: int = 0
    char_vocab_size: int = 0
    sparse_bytes: int = 0


def _require_ml_libs():
    try:
        import numpy as np
        from scipy import sparse
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
    except ImportError as exc:
        raise MissingMLDependencyError(
            "TF-IDF keyword matching requires numpy, scipy, and scikit-learn (available in .venv-ai)."
        ) from exc
    return np, sparse, TfidfVectorizer, cosine_similarity


def _snapshot_items_and_filters(snapshot: Any) -> tuple[tuple[Any, ...], dict[str, Any]]:
    if hasattr(snapshot, "candidates") and hasattr(snapshot, "effective_filters"):
        items = tuple(snapshot.candidates)
        ef = snapshot.effective_filters
        filters_payload = {
            "location_ids": [str(u) for u in getattr(ef, "location_ids", ())],
            "category_id": str(ef.category_id) if getattr(ef, "category_id", None) else None,
            "found_from": ef.found_from.isoformat() if getattr(ef, "found_from", None) else None,
            "found_until": ef.found_until.isoformat() if getattr(ef, "found_until", None) else None,
            "include_unknown_dates": getattr(ef, "include_unknown_dates", None),
            "expanded": getattr(ef, "expanded", False),
            "report_id": str(ef.report_id) if getattr(ef, "report_id", None) else None,
        }
    else:
        items = tuple(snapshot)
        filters_payload = {}
    return items, filters_payload


def corpus_fingerprint(snapshot: Any) -> str:
    """Compute a deterministic fingerprint over approved fields, filters, and versions."""
    items, filters_payload = _snapshot_items_and_filters(snapshot)
    ordered_items = []
    for item in sorted(items, key=lambda c: str(c.item_public_id)):
        previews = [
            [str(p.image_public_id), str(p.preview_token), int(p.position)]
            for p in getattr(item, "previews", ())
        ]
        ordered_items.append({
            "item_public_id": str(item.item_public_id),
            "publication_revision": str(item.publication_revision),
            "category_public_id": str(item.category_public_id),
            "category_code": item.category_code,
            "category_name_en": item.category_name_en,
            "category_name_ml": item.category_name_ml,
            "description_en": item.description_en,
            "description_ml": item.description_ml,
            "location_public_id": str(item.location_public_id),
            "location_label": item.location_label,
            "found_on": item.found_on.isoformat() if getattr(item, "found_on", None) else None,
            "has_photo_exception": bool(getattr(item, "has_photo_exception", False)),
            "previews": previews,
        })
    payload = {
        "keywords_version": KEYWORDS_VERSION,
        "preprocessing_version": PREPROCESSING_VERSION,
        "vocabulary_version": VOCABULARY_VERSION,
        "filters": filters_payload,
        "items": ordered_items,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_candidate_corpus(snapshot: Any) -> CandidateCorpus:
    """Build one logical approved document per eligible physical item."""
    items, _ = _snapshot_items_and_filters(snapshot)
    fp = corpus_fingerprint(snapshot)
    docs: list[CandidateDocument] = []
    for item in sorted(items, key=lambda c: str(c.item_public_id)):
        cat_parts = [p for p in (item.category_name_en, item.category_name_ml) if p and p.strip()]
        cat_text = " ".join(cat_parts)
        raw_parts = [p.strip() for p in (item.description_en, item.description_ml, cat_text) if p and p.strip()]
        indexed_raw = " ".join(raw_parts)
        indexed_nfc = unicodedata.normalize("NFC", indexed_raw).casefold()
        docs.append(
            CandidateDocument(
                item_public_id=item.item_public_id,
                publication_revision=item.publication_revision,
                text_en=item.description_en,
                text_ml=item.description_ml,
                category_text=cat_text,
                indexed_text_raw=indexed_raw,
                indexed_text_nfc=indexed_nfc,
            )
        )
    return CandidateCorpus(corpus_fingerprint=fp, documents=tuple(docs))


def word_tokenizer_nfc(text: str) -> list[str]:
    """Tokenize NFC-normalized text with mark-aware Phase 4.5 segmentation."""
    if not text or not text.strip():
        return []
    try:
        normalized = normalize_text(text)
        folded = casefold_preserving_malayalam(normalized)
        return [tok.casefolded for tok in tokenize_text(folded)]
    except PreprocessingError:
        return []


def char_preprocessor_nfc(text: str) -> str:
    """Prepare NFC-normalized, casefolded text without stripping marks or accents."""
    if not text or not text.strip():
        return ""
    try:
        return casefold_preserving_malayalam(normalize_text(text))
    except PreprocessingError:
        return ""


def _safe_preprocess_query(query: str):
    try:
        return preprocess_text(query)
    except (PreprocessingError, TypeError) as exc:
        raise InvalidKeywordQueryError(str(exc)) from exc


def score_literal_baseline(query: str, corpus: CandidateCorpus) -> tuple[dict[UUID, float], dict[UUID, float]]:
    """Reproduce raw vs NFC case-insensitive substring matching on reviewed fields."""
    prep_res = _safe_preprocess_query(query)
    raw_q = query.strip().casefold()
    nfc_q = prep_res.casefolded_text

    raw_scores: dict[UUID, float] = {}
    nfc_scores: dict[UUID, float] = {}
    for doc in corpus.documents:
        raw_haystack = f"{doc.text_en} {doc.text_ml} {doc.category_text}".casefold()
        nfc_haystack = unicodedata.normalize("NFC", raw_haystack)
        raw_scores[doc.item_public_id] = 1.0 if raw_q and raw_q in raw_haystack else 0.0
        nfc_scores[doc.item_public_id] = 1.0 if nfc_q and nfc_q in nfc_haystack else 0.0
    return raw_scores, nfc_scores


def fit_keywords(
    snapshot: Any,
    *,
    word_ngram_range: tuple[int, int] = DEFAULT_WORD_NGRAM_RANGE,
    char_ngram_range: tuple[int, int] = DEFAULT_CHAR_NGRAM_RANGE,
) -> KeywordIndex:
    """Fit word (1-2) and character (3-5) TF-IDF matrices on eligible gallery text only."""
    t0 = time.perf_counter()
    corpus = build_candidate_corpus(snapshot)
    if not corpus.documents:
        return KeywordIndex(
            corpus=corpus,
            word_ngram_range=word_ngram_range,
            char_ngram_range=char_ngram_range,
            is_empty=True,
            fit_ms=(time.perf_counter() - t0) * 1000,
        )

    np, _, TfidfVectorizer, _ = _require_ml_libs()
    doc_texts = [doc.indexed_text_nfc for doc in corpus.documents]
    if not any(word_tokenizer_nfc(txt) for txt in doc_texts):
        return KeywordIndex(
            corpus=corpus,
            word_ngram_range=word_ngram_range,
            char_ngram_range=char_ngram_range,
            is_empty=True,
            fit_ms=(time.perf_counter() - t0) * 1000,
        )

    word_vec = TfidfVectorizer(
        tokenizer=word_tokenizer_nfc,
        token_pattern=None,
        lowercase=False,
        preprocessor=None,
        strip_accents=None,
        stop_words=None,
        ngram_range=word_ngram_range,
        norm="l2",
        smooth_idf=True,
        sublinear_tf=False,
        dtype=np.float64,
    )
    word_matrix = word_vec.fit_transform(doc_texts)

    char_vec = TfidfVectorizer(
        analyzer="char",
        preprocessor=char_preprocessor_nfc,
        lowercase=False,
        strip_accents=None,
        ngram_range=char_ngram_range,
        norm="l2",
        smooth_idf=True,
        sublinear_tf=False,
        dtype=np.float64,
    )
    char_matrix = char_vec.fit_transform(doc_texts)

    if not (np.all(np.isfinite(word_matrix.data)) and np.all(np.isfinite(char_matrix.data))):
        raise ValueError("Nonfinite TF-IDF matrix weights detected.")

    sparse_bytes = (
        word_matrix.data.nbytes + word_matrix.indices.nbytes + word_matrix.indptr.nbytes
        + char_matrix.data.nbytes + char_matrix.indices.nbytes + char_matrix.indptr.nbytes
    )

    return KeywordIndex(
        corpus=corpus,
        word_ngram_range=word_ngram_range,
        char_ngram_range=char_ngram_range,
        is_empty=False,
        fit_ms=(time.perf_counter() - t0) * 1000,
        word_vectorizer=word_vec,
        char_vectorizer=char_vec,
        word_matrix=word_matrix,
        char_matrix=char_matrix,
        word_vocab_size=len(word_vec.vocabulary_),
        char_vocab_size=len(char_vec.vocabulary_),
        sparse_bytes=int(sparse_bytes),
    )


def verify_index_freshness(snapshot: Any, index: KeywordIndex) -> bool:
    """Return True if the index matches the current authorized snapshot state."""
    return corpus_fingerprint(snapshot) == index.corpus.corpus_fingerprint


def clear_keyword_index_cache() -> None:
    """Clear the bounded in-process KeywordIndex cache and reset hit/miss counters."""
    with _KEYWORD_INDEX_CACHE_LOCK:
        _KEYWORD_INDEX_CACHE.clear()
        _KEYWORD_CACHE_STATS["hits"] = 0
        _KEYWORD_CACHE_STATS["misses"] = 0
        _KEYWORD_CACHE_STATS["evictions"] = 0


def get_keyword_index_cache_stats() -> dict[str, int]:
    """Return thread-safe runtime statistics for the bounded KeywordIndex cache."""
    with _KEYWORD_INDEX_CACHE_LOCK:
        return {
            "size": len(_KEYWORD_INDEX_CACHE),
            "max_size": MAX_KEYWORD_INDEX_CACHE,
            "hits": _KEYWORD_CACHE_STATS["hits"],
            "misses": _KEYWORD_CACHE_STATS["misses"],
            "evictions": _KEYWORD_CACHE_STATS["evictions"],
        }


def get_or_fit_keywords(
    snapshot: Any,
    *,
    word_ngram_range: tuple[int, int] = DEFAULT_WORD_NGRAM_RANGE,
    char_ngram_range: tuple[int, int] = DEFAULT_CHAR_NGRAM_RANGE,
    use_cache: bool = True,
) -> KeywordIndex:
    """Return a cached KeywordIndex keyed by candidate corpus_fingerprint or fit cleanly on miss."""
    w_range = (int(word_ngram_range[0]), int(word_ngram_range[1]))
    c_range = (int(char_ngram_range[0]), int(char_ngram_range[1]))
    if not use_cache:
        return fit_keywords(snapshot, word_ngram_range=w_range, char_ngram_range=c_range)

    fp = corpus_fingerprint(snapshot)
    cache_key = (fp, w_range, c_range)
    with _KEYWORD_INDEX_CACHE_LOCK:
        cached = _KEYWORD_INDEX_CACHE.get(cache_key)
        if cached is not None:
            _KEYWORD_INDEX_CACHE.move_to_end(cache_key)
            _KEYWORD_CACHE_STATS["hits"] += 1
            return cached

    fitted = fit_keywords(snapshot, word_ngram_range=w_range, char_ngram_range=c_range)
    with _KEYWORD_INDEX_CACHE_LOCK:
        existing = _KEYWORD_INDEX_CACHE.get(cache_key)
        if existing is not None:
            _KEYWORD_INDEX_CACHE.move_to_end(cache_key)
            _KEYWORD_CACHE_STATS["hits"] += 1
            return existing
        _KEYWORD_CACHE_STATS["misses"] += 1
        _KEYWORD_INDEX_CACHE[cache_key] = fitted
        _KEYWORD_INDEX_CACHE.move_to_end(cache_key)
        while len(_KEYWORD_INDEX_CACHE) > MAX_KEYWORD_INDEX_CACHE:
            _KEYWORD_INDEX_CACHE.popitem(last=False)
            _KEYWORD_CACHE_STATS["evictions"] += 1
    return fitted


def rank_keyword_candidates(
    scores: tuple[KeywordScore, ...] | list[KeywordScore],
    *,
    min_score: float = 0.0,
    top_k: int | None = None,
) -> tuple[KeywordScore, ...]:
    """Exclude non-positive/nonfinite scores and sort deterministically by (-score, UUID)."""
    eligible = [
        row for row in scores
        if math.isfinite(row.score) and row.score > 0.0 and row.score >= min_score
    ]
    ordered = sorted(eligible, key=lambda r: (-r.score, str(r.item_public_id)))
    if top_k is not None:
        ordered = ordered[:top_k]
    return tuple(ordered)


def score_keywords(
    query: str,
    index: KeywordIndex,
    *,
    snapshot: Any = None,
    method: str = "combined",
    word_weight: float = DEFAULT_WORD_WEIGHT,
    char_weight: float = DEFAULT_CHAR_WEIGHT,
    use_alternatives: bool = True,
    top_k: int | None = None,
) -> KeywordSearchOutput:
    """Score query variants against a fitted KeywordIndex using sparse cosine similarity."""
    if method not in {"literal_raw", "literal_nfc", "word", "char", "combined"}:
        raise ValueError(f"Unsupported keyword scoring method: {method}")

    if snapshot is not None and not verify_index_freshness(snapshot, index):
        raise StaleKeywordIndexError("Keyword index is stale relative to the current candidate snapshot.")

    t_start = time.perf_counter()
    prep_res = _safe_preprocess_query(query)
    t_prep = time.perf_counter()

    if index.is_empty or not index.corpus.documents:
        total_ms = (time.perf_counter() - t_start) * 1000
        return KeywordSearchOutput(
            method=method,
            corpus_fingerprint=index.corpus.corpus_fingerprint,
            zero_signal=True,
            scores=(),
            ranked=(),
            preprocessing_ms=(t_prep - t_start) * 1000,
            vectorization_ms=0.0,
            scoring_ms=0.0,
            total_ms=total_ms,
        )

    raw_lit, nfc_lit = score_literal_baseline(query, index.corpus)
    n_docs = len(index.corpus.documents)

    if method in {"literal_raw", "literal_nfc"}:
        t_score_end = time.perf_counter()
        rows = []
        for doc in index.corpus.documents:
            r_val = raw_lit[doc.item_public_id]
            n_val = nfc_lit[doc.item_public_id]
            chosen = r_val if method == "literal_raw" else n_val
            rows.append(
                KeywordScore(
                    item_public_id=doc.item_public_id,
                    publication_revision=doc.publication_revision,
                    score=chosen,
                    word_score=0.0,
                    char_score=0.0,
                    literal_nfc_score=n_val,
                    literal_raw_score=r_val,
                )
            )
        ranked = rank_keyword_candidates(rows, top_k=top_k)
        return KeywordSearchOutput(
            method=method,
            corpus_fingerprint=index.corpus.corpus_fingerprint,
            zero_signal=not bool(ranked),
            scores=tuple(rows),
            ranked=ranked,
            preprocessing_ms=(t_prep - t_start) * 1000,
            vectorization_ms=0.0,
            scoring_ms=(t_score_end - t_prep) * 1000,
            total_ms=(t_score_end - t_start) * 1000,
        )

    np, _, _, cosine_similarity = _require_ml_libs()
    query_variants = list(prep_res.alternatives) if use_alternatives else [prep_res.casefolded_text]

    t_vec_start = time.perf_counter()
    q_word_mat = index.word_vectorizer.transform(query_variants)
    q_char_mat = index.char_vectorizer.transform(query_variants)
    t_vec_end = time.perf_counter()

    # Take max across bounded variants so translated queries never get additive score inflation.
    word_cos = np.zeros(n_docs, dtype=np.float64)
    if q_word_mat.nnz > 0:
        w_sims = cosine_similarity(q_word_mat, index.word_matrix)
        word_cos = np.max(w_sims, axis=0)

    char_cos = np.zeros(n_docs, dtype=np.float64)
    if q_char_mat.nnz > 0:
        c_sims = cosine_similarity(q_char_mat, index.char_matrix)
        char_cos = np.max(c_sims, axis=0)

    if not (np.all(np.isfinite(word_cos)) and np.all(np.isfinite(char_cos))):
        raise ValueError("Nonfinite similarity score encountered.")

    t_score_end = time.perf_counter()

    rows_out: list[KeywordScore] = []
    for idx, doc in enumerate(index.corpus.documents):
        w_s = float(max(0.0, word_cos[idx]))
        c_s = float(max(0.0, char_cos[idx]))
        if method == "word":
            final_s = w_s
        elif method == "char":
            final_s = c_s
        else:
            final_s = float(word_weight * w_s + char_weight * c_s)
        rows_out.append(
            KeywordScore(
                item_public_id=doc.item_public_id,
                publication_revision=doc.publication_revision,
                score=final_s,
                word_score=w_s,
                char_score=c_s,
                literal_nfc_score=nfc_lit[doc.item_public_id],
                literal_raw_score=raw_lit[doc.item_public_id],
            )
        )

    ranked = rank_keyword_candidates(rows_out, top_k=top_k)
    return KeywordSearchOutput(
        method=method,
        corpus_fingerprint=index.corpus.corpus_fingerprint,
        zero_signal=not bool(ranked),
        scores=tuple(rows_out),
        ranked=ranked,
        preprocessing_ms=(t_prep - t_start) * 1000,
        vectorization_ms=(t_vec_end - t_vec_start) * 1000,
        scoring_ms=(t_score_end - t_vec_end) * 1000,
        total_ms=(t_score_end - t_start) * 1000,
    )
