"""Automated ML and TF-IDF unit tests for Phase 4.7 (`backend/matching/keywords.py`).

Run using the isolated AI environment:
    .venv-ai/bin/python -m unittest experiments/test_keywords_ml.py -v
"""
from __future__ import annotations

import math
import sys
import unicodedata
import unittest
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
from scipy import sparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from matching.keywords import (  # noqa: E402
    CandidateCorpus,
    InvalidKeywordQueryError,
    KeywordScore,
    StaleKeywordIndexError,
    build_candidate_corpus,
    corpus_fingerprint,
    fit_keywords,
    rank_keyword_candidates,
    score_keywords,
    score_literal_baseline,
    verify_index_freshness,
)


@dataclass(frozen=True)
class SyntheticPreview:
    image_public_id: UUID
    preview_token: str
    position: int


@dataclass(frozen=True)
class SyntheticCandidate:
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
    previews: tuple[SyntheticPreview, ...] = ()


@dataclass(frozen=True)
class SyntheticEffectiveFilters:
    location_ids: tuple[UUID, ...]
    category_id: UUID | None = None
    found_from: date | None = None
    found_until: date | None = None
    include_unknown_dates: bool | None = None
    expanded: bool = False
    report_id: UUID | None = None


@dataclass(frozen=True)
class SyntheticSnapshot:
    candidates: tuple[SyntheticCandidate, ...]
    effective_filters: SyntheticEffectiveFilters


def _make_item(
    uid: str,
    en: str,
    ml: str = "",
    cat_en: str = "Accessories",
    cat_ml: str = "സാധനങ്ങൾ",
    cat_code: str = "accessories",
    found_on: date | None = date(2026, 3, 10),
) -> SyntheticCandidate:
    return SyntheticCandidate(
        item_public_id=UUID(uid),
        publication_revision=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        category_public_id=UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
        category_code=cat_code,
        category_name_en=cat_en,
        category_name_ml=cat_ml,
        description_en=en,
        description_ml=ml,
        location_public_id=UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
        location_label="Main Desk",
        found_on=found_on,
    )


def _snapshot(*items: SyntheticCandidate) -> SyntheticSnapshot:
    loc = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
    return SyntheticSnapshot(
        candidates=tuple(items),
        effective_filters=SyntheticEffectiveFilters(location_ids=(loc,)),
    )


class TFIDFMathAndVectorsTests(unittest.TestCase):
    def test_manual_three_doc_tfidf_and_cosine_similarity(self):
        """Verify scikit-learn smooth IDF + L2 normalization matches hand calculation."""
        # Use unigrams only (1, 1) and clean descriptions without category overlap to isolate exact math.
        d1 = _make_item("00000000-0000-0000-0000-000000000001", "black bag", "", "", "")
        d2 = _make_item("00000000-0000-0000-0000-000000000002", "black bottle", "", "", "")
        d3 = _make_item("00000000-0000-0000-0000-000000000003", "red bottle", "", "", "")
        snap = _snapshot(d1, d2, d3)

        index = fit_keywords(snap, word_ngram_range=(1, 1), char_ngram_range=(3, 4))
        self.assertTrue(sparse.issparse(index.word_matrix))
        self.assertTrue(sparse.issparse(index.char_matrix))
        self.assertEqual(index.word_matrix.shape[0], 3)
        # Vocab = {"bag", "black", "bottle", "red"} -> 4 unigrams
        self.assertEqual(index.word_vocab_size, 4)
        self.assertEqual(index.word_matrix.shape, (3, 4))

        # Check L2 row norms are 1.0
        row_norms = np.sqrt(index.word_matrix.multiply(index.word_matrix).sum(axis=1)).A1
        np.testing.assert_allclose(row_norms, [1.0, 1.0, 1.0], atol=1e-12)

        # Hand-calculated smoothed IDF: idf(t) = ln((1 + N) / (1 + df(t))) + 1
        # N = 3 -> numerator = 4
        # df(black)=2 -> ln(4/3)+1, df(bag)=1 -> ln(4/2)+1, df(bottle)=2 -> ln(4/3)+1, df(red)=1 -> ln(4/2)+1
        idf_black = math.log(4.0 / 3.0) + 1.0
        idf_bag = math.log(4.0 / 2.0) + 1.0
        idf_bottle = math.log(4.0 / 3.0) + 1.0

        # Query = "black bag" -> tf(black)=1, tf(bag)=1 -> raw vector = [idf_bag, idf_black]
        q_norm = math.hypot(idf_bag, idf_black)
        d1_norm = math.hypot(idf_bag, idf_black)
        d2_norm = math.hypot(idf_black, idf_bottle)

        expected_cos_d1 = 1.0  # Identical to query
        expected_cos_d2 = (idf_black * idf_black) / (q_norm * d2_norm)
        expected_cos_d3 = 0.0

        out = score_keywords("black bag", index, method="word", use_alternatives=False)
        score_map = {row.item_public_id: row.score for row in out.scores}
        self.assertAlmostEqual(score_map[d1.item_public_id], expected_cos_d1, places=9)
        self.assertAlmostEqual(score_map[d2.item_public_id], expected_cos_d2, places=9)
        self.assertAlmostEqual(score_map[d3.item_public_id], expected_cos_d3, places=9)
        self.assertAlmostEqual(d1_norm, q_norm, places=12)

    def test_sparse_dimensions_and_memory_accounting(self):
        d1 = _make_item("00000000-0000-0000-0000-000000000001", "Black Nike backpack with a red zip", "ചുവന്ന സിപ്പുള്ള കറുത്ത നൈക്ക് ബാഗ്")
        d2 = _make_item("00000000-0000-0000-0000-000000000002", "Blue steel water bottle", "നീല സ്റ്റീൽ വെള്ളക്കുപ്പി")
        index = fit_keywords(_snapshot(d1, d2))

        self.assertEqual(index.word_matrix.shape[0], 2)
        self.assertEqual(index.word_matrix.shape[1], index.word_vocab_size)
        self.assertEqual(index.char_matrix.shape[0], 2)
        self.assertEqual(index.char_matrix.shape[1], index.char_vocab_size)
        self.assertGreater(index.sparse_bytes, 0)


class MultilingualKeywordRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bag = _make_item(
            "10000000-0000-0000-0000-000000000001",
            "Black Nike backpack with a red zip",
            "ചുവന്ന സിപ്പുള്ള കറുത്ത നൈക്ക് ബാഗ്",
            cat_en="Backpack",
            cat_ml="ബാഗ്",
            cat_code="backpacks",
        )
        cls.bottle = _make_item(
            "10000000-0000-0000-0000-000000000002",
            "Blue water bottle steel cap",
            "നീല സ്റ്റീൽ കുപ്പി",
            cat_en="Water Bottle",
            cat_ml="കുപ്പി",
            cat_code="water_bottles",
        )
        cls.earbuds = _make_item(
            "10000000-0000-0000-0000-000000000003",
            "OnePlus black wireless earbuds in charging case",
            "കറുത്ത വൺപ്ലസ് ഇയർബഡ്സ്",
            cat_en="Earbuds",
            cat_ml="ഇയർബഡ്സ്",
            cat_code="earbuds",
        )
        cls.wallet = _make_item(
            "10000000-0000-0000-0000-000000000004",
            "Brown Hermès leather bifold wallet",
            "തവിട്ട് ലെതർ വാലറ്റ്",
            cat_en="Wallet",
            cat_ml="വാലറ്റ്",
            cat_code="wallets",
        )
        cls.watch = _make_item(
            "10000000-0000-0000-0000-000000000005",
            "Pink wristwatch size 38",
            "പിങ്ക് വാച്ച്",
            cat_en="Watch",
            cat_ml="വാച്ച്",
            cat_code="watches",
        )
        cls.snap = _snapshot(cls.bag, cls.bottle, cls.earbuds, cls.wallet, cls.watch)
        cls.index = fit_keywords(cls.snap)

    def test_english_malayalam_manglish_and_mixed_retrieval(self):
        cases = [
            ("black nike backpack red zip", self.bag.item_public_id),
            ("നീല കുപ്പി", self.bottle.item_public_id),
            ("karutha bag chuvanna zip", self.bag.item_public_id),
            ("കറുത്ത Nike ബാഗ്", self.bag.item_public_id),
            ("OnePlus black earbuds", self.earbuds.item_public_id),
        ]
        for query, expected_id in cases:
            with self.subTest(query=query):
                res = score_keywords(query, self.index, snapshot=self.snap, method="combined")
                self.assertFalse(res.zero_signal)
                self.assertEqual(res.ranked[0].item_public_id, expected_id)

    def test_unicode_canonical_equivalence_malayalam(self):
        nfc_q = unicodedata.normalize("NFC", "നീല കുപ്പി")
        nfd_q = unicodedata.normalize("NFD", "നീല കുപ്പി")

        res_nfc = score_keywords(nfc_q, self.index, method="combined")
        res_nfd = score_keywords(nfd_q, self.index, method="combined")
        self.assertEqual(len(res_nfc.ranked), len(res_nfd.ranked))
        self.assertEqual(res_nfc.ranked[0].item_public_id, self.bottle.item_public_id)
        self.assertEqual(res_nfd.ranked[0].item_public_id, self.bottle.item_public_id)
        self.assertAlmostEqual(res_nfc.ranked[0].score, res_nfd.ranked[0].score, places=12)

    def test_misspelling_and_partial_description_rescued_by_char_ngrams(self):
        # "wristwach" misses exact word token and literal substring, but char n-grams recover the watch.
        res_lit = score_keywords("wristwach", self.index, method="literal_nfc")
        res_word = score_keywords("wristwach", self.index, method="word", use_alternatives=False)
        res_char = score_keywords("wristwach", self.index, method="char", use_alternatives=False)
        res_comb = score_keywords("wristwach", self.index, method="combined")

        self.assertTrue(res_lit.zero_signal)
        self.assertTrue(res_word.zero_signal)
        self.assertFalse(res_char.zero_signal)
        self.assertEqual(res_char.ranked[0].item_public_id, self.watch.item_public_id)
        self.assertEqual(res_comb.ranked[0].item_public_id, self.watch.item_public_id)

    def test_accented_brand_name_and_token_boundaries(self):
        # "Hermès" should preserve accent character as a unified token and match wallet.
        res = score_keywords("Hermès wallet", self.index, method="word", use_alternatives=False)
        self.assertFalse(res.zero_signal)
        self.assertEqual(res.ranked[0].item_public_id, self.wallet.item_public_id)

        # Unknown word containing "karutha" substring ("notkarutha") must not falsely map as "karutha" black.
        res_sub = score_keywords("notkarutha", self.index, method="word", use_alternatives=True)
        self.assertTrue(res_sub.zero_signal)

    def test_negation_preservation_keeps_negation_tokens(self):
        # Verify TF-IDF vocabulary preserves negation words (not, അല്ല, alla) rather than removing stopwords.
        neg_doc = _make_item("20000000-0000-0000-0000-000000000001", "Blue water bottle, not green", "പച്ച അല്ല നീല കുപ്പി")
        idx = fit_keywords(_snapshot(neg_doc, self.bottle))
        vocab = idx.word_vectorizer.vocabulary_
        self.assertIn("not", vocab)
        self.assertIn("അല്ല", vocab)

    def test_multiple_variants_do_not_additively_inflate_score(self):
        out = score_keywords("karutha bag", self.index, method="word", use_alternatives=True)
        for row in out.scores:
            self.assertLessEqual(row.score, 1.0 + 1e-12)


class EdgeCaseSafetyAndFreshnessTests(unittest.TestCase):
    def test_unseen_oov_query_returns_zero_signal_and_no_candidates(self):
        d1 = _make_item("10000000-0000-0000-0000-000000000001", "Blue leather notebook", "നീല നോട്ട്ബുക്ക്")
        snap = _snapshot(d1)
        idx = fit_keywords(snap)

        out = score_keywords("xylophone tachometer", idx, snapshot=snap, method="combined")
        self.assertTrue(out.zero_signal)
        self.assertEqual(out.ranked, ())
        self.assertEqual(len(out.scores), 1)
        self.assertEqual(out.scores[0].score, 0.0)

    def test_empty_corpus_and_empty_or_oversized_queries(self):
        empty_snap = _snapshot()
        empty_idx = fit_keywords(empty_snap)
        self.assertTrue(empty_idx.is_empty)

        out = score_keywords("black bag", empty_idx, snapshot=empty_snap)
        self.assertTrue(out.zero_signal)
        self.assertEqual(out.ranked, ())

        for bad_q in ("", "   ", "\x00bad", "x " * 1100):
            with self.subTest(bad_q=repr(bad_q[:15])):
                with self.assertRaises(InvalidKeywordQueryError):
                    score_keywords(bad_q, empty_idx)

    def test_duplicate_documents_preserve_distinct_items_with_deterministic_uuid_tie_break(self):
        u_high = "99999999-0000-0000-0000-000000000001"
        u_low = "11111111-0000-0000-0000-000000000001"
        d_high = _make_item(u_high, "Black leather wallet", "കറുത്ത ലെതർ വാലറ്റ്")
        d_low = _make_item(u_low, "Black leather wallet", "കറുത്ത ലെതർ വാലറ്റ്")

        # Pass in reversed UUID order to prove sorting is canonical.
        snap = _snapshot(d_high, d_low)
        idx = fit_keywords(snap)
        out = score_keywords("black leather wallet", idx, snapshot=snap, method="combined")

        self.assertEqual(len(out.ranked), 2)
        self.assertAlmostEqual(out.ranked[0].score, out.ranked[1].score, places=12)
        self.assertEqual([str(r.item_public_id) for r in out.ranked], [u_low, u_high])

        # Repeated run must yield bit-for-bit identical scores and order.
        out2 = score_keywords("black leather wallet", idx, snapshot=snap, method="combined")
        self.assertEqual(out.ranked, out2.ranked)

    def test_rank_keyword_candidates_filters_nonfinite_and_zero(self):
        uid_a = UUID("00000000-0000-0000-0000-00000000000a")
        uid_b = UUID("00000000-0000-0000-0000-00000000000b")
        uid_c = UUID("00000000-0000-0000-0000-00000000000c")
        rev = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        ranked = rank_keyword_candidates([
            KeywordScore(uid_a, rev, float("nan"), 0.0, 0.0, 0.0, 0.0),
            KeywordScore(uid_b, rev, 0.0, 0.0, 0.0, 0.0, 0.0),
            KeywordScore(uid_c, rev, 0.42, 0.42, 0.42, 0.0, 0.0),
        ])
        self.assertEqual([r.item_public_id for r in ranked], [uid_c])

    def test_index_invalidation_on_publication_category_date_and_scope_changes(self):
        base = _make_item("10000000-0000-0000-0000-000000000001", "Black leather wallet", "കറുത്ത വാലറ്റ്")
        snap = _snapshot(base)
        idx = fit_keywords(snap)
        self.assertTrue(verify_index_freshness(snap, idx))

        mutations = [
            _snapshot(replace(base, publication_revision=uuid4())),
            _snapshot(replace(base, category_name_en="Pouch")),
            _snapshot(replace(base, found_on=date(2026, 3, 11))),
            _snapshot(replace(base, description_en="Brown leather wallet")),
            SyntheticSnapshot(
                candidates=(base,),
                effective_filters=SyntheticEffectiveFilters(
                    location_ids=(base.location_public_id, uuid4()),
                    expanded=True,
                ),
            ),
        ]
        for mutated in mutations:
            with self.subTest(mutated=mutated):
                self.assertFalse(verify_index_freshness(mutated, idx))
                with self.assertRaises(StaleKeywordIndexError):
                    score_keywords("wallet", idx, snapshot=mutated)

    def test_literal_baseline_raw_vs_nfc(self):
        nfd_ml = unicodedata.normalize("NFD", "റോസ് കുട")
        nfc_ml = unicodedata.normalize("NFC", "റോസ് കുട")
        self.assertNotEqual(nfd_ml, nfc_ml)
        item = _make_item("10000000-0000-0000-0000-000000000001", "Rose umbrella", nfc_ml)
        corpus = build_candidate_corpus(_snapshot(item))
        raw_scores, nfc_scores = score_literal_baseline(nfd_ml, corpus)
        self.assertEqual(raw_scores[item.item_public_id], 0.0)
        self.assertEqual(nfc_scores[item.item_public_id], 1.0)


if __name__ == "__main__":
    unittest.main()
