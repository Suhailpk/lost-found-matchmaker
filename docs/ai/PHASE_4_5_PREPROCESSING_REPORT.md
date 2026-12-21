# Phase 4.5 Technical Report — Multilingual Text Preprocessing

**Module:** `backend/matching/text_preprocessing.py` (`v4.5.0`) & `backend/matching/vocabulary.py` (`v2026.12.4.5`)  
**Notebook:** `experiments/notebooks/02_multilingual_text_preprocessing.ipynb` (Kernel: `Lost & Found Matchmaker AI`)  
**Constraint Compliance:** Pure Python stdlib, zero ML dependencies, zero network calls, zero database writes, zero private query logging, no dataset files modified.

---

## 1. Implemented Architecture & Rules

1. **Validation & Bounds (`validate_raw_input`):**
   - Rejects non-`str` (`TypeError`), empty/punctuation-only inputs (`EmptyInputError`), disallowed control/format characters excluding `\t`, `\n`, `\r`, ZWJ (`\u200D`), and ZWNJ (`\u200C`) (`InvalidControlCharacterError`), and inputs `> 2000` characters (`OversizedInputError`, no silent truncation).
2. **Unicode Normalization (`normalize_text` & `casefold_preserving_malayalam`):**
   - Applies Unicode **NFC**, collapses Unicode whitespace to single ASCII spaces, normalizes typographic quotes/dashes, preserves Malayalam vowel signs/virama and internal ZWJ/ZWNJ, collapses repeated joiners, and preserves original case alongside Latin `.casefold()`.
3. **Mark-Aware Tokenization (`tokenize_text`):**
   - Segments intact Malayalam orthographic runs (`[\u0D00-\u0D7F]+(?:[\u200C\u200D][\u0D00-\u0D7F]+)*`) and Latin/alphanumeric tokens including hyphenated/decimal models (`HD-435`, `USB-C`, `1.5`, `don't`).
4. **Curated Vocabulary & Bounded Alternatives (`vocabulary.py`, `build_query_alternatives`):**
   - `45` curated entries (`13` lost-and-found categories including footwear, `11` colours, `5` materials, `15` attributes, `1` negation entry) plus `15` contextual phrase mappings (`chuvanna zip`, `karutha bag`, `neela kuppi`, etc.).
   - Generates **at most `3` alternatives**: (1) casefolded original, (2) phrase/English-pivot variant (skipping `ambiguous=True` terms like `velli`), and (3) Malayalam cross-reference (only when non-Malayalam curated terms exist).
5. **Clause-Scoped Attribute & Negation Diagnostics:**
   - Extracts adjacent attribute phrases per comma/semicolon clause (`Red zip` separated from `not a red bag`), records `negated_clauses` (English + Malayalam `-ല്ല`/`അല്ല`/`ഇല്ല`), and flags same-clause multi-colour conjunctions (`multiple_colors_in_clause:black,blue`) and ambiguous terms (`ambiguous_term:velli`).

---

## 2. Measured Tokenization & Notebook Comparison Results

Executed all `5` code cells of `02_multilingual_text_preprocessing.ipynb` via `nbclient` (`Lost & Found Matchmaker AI`, `1.34 s` total; `5.21 ms` for `13` synthetic queries = `0.40 ms/query`):

| Input | Naive `\w+` | Mark-Aware Output / Result |
| --- | --- | --- |
| `കറുത്ത Nike ബാഗ്` | `['കറ', 'ത', 'ത', 'Nike', 'ബ', 'ഗ']` | `['കറുത്ത', 'Nike', 'ബാഗ്']` (`mixed_malayalam_latin`, `Nike` kept) |
| `OnePlus USB-C charger HD-435 size 1.5` | `['OnePlus', 'USB', 'C', ..., '1', '5']` | `['OnePlus', 'USB-C', 'charger', 'HD-435', 'size', '1.5']` |
| `Red zip, not a red bag` | Loses clause structure | Phrases: `('Red zip', 'red bag')`, Negated: `('not a red bag',)` |
| `ചുവന്ന സിപ്പ്, ബാഗ് ചുവപ്പല്ല` | Drops marks on every word | Phrases: `('ചുവന്ന സിപ്പ്',)`, Negated: `('ബാഗ് ചുവപ്പല്ല',)` |
| `Karutha bag with chuvanna zip` | No cross-script link | 3 bounded alts including `'black backpack with red zip'` |
| `velli watch` | Ambiguous | Flagged `ambiguous_term:velli`; not blindly mapped to `silver` |
| `ZebroX99 backpack` | — | Profile `latin_or_english`; `ZebroX99` unmapped, zero fabricated translations |

---

## 3. Known Limitations & Future Improvements

- **Rule-based Manglish coverage:** Unseen phonetic variants (e.g., `karuttha`, `chuvapp`) remain unmapped until added to `vocabulary.py` or paired with character TF-IDF (Phase 4.7) / benchmarked transliteration (`IndicXlit` in 4.8).
- **Lexical negation scope:** Clause-level negation diagnostics (`negated_clauses`) preserve negative cues for downstream ranking and diagnostics, but full syntactic dependency parsing is out of scope for rule-based lexical preprocessing.
- **No dataset tuning:** Tested exclusively on synthetic bilingual fixtures (`249` backend tests + `15` dataset tests passed; `ready_for_final_evaluation` in `dataset/v01` remains `false`).
