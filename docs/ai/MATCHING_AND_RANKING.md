# Retrieval and ranking strategy

## Keyword baseline

The existing substring search checks the literal query against reviewed English and Malayalam fields. It is valuable as a deterministic zero-model comparison. TF-IDF adds weighted partial overlap and downweights common terms. It depends on words shared with the inventory and has weak visual/semantic understanding, especially across scripts.

For token t in document d, use raw count tf(t,d), smoothed idf(t) = ln((1+N)/(1+df(t)))+1, then L2-normalize the document vector. Example, three labels “red bag”, “blue bag”, “red bottle”. The term bag occurs twice, so idf = ln(4/3)+1 ≈ 1.288. Bottle occurs once, giving ln(4/2)+1 ≈ 1.693. A rare distinctive word receives more influence. This is illustrative math, not experiment data.

Proposed candidate corpus is one reviewed bilingual document per eligible item plus safe category name(s), with separate English/Malayalam and bounded reviewed aliases as channels. No private field or ground truth. Start with word 1–2 grams and character 3–5 grams as experimental settings, configurable. Word grams preserve short phrases such as red zip. Character grams tolerate missing/changed letters and word fragments. Normalize NFC across both corpus and query, preserve Malayalam marks, and use a custom Unicode-aware tokenizer with scikit-learn token_pattern disabled when custom tokenizer is active. Use strip_accents=None, avoid English stop-word lists and preserve meaningful negatives. Character analyzer choices and n-gram range are evaluation-dependent. [Vectorizer reference](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html)

Fit IDF on reviewed gallery text only. Never fit or expand vocabulary using evaluation query/answer text. Build or refresh when eligible item text, review revision, taxonomy, preprocessing or approved snapshot changes. Prefer a small in-process sparse index with an immutable fingerprint (review revision, reviewed text checksum, category and preprocessing recipe). If the index may contain extra old candidates, current filters and revision checks must remove them before scoring and return. At 30–300 photos rebuilding from the live eligible snapshot is practical until measured otherwise. Use same corpus for comparative algorithms and pre-register scope for each query. An empty corpus, empty/whitespace query, or all out-of-vocabulary terms cannot produce meaningful cosine scores. Reject invalid empty query, and treat valid zero vector as missing lexical signal. If no usable signal remains, return No close match. Do not substitute arbitrary zero-score or first-row results.

Evaluate literal NFC substring, word TF-IDF, character TF-IDF, and calibrated word+character. Track partial descriptions, short tokens, transliteration, misspellings, synonyms and absent tokens. Substring often fails paraphrases; TF-IDF can retrieve some partial matches but cannot infer an absent distinguishing attribute. [Phase 3 comparison](MULTILINGUAL_STRATEGY.md#existing-evidence) · [Phase 4.7 baseline report](PHASE_4_7_TFIDF_REPORT.md)

> **Phase 4.7 Implementation Note (`v4.7.0`):** Implemented in `backend/matching/keywords.py` using `word_tokenizer_nfc`, `char_preprocessor_nfc`, lazy-loaded scikit-learn `TfidfVectorizer` (`word` 1–2, `char` 3–5, `smooth_idf=True`, `norm="l2"`, `strip_accents=None`, `lowercase=False`), bounded variant `np.max` fusion, `corpus_fingerprint()` freshness validation, and deterministic `(-score, UUID)` ordering (`0.5 * word + 0.5 * char` baseline). Synthetic evaluation (`24` items, `22` positive + `6` negative queries) achieved `1.0000` Top-1 (`22/22`) and `1.0000` MRR@3 for `combined` and `char` vs `0.9091` (`20/22`, failing typos) for `word` and `0.1818` (`4/22`) for `literal_raw`/`literal_nfc`; final rejection thresholds remain deferred to Phase 4.14.

## Dense comparisons

Given vectors a and b:

- Dot product is a·b = sum(a_i b_i). For a=(3,4), b=(6,8), dot=50. A larger magnitude can dominate raw dot.
- Cosine = (a·b)/(||a|| ||b||), here 50/(5×10)=1. For a=(3,4), c=(4,3), cosine=24/25=0.96. Zero norms have no defined cosine and must be rejected.
- Euclidean distance is sqrt(sum((a_i-b_i)^2)). For a,b, distance=5 despite perfect cosine. Normalize first if direction matters.
- With unit vectors, dot equals cosine and squared Euclidean distance = 2−2 cosine. Smaller distance corresponds to larger cosine. Use normalized cosine initially for sparse and dense features. Model logits and softmax probabilities are distinct score types.

> **Phase 4.11 Text-to-Image Implementation Note (`v4.11.0`):** Implemented reusable scoring in [similarity.py](../../backend/matching/similarity.py) and PostgreSQL retrieval in [text_image.py](../../backend/matching/text_image.py) (`search_text_to_image()`), enforcing exact recipe matching, bounded live SHA-256 verification (`get_fresh_ready_embeddings()`), query-variant max pooling (`<= 3`), `max` item-level aggregation (`mean`/`top2_mean` tested for comparison), final `revalidate_candidates()`, and deterministic `(-score, item_uuid, img_uuid)` ordering. On the identical `10`-item PG16 calibration cohort (`28` pos + `4` neg), `clip_alternatives` achieved `25/28` (`0.8929`) Top-1, `27/28` (`0.9643`) Top-3, and `0.9286` MRR@3 (negatives `0.1719–0.1915`, positive min `0.2014`) vs `26/28` Top-1 / `28/28` Top-3 / `0.9643` MRR@3 for `tfidf_combined`. See [Phase 4.11 report](PHASE_4_11_TEXT_TO_IMAGE_MATCHING.md).

Text-to-image encodes a text variant and compares against candidate image vectors. Image-to-image uses a separately captured query image and the paired vision encoder. Both require a compatible recipe; even equal-length vectors from distinct models are incomparable. No image score is computed for a no-photo exception. Use max eligible image score per item as a first aggregation experiment; compare mean/top-k if items with many photos get an unfair advantage. Document the winning image token internally, but return only existing approved previews. Multiple photos never occupy multiple result slots.

## Fusion and calibration

Raw sparse scores are usually in [0,1] for nonnegative TF-IDF; dense cosine may be negative and its distribution differs by model, language and modality. Mapping (cos+1)/2 changes range only. Compare on calibration data and use monotonic empirical score mapping (for example fixed quantile bins or a small calibrated logistic transform if samples permit), preserving the calibrated scale and choosing threshold per supported mode. Avoid unstable per-query min/max scaling that turns the best poor match into 1. Fit only using calibration positives, mismatched eligible negatives and no-match queries. Log raw scores in local synthetic experiment artifacts only. Document sample limits and reliability on held-out data.

Weighted fusion example with hypothetical already calibrated scores 0.8 lexical and 0.5 image-text yields 0.65 with equal weighting. The actual weights and thresholds remain unset until validation. For reciprocal rank fusion (RRF), score = sum(1/(k+rank)). If k=10 for an illustration, item ranking first in lexical and third in image-text gets 1/11+1/13≈0.168, and a candidate ranking second in both gets 2/12≈0.167. RRF handles differing score scales but can still rank poor candidates, so calibrate rejection against absent queries. Choose k, weights and missing-signal treatment via calibration. Do not treat either value as ownership probability.

| Mode | Proposed scoring |
| --- | --- |
| Text-only | Keyword rank, text-image rank and text hybrid evaluated independently. Text-only candidates with no photo may receive keyword score with applicable calibrated missing-modality rule. |
| Image-only | Image-image cosine and item aggregation using current approved photo vectors. No-photo candidates lack a signal and are excluded. |
| Combined | Keyword and text-image signals plus image-image. Compare weighted calibrated scores and RRF, plus optional normalized text/query-image vector fusion only within one compatible shared space. |
| Hybrid missing modality | Evaluate fallback for explicitly available lexical signal with separately calibrated threshold, or exclude unsupported candidate when no appropriate calibration exists. Do not renormalize arbitrary weights if doing so invalidates threshold. Stale rows are excluded. |

Combined mode needs both valid inputs, separate temporary upload cleanup, aligned recipe, and calibration examples where photo and text agree or conflict. Avoid silently suppressing contradictory modalities. Use user feedback/clarification when inputs conflict, or decline low-confidence matches with documented policy. Unsupported mode or encoder failure returns an error instead of an apparently successful no-match.

## Result selection

Filter by authorized snapshot first. Score only eligible data, aggregate by distinct item ID, apply calibrated threshold (inclusive boundary), sort descending and break ties by stable public UUID, then return up to three distinct eligible items. Revalidate scope, source revisions and approval tokens before delivery. If a candidate changed, exclude it and consider further already scored, current eligible candidates only. No implicit location/date expansion. When all signals are absent or below threshold, a valid search response says exactly **No close match.**

Ranker version records preprocessing, fitted corpus fingerprint, model recipes, aggregation, mapping, weights and rejection policy. No score in the public response. Any subsequent claim is independently authenticated and verified by existing human workflow. [Architecture](AI_ARCHITECTURE.md) · [Evaluation](EVALUATION_STRATEGY.md)
