# Current task

**Phase 4.10 — Embedding database integration completed on `feature/ai-matching-engine`.**

- [Phase 4.10 technical report](ai/PHASE_4_10_EMBEDDING_DATABASE_INTEGRATION.md)
- [Phase 4.10 learning guide](learning/PHASE_4_10_EXPLANATION.md)
- [Logical embedding design](ai/EMBEDDING_DESIGN.md)
- [AI architecture](ai/AI_ARCHITECTURE.md)
- [Notebook](../experiments/notebooks/07_embedding_database_integration.ipynb)

Implemented owner-approved `EmbeddingModelVersion` and `ItemEmbedding` models (`backend/matching/models.py`, `21` total project models, `30` PostgreSQL public tables), reversible PostgreSQL 16 migrations and SQL/PLpgSQL integrity triggers (`matching/0001`–`0003`), lock-free two-phase inference persistence and reconciliation (`backend/matching/embeddings.py`), hold-aware image purge coordination (`backend/inventory/image_services.py`), and the idempotent CLI (`backend/matching/management/commands/refresh_embeddings.py`).

All migration, constraint, concurrency race, retention/hold, privacy, and regression checks passed first on disposable PostgreSQL 16 (`55444`) — **`320/320` tests passing** (`276` Django PostgreSQL 16 backend tests incl. `7` new `test_embeddings_db.py` tests + `29` AI/ML tests + `15` dataset tests), plus migration reversal/preservation and real OpenCLIP CLI E2E + scale benchmarks (`30`, `100`, `300` dense 512-D vectors at `4,116 B` mean PG column size). After pre-migration `pg_dump` backup (`backups/pre_phase_4_10_20261220_185832.sql`), applied migrations and registered `clip-vit-b32-laion2b-fp32` cleanly on verified local dev PostgreSQL (`55432`, `matchmaker`), keeping core `.venv` (`105M`) free of PyTorch/Transformers and executing `07_embedding_database_integration.ipynb` strictly on disposable PG16 (`55444`; outputs cleared in Git).

**Dataset status:** `dataset/v01` remains pilot-ready (`ready_for_final_evaluation = false` pending `24` owner personal-photo confirmations); no similarity search APIs, hybrid scoring, or `pgvector` added.

Next milestone is **4.11 — Pretrained matching and similarity retrieval**, awaiting start.
