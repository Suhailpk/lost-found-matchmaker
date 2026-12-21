# Phase 4.7 Learning Guide — Multilingual TF-IDF Keyword Matching

## Why We Start with TF-IDF Before Neural Models

Imagine trying to find a *"black Nike backpack with a red zip"* inside a shelf of 300 lost-and-found records. Before running heavy AI vision-language models (like CLIP in Phase 4.8+), a fast lexical search gives us:

1. **Instant CPU speed:** Searching 300 items takes ~`6 ms` on an i5-7200U laptop without downloading large model weights.
2. **Exact brand/model precision:** Neural embeddings sometimes blur `"OnePlus Nord"` into `"wireless headphones"`, whereas TF-IDF scores rare exact words (`"oneplus"`, `"nord"`, `"25w"`, `"hermès"`) strongly.
3. **A measurable baseline:** Every later Phase 4 model must beat (or complement) this transparent keyword baseline on matched candidates.

---

## Core Concepts in Simple English

### 1. Bag of Words (BoW)
Think of pouring all words from a description into a bag and counting how many times each word appears:
- Document 1 (`"black bag"`): `{black: 1, bag: 1}`
- Document 2 (`"black bottle"`): `{black: 1, bottle: 1}`
- Document 3 (`"red bottle"`): `{red: 1, bottle: 1}`

**Limitation:** Raw counts treat common words like `"bag"` the same as rare words like `"hermès"`.

### 2. Term Frequency (TF)
$\text{TF}(t, d)$ is simply how many times term $t$ appears in document $d$. If `"bottle"` appears once in Document 2, $\text{TF}(\text{"bottle"}, D_2) = 1$.

### 3. Smoothed Inverse Document Frequency (IDF)
To give rare, distinguishing terms higher importance, scikit-learn uses **smoothed IDF** (where $N$ is the number of candidate documents and $\text{df}(t)$ is how many contain term $t$):

$$\text{idf}(t) = \ln\!\left(\frac{1 + N}{1 + \text{df}(t)}\right) + 1$$

Adding `1` inside both numerator and denominator ensures zero division never happens and avoids discarding a word just because it appeared in every document of a tiny candidate set.

### 4. Full TF-IDF Weight + L2 Normalization
Each term weight before normalization is:

$$w_{t,d} = \text{tf}(t, d) \cdot \text{idf}(t)$$

Then we divide each document vector $v_d$ by its Euclidean length $\|v_d\|_2 = \sqrt{\sum_t w_{t,d}^2}$ so short descriptions are not unfairly penalized compared to longer ones:

$$\hat{v}_d = \frac{v_d}{\|v_d\|_2}$$

### 5. Cosine Similarity
Because both the query vector $\hat{q}$ and document vector $\hat{d}$ already have length $1$, their cosine similarity is just their dot product:

$$\cos(\hat{q}, \hat{d}) = \hat{q} \cdot \hat{d} = \sum_i \hat{q}_i \hat{d}_i \in [0, 1]$$

---

## Hand-Worked 3-Document Example

Using the 3 documents above ($N = 3$, word unigrams only) and query `Q = "black bag"`:

1. **Document frequencies & smoothed IDF:**
   - `black`: $\text{df} = 2 \implies \text{idf} = \ln(4/3) + 1 \approx 1.287682$
   - `bag`: $\text{df} = 1 \implies \text{idf} = \ln(4/2) + 1 \approx 1.693147$
   - `bottle`: $\text{df} = 2 \implies \text{idf} = \ln(4/3) + 1 \approx 1.287682$
   - `red`: $\text{df} = 1 \implies \text{idf} = \ln(4/2) + 1 \approx 1.693147$

2. **Raw TF-IDF vectors:**
   - Vocabulary order: `[bag, black, bottle, red]`
   - $D_1$ (`"black bag"`): `[1.693147, 1.287682, 0, 0]`, $\|D_1\|_2 = \sqrt{1.693147^2 + 1.287682^2} \approx 2.127175$
   - $D_2$ (`"black bottle"`): `[0, 1.287682, 1.287682, 0]`, $\|D_2\|_2 \approx 1.821057$
   - $D_3$ (`"red bottle"`): `[0, 0, 1.287682, 1.693147]`
   - $Q$ (`"black bag"`): identical to $D_1$

3. **Cosine similarities:**
   - $\cos(Q, D_1) = 1.000000$ (exact match)
   - $\cos(Q, D_2) = \frac{1.287682 \times 1.287682}{2.127175 \times 1.821057} \approx 0.428027$
   - $\cos(Q, D_3) = 0.000000$ (no shared terms)

Both `experiments/test_keywords_ml.py` and `04_tfidf_keyword_matching.ipynb` verify this exact math against `fit_keywords()` and `score_keywords()` to `< 1e-9` precision!

---

## Word vs Character N-grams for Malayalam & Manglish

- **Word n-grams `(1, 2)`:** Uses our Unicode NFC, mark-preserving Phase 4.5 tokenizer. Keeps bigrams like `"red zip"` or `"നീല കുപ്പി"` intact, and avoids splitting accented brands like `"Hermès"`.
- **Character n-grams `(3, 5)`:** Slides 3–5 character windows across NFC-normalized text. When someone types `"wristwach"` (missing a `'t'`) or `"wildcrft"`, word TF-IDF gets `0.0`, while character TF-IDF matches `"wri"`, `"ris"`, `"ist"`, `"st"`, `"ach"` and rescues the item!
- **Combined `(0.5 * word + 0.5 * char)`:** Keeps character n-gram typo tolerance while reducing background noise (`mean negative max = 0.0869` vs `0.1165` for pure char on our synthetic test).
- **Bounded variant max-pooling:** Phase 4.5 returns up to `3` bilingual variants (`alternatives`) for Manglish queries like `"karutha bag"`. Instead of adding scores across variants (which would unfairly boost translated queries above `1.0`), `score_keywords()` takes the `np.max` across the 3 variant rows.

---

## Key Limitations to Remember

1. **No syntactic negation reasoning:** TF-IDF treats `"red zip, not a red bag"` as a bag of unigrams/bigrams. Both `"red"` and `"bag"` appear, so a bag that is red can still receive lexical overlap unless a semantic ranker or manual review separates them.
2. **Background char n-gram matches (`score > 0`):** On completely absent queries (`"canonical camera"`), character n-grams share tiny 3-character fragments (`"ca"`, spaces, suffixes), yielding small positive scores (~`0.08`–`0.12`). **Unthresholded cosine similarity is NOT calibrated confidence or ownership probability.** Calibrated thresholds come in Phase 4.14.
3. **Zero semantic synonyms:** Without vocabulary mappings or dense embeddings, `"rucksack"` and `"backpack"` have zero shared unigrams.

---

## Interview Questions & Practical Answers

**Q1: Why use scikit-learn's `norm='l2'` and `smooth_idf=True` in TF-IDF?**

`L2` normalization ensures longer product descriptions don't automatically outscore concise ones, turning cosine similarity into a unit dot product. `smooth_idf=True` adds `1` to both document counts (`N` and `df(t)`), preventing divide-by-zero errors and preventing terms present in all filtered candidates from collapsing to `0` IDF.

**Q2: Why pass `tokenizer=word_tokenizer_nfc, token_pattern=None, lowercase=False, strip_accents=None` into `TfidfVectorizer`?**

Scikit-learn's default `token_pattern=r'(?u)\b\w\w+\b'` treats Malayalam combining marks (`\u0d3e`, `\u0d4d`) and joiners (`ZWJ`/`ZWNJ`) poorly under `\w` word boundaries, and `strip_accents='unicode'` would destroy diacritics or split Malayalam/accented characters improperly. Plugging in our NFC mark-aware tokenizer keeps identical contracts between `text_preprocessing.py` and `keywords.py`.

**Q3: Why fit `TfidfVectorizer` strictly on the authorized candidate snapshot rather than globally on the entire database?**

Fitting on only eligible, reviewed public descriptions inside `CandidateSnapshot` guarantees zero private inventory leaks (no `ItemPrivateDetail`, no held/unpublished descriptions) and prevents evaluation queries or held-out items from influencing IDF weights. Whenever `corpus_fingerprint(snapshot)` changes (publication revision, category name, discovery date, or filters), `verify_index_freshness()` rejects stale indexes with `StaleKeywordIndexError`.

**Q4: Why did literal substring matching fail Manglish and NFD queries while TF-IDF + preprocessing succeeded?**

Raw literal substring matching requires exact contiguous character sequences, so NFD decomposed Malayalam fails `in` checks against NFC inventory, and Manglish (`"karutha bag"`) never appears verbatim in `"Black Nike backpack"` / `"കറുത്ത ബാഗ്"`. Normalized preprocessing + bilingual vocabulary variants + TF-IDF n-grams bridge Unicode differences, word reordering, and minor typos.

**Q5: How do you avoid score inflation when searching multiple translated variants of a Manglish query?**

We enforce at most 3 bounded alternatives in `preprocess_text()` and aggregate similarity using element-wise `np.max` across the variant rows (`cosine_similarity(q_variants, doc_matrix).max(axis=0)`), rather than summing or concatenating variants into one super-query.
