"""Synthetic unit tests for Phase 4.5 multilingual text preprocessing."""
from __future__ import annotations

import logging
import unicodedata

from django.db import connection
from django.test import SimpleTestCase, TestCase

from matching.text_preprocessing import (
    MAX_INPUT_LENGTH,
    MAX_QUERY_ALTERNATIVES,
    PREPROCESSING_VERSION,
    VOCABULARY_VERSION,
    EmptyInputError,
    InvalidControlCharacterError,
    OversizedInputError,
    normalize_text,
    preprocess_text,
)


class MultilingualPreprocessingTests(SimpleTestCase):
    def test_versions_are_explicit(self):
        self.assertEqual(PREPROCESSING_VERSION, "4.5.1")
        self.assertEqual(VOCABULARY_VERSION, "2026.12.4.5")

    def test_contextual_phrase_boundary_and_accented_latin_brands(self):
        # Substring inside another token must NOT trigger contextual phrase replacement
        sub = preprocess_text("myneela kuppix")
        self.assertEqual(sub.alternatives, ("myneela kuppix",))
        self.assertEqual(sub.mapped_concepts, {})

        # Exact token boundary DOES trigger contextual phrase replacement
        exact = preprocess_text("neela kuppi")
        self.assertIn("blue bottle", exact.alternatives)

        # Accented Latin brand names stay intact as single tokens
        hermes = preprocess_text("Hermès leather wallet")
        self.assertEqual(hermes.token_strings, ("Hermès", "leather", "wallet"))
        self.assertEqual(hermes.unmapped_tokens, ("Hermès",))
        pokemon = preprocess_text("Pokémon keychain")
        self.assertEqual(pokemon.token_strings, ("Pokémon", "keychain"))

    def test_english_text_preserves_brands_attributes_and_sizes(self):
        res = preprocess_text("Black Nike backpack with a red zip")
        self.assertEqual(res.script_profile, "latin_or_english")
        self.assertIn("Nike", res.token_strings)
        self.assertIn("Nike", res.unmapped_tokens)
        self.assertIn("red zip", res.attribute_phrases)
        self.assertIn("black", res.mapped_concepts)
        self.assertIn("backpack", res.mapped_concepts)
        self.assertFalse(res.has_negation)

        watch = preprocess_text("Pink watch size 38")
        self.assertIn("38", watch.token_strings)
        self.assertIn("pink", watch.mapped_concepts)
        self.assertIn("watch", watch.mapped_concepts)

        earbuds = preprocess_text("OnePlus black earbuds HD-435 1.5")
        self.assertIn("OnePlus", earbuds.token_strings)
        self.assertIn("HD-435", earbuds.token_strings)
        self.assertIn("1.5", earbuds.token_strings)

    def test_malayalam_nfc_nfd_equivalence_and_combining_marks(self):
        composed = unicodedata.normalize("NFC", "കോട്ട ബാഗ് ചുവന്ന സിപ്പ്")
        decomposed = unicodedata.normalize("NFD", "കോട്ട ബാഗ് ചുവന്ന സിപ്പ്")
        self.assertNotEqual(composed, decomposed)

        res_nfc = preprocess_text(composed)
        res_nfd = preprocess_text(decomposed)
        self.assertEqual(res_nfc.normalized_text, res_nfd.normalized_text)
        self.assertEqual(res_nfc.casefolded_text, res_nfd.casefolded_text)
        self.assertEqual(res_nfc.tokens, res_nfd.tokens)
        self.assertEqual(res_nfc.alternatives, res_nfd.alternatives)
        self.assertEqual(res_nfc.script_profile, "malayalam")
        self.assertEqual(res_nfc.token_strings, ("കോട്ട", "ബാഗ്", "ചുവന്ന", "സിപ്പ്"))
        # Vowel signs and virama must stay attached inside intact words
        self.assertIn("ോ", res_nfc.token_strings[0])
        self.assertIn("്", res_nfc.token_strings[1])

    def test_zwj_and_zwnj_preservation(self):
        text = "\u200dഅവൻ\u200d\u200d   ബാഗ്\u200c കണ്ടു\u200c"
        norm = normalize_text(text)
        self.assertFalse(norm.startswith("\u200d"))
        self.assertFalse(norm.endswith("\u200c"))
        self.assertIn("അവൻ\u200d", norm)
        self.assertNotIn("\u200d\u200d", norm)
        self.assertIn("ബാഗ്\u200c", norm)

    def test_manglish_variants_and_mixed_language(self):
        for variant in ("karuppu bag", "karutha bag", "karutta bag"):
            res = preprocess_text(variant)
            self.assertIn("black", res.mapped_concepts)
            self.assertIn("backpack", res.mapped_concepts)
            self.assertLessEqual(len(res.alternatives), MAX_QUERY_ALTERNATIVES)

        mixed_ml_en = preprocess_text("കറുത്ത Nike ബാഗ്")
        self.assertEqual(mixed_ml_en.script_profile, "mixed_malayalam_latin")
        self.assertIn("Nike", mixed_ml_en.token_strings)
        self.assertIn("black", mixed_ml_en.mapped_concepts)
        self.assertIn("backpack", mixed_ml_en.mapped_concepts)

        mixed_manglish = preprocess_text("Karutha bag with chuvanna zip")
        self.assertEqual(mixed_manglish.script_profile, "mixed_english_manglish")
        self.assertIn("black backpack with red zip", mixed_manglish.alternatives)

    def test_negation_and_contrasting_colors_preserved(self):
        bottle = preprocess_text("Blue water bottle, not green")
        self.assertTrue(bottle.has_negation)
        self.assertEqual(bottle.negated_clauses, ("not green",))

        zip_neg = preprocess_text("Red zip, not a red bag")
        self.assertTrue(zip_neg.has_negation)
        self.assertEqual(zip_neg.attribute_phrases, ("Red zip", "red bag"))
        self.assertEqual(zip_neg.negated_clauses, ("not a red bag",))

        ml_neg = preprocess_text("ചുവന്ന സിപ്പ്, ബാഗ് ചുവപ്പല്ല")
        self.assertTrue(ml_neg.has_negation)
        self.assertEqual(ml_neg.attribute_phrases, ("ചുവന്ന സിപ്പ്",))
        self.assertEqual(ml_neg.negated_clauses, ("ബാഗ് ചുവപ്പല്ല",))

        conflict = preprocess_text("black bag and blue bag")
        self.assertIn("multiple_colors_in_clause:black,blue", conflict.ambiguous_or_conflicting_cues)

    def test_unknown_and_ambiguous_terms_not_fabricated(self):
        unknown = preprocess_text("ZebroX99 qwertyxyz")
        self.assertEqual(unknown.script_profile, "latin_or_english")
        self.assertEqual(unknown.mapped_concepts, {})
        self.assertEqual(unknown.unmapped_tokens, ("ZebroX99", "qwertyxyz"))
        self.assertEqual(unknown.alternatives, ("zebrox99 qwertyxyz",))

        ambig = preprocess_text("velli watch")
        self.assertIn("ambiguous_term:velli", ambig.ambiguous_or_conflicting_cues)
        # Ambiguous term 'velli' must not be blindly replaced with 'silver'
        self.assertTrue(all("silver" not in alt for alt in ambig.alternatives))

    def test_invalid_empty_control_and_oversized_inputs(self):
        for bad_empty in ("", "   \t\n\u00a0 ", "...", "!!!"):
            with self.assertRaises(EmptyInputError):
                preprocess_text(bad_empty)

        for bad_ctrl in ("bag\x00", "bag\x07", "bag\u202e"):
            with self.assertRaises(InvalidControlCharacterError):
                preprocess_text(bad_ctrl)

        with self.assertRaises(OversizedInputError):
            preprocess_text("a" * (MAX_INPUT_LENGTH + 1))

        with self.assertRaises(TypeError):
            preprocess_text(12345)  # type: ignore[arg-type]

    def test_deterministic_and_bounded_alternatives(self):
        query = "Karutha bag with chuvanna zip and brown leather wallet"
        first = preprocess_text(query)
        second = preprocess_text(query)
        self.assertEqual(first, second)
        self.assertLessEqual(len(first.alternatives), MAX_QUERY_ALTERNATIVES)
        self.assertGreaterEqual(len(first.alternatives), 1)


class PreprocessingIsolationTests(TestCase):
    def test_no_database_writes_or_private_query_logging(self):
        secret_query = "private-query-wallet-token-991"
        records: list[str] = []

        class CaptureHandler(logging.Handler):
            def emit(self, record):
                records.append(self.format(record))

        handler = CaptureHandler()
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            with self.assertNumQueries(0, using=connection.alias):
                res = preprocess_text(secret_query)
        finally:
            root_logger.removeHandler(handler)

        self.assertEqual(res.normalized_text, secret_query)
        self.assertFalse(any(secret_query in msg for msg in records))
