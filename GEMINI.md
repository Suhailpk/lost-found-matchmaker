# Google Antigravity Agent Instructions

This project (**Lost & Found Matchmaker**) is co-developed by **Google Antigravity** and **OpenAI Codex**.

## Required Reading & Rules

Before making any code, configuration, or documentation changes, read and follow:

- [Shared Agent Instructions](docs/AGENT_INSTRUCTIONS.md)
- [Project Context](docs/PROJECT_CONTEXT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Development Progress](docs/DEVELOPMENT_PROGRESS.md)
- [Current Task](docs/CURRENT_TASK.md)
- [Technical Decisions](docs/DECISIONS.md)
- [Known Issues](docs/KNOWN_ISSUES.md)

## Quick Reminders

- Inspect `git status` and existing files before editing.
- Use local development ports: Django `8002`, React/Vite `5174`, PostgreSQL `55432`.
- Keep changes scoped to `docs/CURRENT_TASK.md`, run relevant tests before committing, and update `docs/DEVELOPMENT_PROGRESS.md` afterward.
- Never commit `.env`, secrets, personal data, datasets, or model weights.
