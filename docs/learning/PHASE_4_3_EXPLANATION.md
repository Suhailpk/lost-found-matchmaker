# Phase 4.3 Learning Guide — Dataset Annotation, Sanitization & Validation

## Core Concepts in Simple English

### 1. Dataset Annotation
Annotation means attaching structured, truthful descriptions and labels to raw photos so software can search and evaluate them. In Lost & Found Matchmaker, each item gets colour, shape, material, brand (only when clearly visible), and **English + Malayalam** descriptions. We never invent details that are not visible in the photo.

### 2. Ground Truth (and Why We Separate It)
**Ground truth** is the answer key (`answers.csv`) that says which item ID a test query should match (or whether it should return *no match*). Keeping `private_ground_truth/` separate from `items.csv` ensures our search index cannot accidentally cheat by reading the test answers.

### 3. Image Preprocessing & Sanitization
Raw phone and web photos often contain hidden **EXIF metadata** (camera model, timestamps, GPS coordinates) and rotation flags. Our preprocessing (`experiments/preprocess_images.py`):
- Applies EXIF orientation so sideways/upside-down metadata is baked into upright pixels.
- Converts images to clean RGB without alpha artifacts and strips all EXIF/ICC/XMP metadata.
- Preserves aspect ratio (capping at `1600 px` longest side instead of squishing everything to `224×224`, because different AI models expect different input sizes later in Phase 4.8).

### 4. Data Quality & Quarantine
Automated downloads can bring in portraits, watermarks, museum artifacts, or near-duplicate frames. Visually auditing every image caught `7` problematic external files (`ext-0003` near-duplicate of `ext-0002`, `ext-0004` travel flatlay with a passport cover, `ext-0005` bottle sculpture, `ext-0006` face drinking from a bottle, `ext-0015` URL watermark, `ext-0018` human portrait, `ext-0022` archaeological ring). Quarantining them keeps the pilot dataset clean without deleting originals.

### 5. Calibration vs. Held-Out Evaluation
- **Calibration split (`calibration`, 14 items / 21 queries):** Used to tune thresholds, fusion weights, and keyword vs. neural settings.
- **Held-out split (`heldout`, 9 items / 14 queries):** Untouched final test set used only after settings are frozen, so we get an honest measure of real-world performance.

### 6. Data Leakage
**Data leakage** happens when information from the test set sneaks into training/tuning or when the *same* photo (or another photo of the same object) appears in both splits:
- **Item-group leakage:** Putting `gallery_01` in `calibration` and `query_01` of the same wallet in `heldout` — prevented by splitting at the `item_id` level.
- **Gallery-as-query leakage:** Using the exact indexed gallery image as an image query gives a fake 100% match. Our validator rejects matching SHA-256 checksums and blocks single-view external images from being used as image queries.

### 7. Positive & Negative Examples
- **Positive examples:** Queries whose target item exists in the catalog and matches location/date filters (e.g., English, Malayalam, Manglish, mixed-language, typos, and independent query photos).
- **Negative examples:** Queries that *must* return no match (completely absent items like a MacBook Air, wrong colour like a yellow wallet, wrong location, or out-of-range dates). Measuring false positives on negatives prevents the matcher from hallucinating bad matches.

### 8. Limitations of Small Pilot Datasets
With `23` items and `35` queries, a single missed query changes percentage accuracy by `~3–7%`. Small pilot datasets are great for debugging pipelines, catching Unicode/filter bugs, and comparing obvious failures, but they cannot prove production accuracy at 10,000+ items.

---

## Practical Example: Why Malayalam NFC Matters

In Unicode, Malayalam vowel signs like `കോ` can be stored either as a single composed sequence (**NFC**) or decomposed (**NFD**). If an item description uses NFC and a query uses NFD, exact string matching fails even though both look identical on screen! `dataset_pipeline.py validate` enforces NFC normalization on every Malayalam description and query.

---

## Interview Questions & Answers

1. **Q: Why shouldn't you resize all dataset images to `224×224` during dataset preparation?**  
   **A:** Different pretrained encoders use different resolutions and aspect-ratio crops (e.g., 224, 336, 384, or rectangular aspect ratios). Permanently downsampling and squishing images destroys detail and distorts shapes before model selection. Keep clean aspect-preserved derivatives and apply model-specific transforms at inference/training time.

2. **Q: How do you prevent data leakage in an image retrieval dataset?**  
   **A:** Group all images and queries of the same physical object (`item_id`) into a single partition (`calibration` or `heldout`), never use the indexed gallery photo as a query photo, verify SHA-256 and perceptual hashes (`dhash`) across splits, and keep ground-truth answers isolated from the searchable index.

3. **Q: Why can't single-view external web images be used for image-to-image evaluation?**  
   **A:** Without a genuinely independent second photograph of the exact same physical object, you would either test the image against itself (trivial 100% match) or use artificial crops/rotations (which fail to test real-world lighting, background, and viewpoint changes). Single-view external images are still valuable for text-to-image evaluation and as gallery distractors.
