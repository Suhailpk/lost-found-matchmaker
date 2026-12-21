#!/usr/bin/env bash
set -euo pipefail
umask 077
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
test -x .venv-ai/bin/jupyter-lab || { echo "Run bash experiments/setup_ai.sh first."; exit 1; }
mkdir -p .jupyter-ai/{config,runtime,data}
export JUPYTER_CONFIG_DIR="$project_root/.jupyter-ai/config"
export JUPYTER_RUNTIME_DIR="$project_root/.jupyter-ai/runtime"
export JUPYTER_DATA_DIR="$project_root/.jupyter-ai/data"
export JUPYTER_TOKEN="$(.venv-ai/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
unset JUPYTER_TOKEN_FILE
export OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
exec .venv-ai/bin/jupyter-lab --ServerApp.ip=127.0.0.1 --ServerApp.port="${MATCHMAKER_JUPYTER_PORT:-8888}" --ServerApp.port_retries=0 --ServerApp.open_browser=False --ServerApp.allow_remote_access=False --ServerApp.root_dir="$project_root/experiments/notebooks"
