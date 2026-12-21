# Phase 4.1 explained — From Django to visual retrieval

Imagine you lost a black backpack with a red zipper at a station. The catalog has six backpacks, including a very similar black one with a blue zipper. The system should help you find a few likely candidates. A staff member must still check the owner's private evidence.

## Information retrieval and multimodal AI

Information retrieval means finding relevant records from a collection when someone asks a question or supplies a search input. A database filter can narrow records to a location and date. A retrieval algorithm ranks the remaining records by relevance. Multimodal AI uses more than one kind of input, such as written text and images.

```mermaid
flowchart LR
    A["Words about a bag"] --> B["Text encoder"]
    C["Photo of the bag"] --> D["Image encoder"]
    B --> E["Comparable vectors"]
    D --> E
    E --> F["Rank eligible items"]
    F --> G["User requests ownership claim"]
    G --> H["Staff verifies evidence"]
```

A vector is an ordered collection of numbers, such as [0.6, 0.8]. An embedding is a vector that represents useful features learned from data or derived from a representation. An image starts as a grid of pixel values. A vision model converts those pixels to a shorter sequence of numbers that can reflect color, shape, texture or semantic information. A text model converts tokens and their context into a numerical representation. Individual coordinates in learned embeddings usually lack a simple human label.

A CLIP-style model learns a paired space by training on image-caption examples. The training encourages a photo and related caption to have more similar representations, while discouraging mismatched pairs. Once pretrained, you can reuse the encoder for a new search task. With aligned image/text vectors, compare the query “black backpack” to each approved catalog photo. A text and image model from unrelated checkpoints can produce equally long arrays without compatible meaning.

**Training** changes learned parameters using data and an optimization objective. **Inference** uses frozen parameters to process an input. This project's initial stage uses pretrained inference and precomputes gallery embeddings. No new model training is necessary to test the approach. CPU inference uses the laptop's general processor. GPUs can perform many matrix calculations in parallel, often helping larger batches. Measure actual memory and time because hardware and software matter.

## A small TF-IDF exercise

TF measures how frequently a word appears in one document. IDF increases the importance of words appearing in fewer documents. Suppose a catalog has the text labels “black bag”, “blue bag”, “black bottle”. With smoothed idf = ln((N+1)/(df+1))+1, bag occurs in two of three labels giving 1.288 and bottle occurs in one giving 1.693. Each document's word counts are multiplied by IDF and then normalized. A term unique to a small set can help discriminate.

Word n-grams join adjacent words such as “red zip”. Character n-grams use small character sequences and can find partial spelling overlaps such as backpack/backpak. Malayalam text requires preserving vowel marks and combining characters, and NFC makes equivalent Unicode spellings comparable. Manglish spellings may vary a lot, so reviewed mappings and transliteration help bridge scripts. Character n-grams cannot magically translate different scripts.

## Cosine similarity and hybrid matching

Take hypothetical normalized features for a query q = (1,0), image A = (0.8,0.6), and image B = (0,1). The cosine of q and A is 0.8 and q and B is 0. Both candidates have length one, so cosine equals dot product. A ranks ahead of B. Real CLIP vectors have hundreds of coordinates, but the arithmetic is the same. A zero vector has no direction and cannot supply meaningful cosine.

Hybrid retrieval combines approaches. Keyword matching can notice a specific color word, while image similarity can capture shape or visual context. Imagine calibrated scores 0.8 and 0.6. Equal weighting gives 0.7 in this example. In the real experiment, the score transformations, weights and threshold are chosen using calibration queries. Learn how to measure them before changing the system.

A threshold decides whether a candidate is close enough. If the chosen mode has no qualifying item, return No close match. This avoids pretending the nearest catalog item is necessarily relevant. The system returns up to three eligible distinct items. A score is similarity within a model and ranker recipe. Ownership still depends on the existing human claim workflow.

## Ground truth and evaluation

Ground truth is an independently recorded answer. If a staged black bag is item B, write its ID in a private answer file. Keep the evaluation query separate from gallery labels and photographs. Data leakage means knowledge of final test answers affects training, calibration or design choices. Reusing the exact gallery photo as its query gives an artificially easy problem, as does copying catalog descriptions verbatim.

```mermaid
flowchart TD
    A["Group by physical item"] --> B["Calibration queries"]
    A --> C["Held-out queries"]
    B --> D["Choose preprocessing, model and threshold"]
    D --> E["Freeze settings"]
    C --> F["Evaluate once with frozen settings"]
    E --> F
    F --> G["Report counts, latency and failures"]
```

Top-K asks whether the correct item appears among the first K returned results. For five positive queries, if three place the correct item first and four include it in the first three, Top-1 is 3/5 = 60% and Top-3 is 4/5 = 80%. If ten absent-item queries produce two nonempty results, no-match false-positive rate is 2/10 = 20%. If one of five eligible positives returns no result, false rejection is 1/5 = 20%. These numbers are hypothetical examples. A small dataset has limited statistical precision, so always report counts.

## Common mistakes

- Reusing the same image as gallery and query, or letting held-out labels guide threshold choices.
- Treating NFC as translation, or removing all non-Latin text and marks.
- Comparing embeddings from unrelated model versions because they have equal lengths.
- Combining raw TF-IDF and CLIP scores without calibration.
- Forcing three results for an absent item or counting duplicate photos as independent items.
- Loading a large model for each request and storing private user query photos for later experiments.
- Assuming a successful model-card benchmark measures laptop performance or Malayalam retrieval.
- Returning a revoked listing because an old embedding still exists.

## Interview practice

| Question | Short answer |
| --- | --- |
| What is information retrieval? | Find and rank relevant records for a query using filters and scoring. |
| What is an embedding? | A vector representation useful for comparing inputs. |
| How does TF-IDF work? | Multiply term frequency by inverse document frequency and normalize, giving more selective terms higher weight. |
| Why use cosine? | It measures directional agreement and is insensitive to vector magnitude. |
| What is contrastive learning? | Learn representations that bring related pairs closer and separate mismatched pairs. |
| How can text match an image? | A paired training procedure aligns text and image encoders in a common space. |
| What is zero-shot inference? | Apply a pretrained model to a new task or category without task-specific training. |
| Why precompute gallery embeddings? | Encode unchanged inventory once and compute only query-specific vectors at search time. |
| Why use hybrid matching? | Distinct lexical and visual signals can complement one another when calibrated. |
| Why separate calibration and holdout? | Calibration chooses settings; holdout measures how well those fixed choices generalize to unseen query groups. |
| How do you handle no match? | Calibrate a rejection threshold with genuine positives and negative queries, then report empty results when no item qualifies. |
| What is an unauthorized exposure? | Any returned item or preview outside the current allowed scope; target zero. |
| Why track a model version and publication revision? | A vector depends on weights and input. Changing either may make a cached feature stale. |
| Why can AI not approve ownership? | Similar-looking objects are common, and retrieval cannot establish an individual's right to receive physical property. |

## Self-assessment

1. Compute cosine for (0.6,0.8) and (1,0). Which candidate ranks higher than (0,1)?
2. Two of 20 absent queries return a candidate. Nine of 12 eligible positive queries retrieve the correct item in the top three. Calculate both percentages.
3. An item has two approved images and a third revoked image. How many distinct result slots can the item occupy and which image features can be scored?
4. A Malayalam query includes an English brand, “not blue” and a Malayalam color. Explain which preprocessing signals to keep and why.
5. List the steps you would take if the laptop runs out of RAM during a model experiment.

Answers: 1) 0.6 for (1,0), while cosine with (0,1) is 0.8, so the latter ranks higher. 2) FPR 10%, Top-3 75%. 3) At most one slot, score only the two currently eligible images. 4) Keep original brand and negation/attribute association and preserve Malayalam marks with NFC, compare a local translation or controlled expansion. 5) Stop the experiment, measure available RAM, reduce batch/process/model footprint, choose another permitted checkpoint or approved staged Colab experiment, and record results.

Next, collect staged images according to the [dataset design](../ai/DATASET_DESIGN.md). Read the [roadmap](../ai/IMPLEMENTATION_PLAN.md) and [evaluation plan](../ai/EVALUATION_STRATEGY.md) to understand the order. All examples here are illustrative.
