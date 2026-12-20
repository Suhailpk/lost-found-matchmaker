# Current task

**Phase 4.4 — CPU AI environment and JupyterLab setup completed on `feature/ai-matching-engine`.**

- [Setup, launch and verification report](ai/PHASE_4_4_ENVIRONMENT.md)
- [Phase 4.4 learning guide](learning/PHASE_4_4_EXPLANATION.md)
- [Environment notebook](../experiments/notebooks/01_ai_environment_smoke_test.ipynb)

Separate .venv-ai installed with 101 hash-pinned binary wheels. Named kernel Lost & Found Matchmaker AI is available. Five notebook code cells executed successfully, 15 dataset tests passed in each environment, 239 backend tests passed on disposable PostgreSQL 16.16, Django and API health checks passed. Jupyter verified on localhost:8888 with token authentication and stopped afterward.

**Dataset limitation:** Phase 4.3 is pilot-ready (48 source photos, 23 active pilot items, 35 queries). Final evaluation readiness remains false. The 24 personal photos still need owner rights and privacy confirmations. No dataset contents or partitions changed.

Next milestone is 4.5 — multilingual text preprocessing, pending authorization. Start with synthetic text while preserving the dataset confirmation gates. Model selection/download remains in 4.8.
