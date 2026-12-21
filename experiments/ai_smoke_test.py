"""Run deterministic CPU checks and execute the teaching notebook without changing it."""
import importlib.metadata
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

import nbformat
from nbclient import NotebookClient
from jupyter_client.kernelspec import KernelSpecManager
import numpy as np
import scipy.linalg
from sklearn.metrics.pairwise import cosine_similarity
import matplotlib
import PIL
import ipykernel
import jupyterlab

ROOT = Path(__file__).resolve().parents[1]
KERNEL = "lost-found-matchmaker-ai"


def main():
    assert Path(sys.prefix).resolve() == (ROOT / ".venv-ai").resolve()
    for package in ("numpy", "scipy", "scikit-learn", "matplotlib", "Pillow", "ipykernel", "jupyterlab", "nbclient"):
        print(f"{package}=={importlib.metadata.version(package)}")
    names = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
    assert not any(n.startswith(("torch", "tensorflow", "transformers", "sentence-transformers", "nvidia-", "cuda", "cupy")) for n in names)
    left, right = np.array([3.0, 4.0]), np.array([4.0, 3.0])
    assert np.dot(left, right) == 24
    assert scipy.linalg.norm(left) == 5
    np.testing.assert_allclose(cosine_similarity([left], [right]), [[0.96]])
    np.testing.assert_allclose(np.linalg.norm(left / np.linalg.norm(left)), 1)
    spec = KernelSpecManager().get_kernel_spec(KERNEL)
    assert Path(spec.argv[0]).absolute() == (ROOT / ".venv-ai/bin/python").absolute()
    assert spec.display_name == "Lost & Found Matchmaker AI"
    notebook = nbformat.read(ROOT / "experiments/notebooks/01_ai_environment_smoke_test.ipynb", as_version=4)
    nbformat.validate(notebook)
    started = time.perf_counter()
    with TemporaryDirectory(prefix="matchmaker-ai-smoke-") as workdir:
        NotebookClient(notebook, timeout=90, kernel_name=KERNEL, resources={"metadata": {"path": workdir}}).execute()
    cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
    assert all(cell.execution_count is not None for cell in cells)
    print(f"Executed {len(cells)} code cells successfully in {time.perf_counter()-started:.2f}s")
    print("CPU imports, dependency exclusions, numeric assertions and kernel verified.")


if __name__ == "__main__":
    main()
