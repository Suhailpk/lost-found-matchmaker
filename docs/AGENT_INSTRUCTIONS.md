# Shared AI Agent Instructions

This repository is developed collaboratively using **Google Antigravity** (`GEMINI.md`) and **OpenAI Codex** (`AGENTS.md`). Both agents must follow these rules without exception.

## Mandatory Pre-Work Checklist

1. **Read shared documentation before coding:**
   - `docs/PROJECT_CONTEXT.md`
   - `docs/ARCHITECTURE.md`
   - `docs/DEVELOPMENT_PROGRESS.md`
   - `docs/CURRENT_TASK.md`
   - `docs/DECISIONS.md`
   - `docs/KNOWN_ISSUES.md`
2. **Inspect Git status and existing implementation:**
   - Run `git status` and `git branch` before making changes.
   - Read the relevant existing files before editing.

## Engineering & Collaboration Rules

- **Respect completed work:** Do not overwrite, revert, or refactor completed modules without explicit user approval.
- **Avoid unnecessary code rewrites:** Make minimal, targeted changes aligned with the current task.
- **Avoid simultaneous conflicting edits:** Check `docs/CURRENT_TASK.md` and `git status` before starting work; do not work on the same files concurrently across agents.
- **Update development progress after every task:** Update `docs/DEVELOPMENT_PROGRESS.md` and `docs/CURRENT_TASK.md` at the end of every completed task.
- **Document technical decisions:** Record any architectural, dependency, port, or schema decision in `docs/DECISIONS.md`.
- **Record unfinished tasks and known issues:** Log blockers, deferred items, or environmental constraints in `docs/KNOWN_ISSUES.md`.
- **Run relevant tests before committing:** Never claim tests or builds passed unless actually executed after the final edit.
- **Never commit credentials or personal data:** Never commit `.env`, API keys, tokens, passwords, personal email addresses, private media, datasets, or model weights.
- **Do not touch unrelated projects or containers:** Do not stop, modify, or delete existing projects, Docker volumes, or containers (e.g., FUMUS or Job Agent).
