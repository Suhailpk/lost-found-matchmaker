# Phase 4 learning guide — From photographs to ranked suggestions

Lost & Found Matchmaker uses information retrieval to help an owner find possible matching possessions within published inventory. A user might describe a bag in Malayalam, upload a separate picture, or submit both. Matching provides candidates. Staff use private distinguishing evidence and real custody verification before any item can be released.

## 1. The architecture

```mermaid
flowchart LR
    A["Approved item and preview"] --> B["Gallery features"]
    C["Owner text / photo"] --> D["Temporary query features"]
    B --> E["Eligible candidate scoring"]
    D --> E
    E --> F["Fusion and rejection"]
    F --> G["Up to three suggestions"]
    G --> H["Claim"]
    H --> I["Staff verification"]
    I --> J["Handover"]
```

Django controls sessions, authorization, database records, publication and claims. NumPy handles numerical arrays. Scikit-learn builds a lexical index. The CPU-loaded pretrained CLIP model encodes images and text. PostgreSQL holds versioned image vectors and provenance. The API calls these services without exposing private photos, scores or internal ownership details. Start with [the architecture](../ai/AI_ARCHITECTURE.md), then read `backend/matching/search_service.py` and the [API contract](../ai/MATCHING_API_CONTRACT.md).

## 2. Data collection and annotation

An annotation describes what a photo contains. Write reviewed descriptions, category, visible attributes, date, location, provenance and rights. A separate ground-truth record says which physical object a query should retrieve or whether the catalog has no correct object.

One physical bottle may have four photographs from different views, but it remains one object. Independent query photos must be separately captured rather than copied or cropped from a gallery photo. Calibration data helps choose a model and threshold, then an untouched test partition estimates how the chosen system generalizes. Keeping all photographs of one physical object together avoids giving the evaluation a memorized answer. Fitting TF-IDF to queries or tuning thresholds after seeing held-out errors causes leakage.

Our local pilot has 5 primary staged objects of 30 intended, plus one extension and 17 licensed external objects. Twenty-four personal derivatives have limited owner approval, and seven external images are quarantined. Query sets and full source records stay local. Read [dataset design](../ai/DATASET_DESIGN.md), [pipeline report](../ai/DATASET_VALIDATION_REPORT.md) and notebooks 02–05 before future data work.

## 3. Text normalization and TF-IDF

Malayalam can have visually equivalent strings encoded with different sequences of Unicode code points. NFC combines canonical equivalents. Manglish uses Latin-letter variants, such as `karutha bag` and `karutta bag`; mixed-language input may combine an English brand with Malayalam script. The local vocabulary and alternatives preserve known meaning, colour, material, negation and unknown words. They cannot translate every sentence or spelling.

TF-IDF assigns a feature to each term. TF measures term frequency inside a document and IDF reduces the importance of words found in many gallery documents. For intuition, if 10 documents contain “bag” in five and “zipper” in one, using unsmoothed IDF gives log(10/5) ≈ .693 and log(10/1) ≈ 2.303. Scikit-learn uses the documented smoothed formula in our actual index. Rare distinguishing words become more useful. Word n-grams (one or two words) capture phrases like “red zip”; character n-grams (3–5 characters) help when words are partial or misspelled. The sparse vector holds only nonzero features. The fit uses public gallery labels. The query is transformed by that existing index. A query made entirely of unseen words gives zero lexical evidence.

Read `backend/matching/text_preprocessing.py`, `vocabulary.py`, `keywords.py`, and notebooks 02 and 04. Try comparing an NFC-equivalent Malayalam query and a Manglish variant without adding either query to the gallery vocabulary.

## 4. Vectors and similarity

A scalar is one number. A vector is an ordered list of numbers such as [3, 4]. A matrix stacks vectors. An embedding is a learned numeric representation. CLIP maps a text description and image into vectors of 512 components. Dense means most components can contain useful information, unlike a sparse word matrix.

For A=[3,4] and B=[4,3], their dot product is 3×4 + 4×3 = 24. Both L2 magnitudes are sqrt(3²+4²) = 5. Cosine similarity is 24/(5×5) = .96. L2 normalization divides by magnitude; the resulting vectors [.6,.8] and [.8,.6] have magnitude 1. Their dot product is .96. With unit vectors, squared Euclidean distance is 2 − 2×cosine = .08. A zero vector lacks a direction and cannot be cosine-normalized.

The model learns the vector space during pretraining using image-caption relationships. This project loads pretrained ViT-B/32 weights for inference only. An image encoder consumes resized, normalized RGB pixels, and a text encoder uses subword tokens. Both project to the same space. This lets a text vector rank an image vector by similarity. Image-to-image compares two image embeddings. Similar style and colour can yield high cosine, even for different physical items. Read notebooks 01, 05–09, `encoders.py`, `similarity.py`, `text_image.py`, and `image_image.py`.

## 5. Combining retrieval and rejecting weak matches

Text-only search uses lexical and text-to-image signals. Image-only uses image-image similarity. Combined has all three. Each signal has its own numeric scale. We normalize score ranges using calibrated piecewise bounds, then apply mode-specific weights. For an illustrative normalized lexical .6, text-image .4 and image-image .8, the combined weighted score .25×.6 + .30×.4 + .45×.8 = .63. This is an example of arithmetic, not a probability of ownership. A missing modality cannot gain weight by silently reducing the denominator.

Reciprocal rank fusion (RRF) sums 1/(k+rank) for each ranked list. With k=60 a first and third place across two modalities gives 1/61 + 1/63 ≈ .03227. RRF can improve ranking when scores use incomparable scales, though a top-ranked irrelevant item can still receive an RRF score. Absolute rejection needs evidence gates.

The default API policy remains v4.14. The v4.16 pilot comparison explicitly chooses the frozen policy with weights 50/50 for text, 100% image for image, 25/30/45 for combined; thresholds .20, .50 and .30 respectively, with a raw image-similarity gate .625. Both policies are provisional. A no-match result returns exactly “No close match.” Up to three distinct eligible candidates are returned. The goal is to avoid overconfident suggestions where a missing item is absent. Read `hybrid.py`, `ranking.py` and notebooks 10 and 11.

## 6. Evaluation and quantitative honesty

Suppose 10 positive queries and four absent-item queries are evaluated. If nine positives retrieve the correct item, one returns a wrong item, two negatives are incorrectly accepted, and two negatives are correctly rejected, Top-1 (if all nine are first) is 9/10 and Top-3 is also 9/10. Precision is 9/(9+1+2)=75%, recall 9/10=90%, F1 = 2×precision×recall/(precision+recall)≈81.82%. No-match FPR = 2/4=50%, even though Top-3 is high. False rejection rate counts positive queries returning no candidate; it is 0/10 here, while one retrieval still failed. MRR@3 averages 1/rank for correct items found in the first three (0 for missing); nine rank-one results produce .90.

These are the actual corrected authored pilot counts. The separate real-image held-out group achieved 4/4 but represents only two objects and has no independent negative queries. A Wilson interval gives an approximate range for an error/accuracy proportion; 9/10 Top-3 has reported interval ~59.6–98.2%, while 2/4 FPR has ~15–85%. At this size conclusions have high uncertainty. Multiple views of one physical object are correlated observations. A date omission in the earlier holdout harness was corrected without modifying thresholds or answers; the corrected rerun is diagnostic evidence on an already viewed set. Future experiments require fresh hard negatives and an untouched test set. See [evaluation report](../ai/PHASE_4_16_AI_EVALUATION_AND_VISUALIZATION.md), notebook 12 and `evaluation_metrics.py`.

## 7. Database, privacy and safe APIs

Keeping precomputed vectors in PostgreSQL avoids re-encoding every candidate at each request. `EmbeddingModelVersion` describes a frozen artifact and preprocessing contract. `ItemEmbedding` references the approved image and version, with revision, preview token and input digest to detect old data. DB triggers check vector shape, finite values, expected dimensions, nonzero values and hold-aware deletion. A private image and a public sanitized derivative are separate files. If a listing is withdrawn, the old vector may still occupy storage, but current eligibility, revision, token and SHA-256 checks prevent retrieval until appropriate regeneration.

A session cookie identifies the current user, a CSRF token protects state-changing requests, and the server computes allowed source and destination views. Multipart query images are validated, stripped of hidden metadata and held in private temporary files. Process-safe leases prevent stale cleanup while reading; a request deadline discards late results but cannot stop native inference mid-call. A sweeper removes abandoned expired directories after a process crash. The current system uses one heavy inference slot per process with rate limits and immediate 429 overflow. No query/result history is stored.

A suggestion does not create a claim. The owner explicitly submits a claim. A staff reviewer with current custody assignment checks evidence, approves or rejects and may reserve an item. Handover completes through staff-confirmed recipient and acknowledgement. Competing claims, cross-organization access, duplicate approvals and audit consistency are controlled by existing PostgreSQL and Django transactions. The final review extended the real-model API integration test to exercise this chain.

## 8. CPU inference, caching and performance

Encoders are loaded once, lazily, from hash-verified local safetensors. PyTorch runs on CPU; a GPU might offer much parallel throughput but would add driver, package and memory requirements. On this two-core/four-thread laptop, two inference threads were best in the 4.17 experiment. The 4.17 pilot combined p95 was 492.19 ms across 20 requests and peak process RSS roughly 1 GiB. Cold model initialization was about seven seconds. Cold and warm timings must be separate.

A keyword cache stores gallery features rather than query text, and keeps at most eight indexes keyed by a fingerprint of the eligible corpus. Changes in descriptions, source or scope change the fingerprint. Immutable recipe/policy caches use file digests. Cache hits reduce repeated fitting cost; fresh database eligibility and actual photo digest checks remain active. Profiling breaks elapsed time into filtering, decoding, feature computation, similarity, revalidation and response steps. Phase 4.17 rejected dynamic INT8 even with quicker compute because it increased peak memory and modified vector similarity enough to threaten retrieval parity. Compare measurements before assuming an optimization improves quality or resource usage.

## 9. Interview questions and answers

| Question | Answer |
| --- | --- |
| What is multimodal retrieval? | Search using different types of input in a common retrieval system, such as language and photographs. |
| How is an embedding used? | Convert input into a numeric vector, compare it to compatible candidate vectors and rank by similarity. |
| Why use both TF-IDF and CLIP? | Lexical features capture specific words, CLIP captures visual/semantic similarity; they can complement each other. |
| Why use character n-grams? | They preserve partial overlap when spelling or inflection changes, including Manglish variation. |
| Why normalize vectors? | Unit vectors make dot product equal cosine, which focuses on direction instead of magnitude. |
| Did the project train CLIP? | It uses a pinned pretrained checkpoint and performs local inference and calibration of retrieval, without training CLIP weights. |
| Why do we need a negative test set? | To measure irrelevant results when the correct item is absent. |
| What is threshold calibration? | Choosing an acceptance rule with labeled calibration examples and then assessing it independently on held-out examples. |
| Why separate physical item groups? | Photos of the same object in multiple splits can leak item identity and inflate quality. |
| Why is 4/4 not conclusive? | Small sample and only two physical groups, no negatives; there is substantial uncertainty. |
| Why store a model version with vectors? | Vectors from different models, preprocessing recipes or revisions can be incompatible. |
| How is stale cache data handled? | Build the cache after live filtering, fingerprint inputs, verify revision and image bytes again before response. |
| Why separate AI and Django environments? | Main backend starts without loading heavy numerical/ML libraries, while the AI runtime can use pinned packages and notebooks. |
| How do you limit temporary image privacy risk? | Restrictive file modes, validation, no public serving, finally cleanup, leases and abandoned-file reconciliation. |
| What happens on concurrent searches? | A full process-local inference slot returns 429; rate-limiting also restricts account/IP usage. |
| Does a high cosine prove ownership? | No. Different backpacks can look almost identical. Staff verify real evidence and physical release separately. |
| Why review licenses? | Model weights, code and photographs can have different obligations for use and redistribution. |
| What does READY WITH LIMITATIONS mean? | An evidence-backed controlled prototype works; additional quality and operational gates remain before the blocked scopes can progress. |

## 10. Self-assessment

1. Calculate cosine for [1,2] and [2,1] by hand and NumPy. Explain why a zero-vector query is rejected.
2. Construct three synthetic gallery text labels, fit word/character TF-IDF on labels only, and transform a misspelled query.
3. For 20 negative searches with three bad returns, compute FPR; compare it to the 10% pilot target.
4. Explain what changes if a public item is unpublished between candidate scoring and result delivery.
5. Draft a new independent evaluation plan with five lookalike negatives for each chosen category, respecting physical-group isolation and permission.

Check the [final readiness report](../ai/PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) for the test results, limits and remaining backlog. Do the exercises on small synthetic fixtures in the existing local Jupyter kernel.
