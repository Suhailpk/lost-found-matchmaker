# AI matching requirements

## Approved product decisions

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| 1D | Independently evaluate TF-IDF, pretrained image-text retrieval, image-image retrieval and hybrid retrieval. | Same eligible inventory, independent queries, modality-appropriate denominators and comparative metrics. |
| 2C | Support English, Malayalam, Manglish and mixed-language text. | Per-language results with Unicode and spelling tests. Example queries include “Black backpack with a red zip”, “ചുവന്ന സിപ്പുള്ള കറുത്ത ബാഗ്”, and “Chuvanna zip ulla karutha bag”. |
| 3D | Personally captured staged photos are primary. AI-generated and properly licensed public photos may supplement. | Every asset has provenance and usage rights. Separate primary and supplementary metrics. |
| 4D | Start near 30 staged inventory photos, expanding to 100–300. | Versioned manifest and capacity measurements. Additional independent query photos are required. |
| 5C | Prefer local lightweight CPU inference. Optional Colab only for approved staged assets. | Hardware report and local baseline. Private data, evidence and production media stay local. No paid API or required cloud. |
| 6C | Provide text-to-image and image-to-image search. Plan combined text and image. | Independent input routes and experiments. Train no identity system. Temporary query images and vectors are private. |
| 7D | Support one or multiple eligible locations, flexible dates, unknown discovery dates and explicit expanded search. | Filter tests, effective scope confirmation and zero unauthorized exposures. |
| 8D | Learn every major algorithm through explanation, hand-worked example, notebook, evaluation, Django integration, tests and documentation. | Milestone-specific notebooks, tests, evidence and learning notes. |

## Functional requirements

- Use a live, reviewed public inventory projection. Owner saved-report searches require an active account, ownership, an open report and currently eligible selected locations. Public browsing remains a separate existing capability.
- Reuse publication and image approvals. A photo exception can yield a text-only candidate. Image-only search excludes unavailable image signals and text-image retrieval never manufactures a vector.
- Keep candidate retrieval and matching as read services. Return at most three distinct items after validation and calibration. If no eligible scored item passes its threshold, return exactly **No close match.**
- User explicitly initiates a claim through the existing claim service. Staff verify evidence and control reservation and handover. AI score has no authorization effect and is never represented as an ownership probability.
- Support explicit search expansion only with user-selected permitted locations/date changes. Preserve every publication, organization, ownership and location authorization guard.
- No saved query images, embeddings or result history by default. Existing lost reports and their owner images are separate, explicitly authorized business records. V2 history, if approved, has its own retention and access policy.

## Quality requirements

Preliminary experimental goals are top-1 at least 70%, top-3 at least 85%, no-match false-positive rate at most 10%, warm response at most 3 seconds, and zero unauthorized result exposure. The last is a mandatory integrity requirement. All percentage goals remain provisional on a small dataset. [Metric definitions and split](EVALUATION_STRATEGY.md)

Use exact checkpoint identity, reproducible preprocessing, manifest and ranker versions. Report uncertainty and actual counts, no fabricated measurements. Keep the core backend usable without AI dependencies. Never hide service failures behind an apparently successful no-match result.

## Decisions requiring experiments or owner review

| Decision | When and why |
| --- | --- |
| Final checkpoint, compatible dependency versions and exact artifact revision | 4.4/4.8 after license, CPU and language tests |
| Translation and transliteration strategy | 4.5/4.8 after checking semantic preservation and resources |
| Default search dates, unknown-date preference | 4.6. Proposed explicit inclusion control in [architecture](AI_ARCHITECTURE.md#candidate-selection). |
| Vocabulary boundaries, duplicate handling, fusion and thresholds | 4.7/4.13/4.14 using calibration queries |
| Dataset licenses, consent and optional Colab transfer | 4.2/4.3 before use, with further explicit approval for transfer |
| Operational request limits, privacy-safe telemetry, cleanup deadline and hold treatment for derived records | Before 4.15, with KI-013 tracked. |
| Whether combined search ships alongside independent modes | 4.13/4.18 based on results, resource use and owner acceptance |

## Release scope

Phase 4.1 completes requirements and experiment plans. Phase 4.2 starts staged capture when authorized. The later V1 MVP still requires matching and evaluation. Fine-tuning on user records, automated ownership decisions, biometric identification, persistent match history, external vector services, notifications, payouts and production deployment remain outside this phase.
