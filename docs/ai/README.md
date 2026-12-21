# Phase 4 AI matching documentation

Phase 4.1 is the architecture checkpoint on `feature/ai-matching-engine`, based on Phase 3 merge `69281cd2b6b995b944372779eb40d4d52b6a6fcf`. Phase 3 passed 239 tests and was rated READY WITH LIMITATIONS. This is a design and research package for a constrained portfolio experiment. All AI performance figures remain targets or estimates until measured.

## Reading order and ownership of decisions

| Document | Authoritative content |
| --- | --- |
| [AI requirements](AI_REQUIREMENTS.md) | Approved scope, acceptance rules and open product decisions |
| [Architecture](AI_ARCHITECTURE.md) | Data flow, existing services, candidate filtering, interfaces and API proposal |
| [Model research](MODEL_RESEARCH.md) | Checkpoints, evidence, licenses and selection gates |
| [Multilingual strategy](MULTILINGUAL_STRATEGY.md) | Unicode, bilingual vocabulary, translation and transliteration |
| [Dataset design](DATASET_DESIGN.md) | Capture instructions, manifest schema, provenance and partitions |
| [Embedding design](EMBEDDING_DESIGN.md) | Logical schema, versioning, lifecycle and invalidation |
| [Matching and ranking](MATCHING_AND_RANKING.md) | TF-IDF, cosine, fusion, top three and rejection |
| [Evaluation](EVALUATION_STRATEGY.md) | Independent experiments, metrics, targets and reporting |
| [Privacy and security](PRIVACY_AND_SECURITY.md) | Input protection, access checks, temporary media and abuse handling |
| [Hardware and dependencies](HARDWARE_AND_DEPENDENCIES.md) | CPU budget, environment and installation plan |
| [Implementation plan](IMPLEMENTATION_PLAN.md) | Milestones 4.1–4.18 and completion gates |
| [Learning guide](../learning/PHASE_4_1_EXPLANATION.md) | Mathematical examples, interview preparation and exercise |

The [Phase 3 final summary](../PHASE_3_FINAL_SUMMARY.md) and [database design](../database/DATABASE_DESIGN.md) describe the implemented backend. The [Phase 3 AI readiness assessment](../AI_MATCHING_READINESS.md) is the historical starting point. This directory supersedes its provisional Phase 4 plans, while its measured Phase 3 evidence remains useful. The shared [current task](../CURRENT_TASK.md) identifies the next authorized milestone.

## Status vocabulary

**Approved** means a product-owner or existing Phase 3 decision. **Proposed** means an architecture recommendation for the specified later milestone. **Estimate** means unmeasured engineering planning. **Experiment-dependent** means measure on calibration data and record a decision before integration. **Deferred** means outside the current milestone or release. A document can contain all five.

Phase 4.2 has an initialized local workspace and preparation checker. [Follow the capture guide](PHASE_4_2_CAPTURE_GUIDE.md) before annotation. Actual staged photographs are pending. No model weights, packages, dataset assets, migrations or matching code were part of Phase 4.1.

## Documentation validation

Phase 4.1 checks covered relative links and heading anchors, consistent Markdown table columns, JSON examples, eight Mermaid diagram structures using static grammar checks (no rendering), all eight approved requirements and all 18 milestones, the gallery category total, Phase 3 model and service field compatibility, primary research source pages, whitespace and a staged-file sensitive data scan. The MobileCLIP weight metadata page was inspected via web search even though a separate HTTP HEAD check failed. No project dependencies were added. Backend tests and AI experiments were outside the documentation-only check, so the last measured backend result remains 239 tests from Phase 3 finalization.

## Phase 4.18 review

[Phase 4 final readiness review](PHASE_4_18_FINAL_AI_READINESS_REVIEW.md) and [handoff](PHASE_4_COMPLETION_SUMMARY.md) supersede the early milestone status. The pilot evaluation, CPU implementation, and API integration are complete with limitations; the full final evaluation and production are blocked. [Final learning guide](../learning/PHASE_4_FINAL_LEARNING_GUIDE.md).
