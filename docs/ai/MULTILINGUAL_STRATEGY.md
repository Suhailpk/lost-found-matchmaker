# Multilingual text strategy

Approved languages are English, Malayalam, Manglish and mixed-language descriptions. Preserve original input during processing (memory only for ad hoc queries). Model weights and final transliteration/translation approaches remain experiment-dependent.

## Processing proposal

```mermaid
flowchart TD
    A["Validated original text"] --> B["NFC and whitespace normalization"]
    B --> C["Identify script spans and protected terms"]
    C --> D["Unicode word and character features"]
    C --> E["Bounded bilingual vocabulary alternatives"]
    C --> F["Optional local transliteration and translation"]
    D --> G["Keyword scores"]
    E --> G
    F --> H["English or multilingual encoder input"]
    G --> I["Calibrated ranking"]
    H --> I
```

1. Trim Unicode whitespace, reject empty and control-heavy inputs, apply NFC to both candidate text and query. Casefold Latin text for lexical matching, with original capitalization available for brand terms. Do not strip combining marks, vowel signs, ZWJ/ZWNJ or distinguishing numbers. Treat punctuation and whitespace deliberately. Keep raw text only within the request.
2. Segment runs of Malayalam, Latin and other script/digit symbols. Use a mark-aware tokenizer (start with letters/numbers and preserve adjacent marks and joiners). For a word n-gram keep Malayalam grapheme/orthographic sequences intact. Test Python regex default behavior and use Unicode-aware custom segmentation, not ASCII `[a-z]` or generic `\w+` blindly. Character n-grams may operate on grapheme clusters or NFC codepoints with tests for marks.
3. Preserve English brand names, acronyms, patterns and negatives. Map small vocabulary alternatives for colors, category, size and material. Transliterate only likely Manglish spans, and keep original Latin terms. Do not map ambiguous words globally.
4. Compare local Malayalam-to-English translation with direct multilingual embeddings. Use translation as a separate encoder input or lexical variant, with version and fallback behavior. No external translation calls. Never write generated text into the original reviewed publication. For queries beyond model token limits, prefer readable feedback or a tested chunking rule over silent truncation.
5. Keep a small bounded variant count (propose max 3 alternatives per query, validate at 4.5). Use the same language channels for all candidates. Calibrate variant aggregation separately to avoid giving expanded queries unfair score boosts.

## Existing evidence

The Phase 3.11 experiment used 12,000 synthetic inventory items and case-insensitive substring search. NFC recovered 372 matches for composed Malayalam `കോട്ട` when raw search found zero against decomposed stored text. The median database time changed from 18.587 to 23.970 ms. A paraphrase about a backpack with a red zip did not match by substring. This historic benchmark predates current publication revisions. Repeat on reviewed text in Phase 4.7 and compare normalization at index time. [Measured benchmark](../PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md#measured-query-plans-and-bilingual-search)

## Compare candidate approaches

| Method | Strength | Limitation and proposed test |
| --- | --- | --- |
| Direct multilingual encoder | Learns cross-lingual semantic representations | Malayalam alignment and Manglish are uncertain. Compare independently by language. |
| Malayalam-to-English local translation | Uses English-capable CLIP and expands lexical matching | May change color, negation, proper nouns or specific features. Verify with bilingual annotator and exact attribute tests. |
| Manglish transliteration | Makes Latin phonetic spelling comparable to Malayalam script | Multiple spellings and mixed English create ambiguity. Keep alternatives and test protected brand text. |
| Local bilingual mapping | Cheap, interpretable and can work offline | Limited vocabulary and ambiguity. Version manually reviewed mappings, avoid leakage from held-out queries. |
| Character TF-IDF | Robust to partial words and modest typos within the same script | Cannot bridge unrelated scripts by itself. Test short strings and overmatching. |
| Mixed-language spans | Preserves brand and attribute tokens across scripts | Detection of Manglish versus English is unreliable; offer both safe variants where uncertain. |

For later local experiments consider AI4Bharat [IndicXlit](https://github.com/AI4Bharat/IndicXlit), whose repository describes Malayalam roman/native conversion and MIT license for code and models. The [IndicTrans2 repository](https://github.com/AI4Bharat/IndicTrans2) and [indic-en distilled 200M checkpoint card](https://huggingface.co/ai4bharat/indictrans2-indic-en-dist-200M) are candidates for translation. Verify Malayalam route `mal_Mlym` to `eng_Latn`, exact version, license, access terms, Python 3.12 compatibility, trusted code and runtime resource footprint before selection. The inspected IndicTrans2 checkpoint card declares MIT and is gated, with an access-conditions agreement. It uses custom model code, which needs inspection and a pinned revision before any execution. No packages or weights downloaded here. Prefer local vocabulary plus Unicode baseline if translation is too heavy; record gaps and evaluate the coverage.

## Illustrative cases (proposed outputs, not model predictions)

| Input | Expected normalization/handling |
| --- | --- |
| chuvanna zip ulla karutha bag / chuvana zip ulla karutha bag / karutta bag | Keep Latin originals; reviewed alternatives may map chuvanna to ചുവന്ന/red and karutha to കറുത്ത/black. Do not conflate distinct colors. |
| കറുത്ത Nike ബാഗ് | Keep Nike and കറുത്ത; optional lexical black and bag terms. |
| നീല കുപ്പി / neela kuppi / blue bottle | Map neela ↔ നീല ↔ blue, kuppi ↔ കുപ്പി ↔ bottle when category context supports it. |
| തുകൽ വാലറ്റ് / leather wallet | Map material separately from category, preserve leather. Do not treat synthetic leather as genuine leather. |
| notebook / exercise book | Related category aliases with separate original tokens. |
| ബാഗ് | Broad category only. Missing color/brand is unknown, not contradiction and never invent details. |
| red zip, not red bag / ചുവന്ന സിപ്പ്, ബാഗ് ചുവപ്പല്ല | Retain negation and attribute association. A naive bag-of-words can confuse both, so mark lexical limitation and test explicitly. |
| black bag and blue bag describing one item | Keep both contradictory cues, request clarification or lower confidence through tested handling, never silently remove a detail. |
| കോട്ട composed/decomposed | NFC-equivalent, retain marks and test exact codepoint canonical equivalence. |

Measure word/character token outputs, invariance to NFC/NFD, brand preservation, spell variants, incomplete query behavior, local translation attribute accuracy and resulting retrieval performance. Separate translation quality from retrieval scores. Record unmapped terms, and compare with original-language scores without ever storing private queries in logs. [Ranking](MATCHING_AND_RANKING.md)

> **Phase 4.5 Implementation Note:** Pure-stdlib NFC normalization, mark-aware Unicode tokenization, curated vocabulary (`v2026.12.4.5`), clause-scoped negation diagnostics, and bounded (`<= 3`) alternatives are now implemented in `backend/matching/text_preprocessing.py` (`v4.5.0`) and `vocabulary.py`. See [Phase 4.5 technical report](PHASE_4_5_PREPROCESSING_REPORT.md).

> **Phase 4.8 Cross-Modal Measurement Note:** On `10` approved external calibration images (`28` queries), pairing `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` with Phase 4.5 bounded alternatives improved overall Top-1 from `22/28` (`0.786`) to `24/28` (`0.857`) and MRR@3 from `0.8214` to `0.9048`, boosting Malayalam script from `1/6` (`0.2500` MRR) to `4/6` Top-1 / `5/6` Top-3 (`0.7500` MRR), while Phase 4.7 TF-IDF reached `5/6` (`0.9167` MRR) on native Malayalam reviewed text—validating our planned TF-IDF + CLIP hybrid path without needing a heavy local neural translation model yet. See [Phase 4.8 technical report](PHASE_4_8_MODEL_SELECTION_REPORT.md).

> **Phase 4.11 PostgreSQL Retrieval Verification:** Running `search_text_to_image()` end-to-end against PG16 stored `ItemEmbedding` previews reproduced the variant trade-off cleanly (`clip_alternatives`: `25/28 = 0.8929` Top-1, `27/28 = 0.9643` Top-3, `0.9286` MRR@3; `ml` `4/6` Top-1 / `5/6` Top-3, `manglish` `5/5`, `mixed` `4/4`, `short_typo` `3/3`, `en` `9/10` trading `1` rank vs `10/10` direct). See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).
