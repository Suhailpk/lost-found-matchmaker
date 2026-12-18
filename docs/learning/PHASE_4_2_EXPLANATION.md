# Phase 4.2 explained — Collecting an honest dataset

The matching engine will need a collection of items that could reasonably be found in a lost-and-found office. For this project, start with 30 real physical objects that you personally stage. An item ID represents one object. An image ID represents one photo of that object.

## Gallery versus query photo

A gallery photo represents the photograph approved for searching. A query photo represents the owner's existing view of that same object. If the query and gallery are the same file, a retrieval algorithm may succeed simply because it sees identical bytes. Photograph the object again from a new angle or under different lighting to test meaningful visual similarity.

For a black backpack with a red zip, capture the gallery from the front and query from the side. Include a similar black backpack with a blue zip as a different object. The model will then need to separate similar-looking objects.

With 30 objects and one gallery plus two query photos each, the preferred total is 30 × 3 = 90 photographs. The initial minimum is 60, with at least one independent query per item.

## Why track provenance?

A photo may belong to you, another creator or a licensed public collection. Record whether permission is approved and the rights basis before using it. Personally staged photos are the primary evidence. Keep generated or licensed public photos separate so their evaluation does not inflate the real-staged result.

## What is a checksum?

SHA-256 produces a fixed 64-character hexadecimal fingerprint of file bytes. Repeated identical bytes produce the same digest. The capture checker compares fingerprints to detect exact duplicates. Different fingerprints alone cannot prove two shots are independent, because even re-encoding the same image changes its fingerprint. Human review remains necessary.

## Why validate image decoding?

A filename ending in .jpg can still contain corrupt or unrelated bytes. Pillow opens and verifies the actual image, checks dimensions, decodes pixels and rejects unsupported content. Large dimensions can consume excessive memory even when the compressed file is small. The project uses the same preliminary size and format limits as Phase 3.

## What to remember in interviews

| Question | Answer |
| --- | --- |
| Why use similar-looking distractors? | Easy, clearly different items may overstate how well the search distinguishes subtle features. |
| Why track physical item groups? | Multiple photos of one item are related and must stay together in one evaluation partition. |
| What does a checksum guarantee? | Exact byte equality, not proof of uniqueness, legality or independent capture. |
| Why start with a small dataset? | It enables rapid manual review, reproducible experiments and low-cost debugging before expanding. |
| Why keep the dataset outside Git? | Photos, private records and answers need controlled storage and access. Git can retain deleted history. |

**Exercise:** Choose two similar objects and plan three photos of each. Identify a distinguishing visual detail, a possible privacy risk and the permission basis. Assign different physical item IDs and explain why the two query photos must come from separate captures.

Follow the [Phase 4.2 capture guide](../ai/PHASE_4_2_CAPTURE_GUIDE.md). The workspace and preliminary validation tools are ready, but real capture remains your next activity.
