# Phase 4.4 — CPU environment and JupyterLab

## Setup and launch

From the repository root:

```bash
bash experiments/setup_ai.sh
bash experiments/start_jupyter.sh
```

Use the local terminal's authenticated URL, then select **Lost & Found Matchmaker AI** (kernel ID lost-found-matchmaker-ai). The default port is 8888 on 127.0.0.1. If occupied, set MATCHMAKER_JUPYTER_PORT to another free localhost port when launching. The server uses a fresh token at each launch. Keep the token and server logs private. Close the kernel from JupyterLab when finished and press Ctrl+C in the launch terminal, then confirm shutdown. The script limits server files to experiments/notebooks, with local config/runtime/data in ignored .jupyter-ai.

Install from [direct requirements](../../experiments/requirements-ai.in) and [hash-pinned wheel lock](../../experiments/requirements-ai.lock). The lock targets CPython 3.12 on Linux x86-64. A different platform requires a newly validated lock. Baseline package metadata is from the publishers on PyPI. Resolved wheel hashes are verified by pip. The separate .venv-ai environment does not inherit system or Django packages. CPU threads default to two for the Jupyter session.

```bash
OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv-ai/bin/python experiments/ai_smoke_test.py
```

The smoke command validates the kernel, executes the entire notebook in a temporary working directory and reports the results. Committed notebooks have cleared outputs. Keep any private execution results under ignored experiments/private_outputs. No dataset data is included in the notebook.

See the [learning guide](../learning/PHASE_4_4_EXPLANATION.md) and [hardware plan](HARDWARE_AND_DEPENDENCIES.md). Dataset v01 remains pilot-ready and final evaluation is false. All personal photo rights and privacy confirmations remain pending.

Jupyter's notebook root limits normal file browsing. A Python kernel can still access local files with the developer account's permissions, so only run trusted notebooks. Never share the local token or include private data in committed notebooks. Keep the server restricted to loopback.

## Package compatibility

The official PyPI metadata for the selected versions permits Python 3.12. NumPy 2.2.6 and SciPy 1.15.3 require Python 3.10+, scikit-learn 1.6.1, JupyterLab 4.4.7, ipykernel 6.30.1 and nbclient 0.10.2 require 3.9+, Matplotlib 3.10.6 requires 3.10+ and Pillow 13.0.0 requires 3.11+. The pip resolver selected 101 binary wheels (about 137.9 MB of compressed artifacts). Budget approximately 0.4–1 GiB for installed numerical and notebook packages and transient unpacking, pending actual disk measurement. The tested configuration uses CPU numerical routines and excludes neural frameworks and GPU packages.

Sources: [NumPy](https://pypi.org/project/numpy/2.2.6/), [SciPy](https://pypi.org/project/scipy/1.15.3/), [scikit-learn](https://pypi.org/project/scikit-learn/1.6.1/), [JupyterLab](https://pypi.org/project/jupyterlab/4.4.7/), [ipykernel](https://pypi.org/project/ipykernel/6.30.1/), [Matplotlib](https://pypi.org/project/matplotlib/3.10.6/), [Pillow](https://pypi.org/project/pillow/13.0.0/), [nbclient](https://pypi.org/project/nbclient/0.10.2/).

## Measured results (20 December 2026)

The host is Ubuntu 24.04, x86-64 Intel Core i5-7200U, two physical cores and four threads. Python 3.12.3. Other existing Docker applications and desktop processes remained running. The project development ports 55432, 8002 and 5174 were not listening during the initial check. Port 8888 was free. The installed 101-package lock excludes the bootstrap pip.

| Resource | Before | After validation |
| --- | ---: | ---: |
| Total RAM | 7,802 MiB | 7,802 MiB |
| Available RAM | 2,238 MiB | 2,227 MiB |
| Used swap | 2,368 MiB | 2,569 MiB |
| Free root disk (rounded) | 11 GB | 9.8 GB |
| Core virtual environment | 105 MiB | 105 MiB |
| AI virtual environment | Absent | 609 MiB |

Snapshots include unrelated processes and cache differences. They cannot isolate the memory cost of each package. Hash-verified install took 149.84 seconds, peak installer RSS 217,048 KiB, excluding the preceding resolution/download pass. The complete smoke command took 11.99 seconds and peak parent-process RSS 184,504 KiB. The notebook executed five code cells in 6.62 seconds. The notebook measures its own kernel peak RSS and synthetic dot-product time independently. No inference benchmark was attempted.

| Verification | Result |
| --- | --- |
| Python, wheel install and package consistency | Resolved all 101 pinned wheels; both AI and core pip check passed |
| Import, deterministic cosine/normalization and CPU package checks | Passed |
| Notebook execution and kernel | Five code cells passed; named project kernel verified |
| Live JupyterLab | Bound to 127.0.0.1:8888; unauthenticated kernelspec API 403, token-authenticated API 200; stopped verification server |
| Original dataset suite | 15 passed in core environment; repeated 15 passed in AI environment |
| Backend | 239 passed, zero failures or skips, disposable PostgreSQL 16.16 |
| Django check, migration consistency, fresh migrations | Passed |
| API health | HTTP 200 through Django test client with isolated migrated PostgreSQL; existing development servers were not running |
| Dataset preservation | Combined SHA-256 of file names and contents identical before and after; permissions, privacy and splits unchanged |

Phase 4.4 is complete. Phase 4.5 may begin with synthetic text examples after separate authorization. Phase 4.3 pilot status remains true and final evaluation remains false. The 48 photographs, 23 pilot items and 35 evaluation queries have pending personal-photo rights and visible privacy review. No new dataset validation or approvals were performed.
