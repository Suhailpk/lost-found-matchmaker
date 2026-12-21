# AI matching readiness

Historical Phase 3 assessment. See the [Phase 4.1 AI documentation](ai/README.md) for the subsequent approved requirements, research and proposed experiments.

This is a design assessment. No model, translation service, vector table, worker, dependency or search endpoint was added. Matching may suggest candidates only. It can never verify identity, reserve an item, approve ownership or release property.

## Inputs that exist

| Input | Where to obtain it | Boundary |
| --- | --- | --- |
| Item identity and eligibility | `inventory.authorization.public_found_items()`, FoundItem.public_id | Recheck listed state, active opt-in tenant, active site, category and published review at retrieval and response time. |
| Safe text and category | PublicationReview.description_en / description_ml, Category public UUID and names | Never index raw intake text, private detail, evidence or original reports as catalog content. |
| Public image | `inventory.image_access.public_images()`, ItemImage.public_id and preview_token, PublicationReview.revision | Use the approved sanitized derivative only. A sensitive exception can leave a valid text-only candidate. |
| Time and place | Optional FoundItem.found_on, custody_location, organization, LostReport.lost_from / lost_until and eligible selected locations | Filter internally on eligible custody sites. Discovery dates can be unknown. Avoid treating receipt as discovery. Never return precise discovery details. |
| Private query | `own_lost_reports(actor)`, bilingual descriptions and LostReportLocation | Require the active owner, open report and currently eligible links for saved-report searches. Selection conveys no staff access. |
| Lifecycle | Publication request, approval, rejection, exception, published, unpublished and republished audit events, claim approval and recovery | Audit is history, not a durable delivery queue. Reservation invalidates the review. Catalog, site or category changes can hide a row without an item withdrawal event. |

## Proposed experiment

1. Build a TF-IDF keyword baseline over reviewed text. Normalize comparisons to NFC on both sides while preserving original text. Keep Malayalam and mixed-language input and compare original retrieval with a separately evaluated Malayalam-to-English translation step. Send no private text or media to an external service without approval.
2. The [12,000-item benchmark](PHASE_3_11_OPERATIONAL_DATA_CONTROLS.md#measured-query-plans-and-bilingual-search) found 0 raw versus 372 normalized matches for composed കോട്ട against decomposed storage. Raw and normalized medians were 18.587 and 23.970 ms. Normalization helped equivalent encodings. It did not find the red-zip paraphrase. Measure normalization at ingestion or index time against per-query scanning. Repeat on reviewed text because the benchmark predates publication.
3. Evaluate one compact pretrained CLIP image-text checkpoint on CPU against the keyword baseline. Before choosing, record license, download size, peak resident memory, cold startup, warm latency, preprocessing and language behavior. With about 8 GB RAM, start with a single process, small batches and precomputed candidate features. Avoid loading a model per request or adding a vector service for 30 photos.
4. A future EmbeddingModelVersion should pin the artifact digest, preprocessing, dimensions and recipe. ItemEmbedding should reference image, version and derivative digest. Invalidate on image replacement, token rotation, revocation, withdrawal or changed review. Associate ranking inputs with the review revision. Recheck eligibility before returning an identifier or preview. Reconcile stale rows even if an event was missed. Honor holds and source deletion across derived records.
5. Apply organization, selected custody and date filters before ranking. Compare keyword-only, image-only and combined scores on the same pool. Deduplicate photos by item and return **at most three distinct items** above a calibrated threshold. Return an explicit no-close-match outcome when none qualify. A result never exposes internal scores as proof of ownership.

## Evaluation protocol for about 30 staged photos

Use consented synthetic scenes with similar bags, colors and distractors. Keep a private answer key of item IDs. Ask someone who did not write the listing to describe each target independently in English, Malayalam and mixed phrasing. Include NFC/NFD pairs, missing dates, no-photo exceptions, out-of-scope inventory and absent items. Separate calibration and held-out items, keeping all near-duplicates of one item together. Freeze version, filters and threshold before scoring held-out queries.

- **Top-3 retrieval accuracy** = eligible positive queries whose correct item is returned among the first three divided by all eligible positive queries. A threshold rejection of a real eligible match counts as a miss.
- **No-match false-positive rate** = absent or ineligible queries that return any candidate divided by all absent or ineligible queries. Report separate privacy failures for any ineligible item returned, regardless of score.
- Publish raw counts by language, query type and model version alongside percentages, latency and peak memory. Small samples are exploratory. No accuracy, threshold, CPU feasibility or latency has been established yet.

Product decisions still needed include acceptable miss and false-positive rates, treatment of unknown dates, translation privacy, dataset approval and compute budget. Keep temporary search-image deletion and hold-aware derived-data retention in scope for future design.
