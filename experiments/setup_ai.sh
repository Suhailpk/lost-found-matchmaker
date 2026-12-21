#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
python3 -c 'import sys; assert sys.version_info[:2] == (3, 12), "Use Python 3.12"'
if [[ ! -d .venv-ai ]]; then
  python3 -m venv .venv-ai
fi
.venv-ai/bin/python -m pip install --only-binary=:all: --require-hashes --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r experiments/requirements-ai.lock
.venv-ai/bin/python -m pip check
.venv-ai/bin/python -m ipykernel install --prefix "$project_root/.venv-ai" --name lost-found-matchmaker-ai --display-name "Lost & Found Matchmaker AI"
