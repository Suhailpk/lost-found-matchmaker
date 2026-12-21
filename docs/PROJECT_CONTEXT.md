# Project Context — Lost & Found Matchmaker

## Overview

**Lost & Found Matchmaker** is an AI-powered lost and found platform supporting **English and Malayalam** search, **multimodal image-text matching**, **ownership verification**, and **item recovery**.

## Confirmed Technology Stack

- **Frontend:** React + Vite + TypeScript, Tailwind CSS, shadcn/ui, Motion
- **Backend:** Django + Django REST Framework (modular monolithic architecture)
- **Authentication:** Django Session Authentication
- **Database:** PostgreSQL 16 (via Docker Compose)
- **AI/ML (Phase 4, isolated CPU environment):** Scikit-learn, CPU PyTorch, pretrained CLIP
- **Version Control & Collaboration:** Git (`main` / `develop`), GitHub, co-developed with Google Antigravity and OpenAI Codex

## Development Environment

- **OS:** Ubuntu 24.04.5 LTS
- **Python:** 3.12.3 (local `.venv`)
- **Node.js / npm:** v20.20.2 / 10.8.2
- **Docker / Compose:** Docker 29.1.3, Docker Compose v2.40.3
- **Hardware constraints:** 8 GB RAM (keep local services lightweight; use the pinned CPU model in the isolated AI runtime)
- **Current Stage:** Phase 4 finalized (`374/374` pre-merge tests, controlled local API MVP READY WITH LIMITATIONS, full evaluation & production BLOCKED); transitioning via `develop` toward [Phase 5 frontend handoff](frontend/PHASE_5_HANDOFF.md).

## Local Port Assignments

| Service | Port | Notes |
| :--- | :--- | :--- |
| Django API | `8002` | `8000` is occupied by an existing project |
| React / Vite UI | `5174` | `5173` is occupied by an existing project |
| PostgreSQL 16 | `55432` | Docker Compose `db` service |
| Redis (future) | `6381` (recommended) | `6380` is currently occupied by `fumus_redis` |
