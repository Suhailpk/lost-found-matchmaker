# Phase 4.4 — Learning the AI workspace

A virtual environment is a directory containing a Python interpreter entry point and its own installed packages. Django uses .venv and the experiments use .venv-ai, so adding a numerical library cannot replace the backend's dependencies. A requirements file lists direct dependencies, while the hash-pinned lock records the exact wheels selected for Python 3.12 on Linux x86-64.

JupyterLab is the local browser workspace used to edit and execute notebooks. A notebook combines explanatory Markdown with executable Python cells. A kernel is the process that executes them. Selecting **Lost & Found Matchmaker AI** makes the notebook use the isolated interpreter. Restart the kernel and run all cells in order to check reproducibility.

NumPy represents numbers as arrays and provides efficient vector and matrix operations. SciPy adds scientific operations, including linear algebra and sparse matrices. Scikit-learn provides machine learning and retrieval tools such as TF-IDF and cosine similarity. Matplotlib plots small experiments. Pillow supports image decoding.

The CPU runs the numerical operations on the laptop's general-purpose processor. A GPU can parallelize many matrix operations, but the current small experiments need only CPU libraries. Keep batches small and inspect memory before larger models.

A scalar has one value, a vector has one axis, and a matrix has two axes. For example, a=(3,4) and b=(4,3) have dot product 24 and each has magnitude 5. Cosine similarity is 24/(5×5)=0.96. Normalize by dividing by magnitude to obtain unit vectors. Real image and text embeddings will use many more dimensions. Similar vectors can suggest relevant objects, while humans verify ownership.

## Interview practice

| Question | Answer |
| --- | --- |
| Why isolate environments? | Each has a package set, which avoids dependency conflicts between the backend and experiments. |
| What is a Jupyter kernel? | A process executing notebook code using a chosen interpreter. |
| Why pin package hashes? | Installation verifies the exact wheel bytes and helps reproduce the environment. |
| What distinguishes NumPy and SciPy? | NumPy supplies arrays and core math; SciPy adds scientific algorithms and sparse operations. |
| What does L2 normalization do? | It divides a nonzero vector by its length. |
| What happens to cosine for a zero vector? | The denominator is zero, so cosine is undefined. |
| Why measure peak RSS? | Array size alone does not include the interpreter, libraries or temporary allocations. |

Run [the environment notebook](../../experiments/notebooks/01_ai_environment_smoke_test.ipynb) and compare the manual cosine result with the library. The samples are synthetic, and the real dataset remains outside this exercise.
