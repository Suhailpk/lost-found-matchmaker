# Phase 4.9 Learning Guide — Image Preprocessing and Embedding Generation

## Why Image Preprocessing Matters Before Neural Inference

A photograph uploaded by a finder or a lost-item owner arrives as raw JPEG or PNG bytes (`width x height`, arbitrary rotation via phone EXIF headers, grayscale or RGBA transparency, and camera/GPS metadata). A Vision Transformer like **`laion/CLIP-ViT-B-32-laion2B-s34B-b79K`** cannot read raw file bytes—it requires an exact, fixed mathematical input tensor: shape `(batch_size, 3, 224, 224)`, `float32`, RGB order, normalized with the exact `(mean, std)` constants used when the model was trained.

Even a small drift—skipping EXIF rotation, swapping `(R, G, B)` channels, flattening transparent logos onto black instead of white, or normalizing twice—silently shifts every vector and degrades cosine similarity across the entire catalog.

---

## Core Concepts in Simple English

### 1. Pixels, RGB Channels & Grayscale / Alpha Modes
- Every color digital image stores pixels as three intensity channels: **Red, Green, Blue (`RGB`)**, each an integer `uint8` in `[0, 255]`.
- **Grayscale (`L`):** 1 channel of brightness (`[v]` becomes `[v, v, v]` in RGB).
- **Alpha Transparency (`RGBA` / `LA`):** Adds a fourth opacity channel `A` (`0` = transparent, `255` = opaque). To convert cleanly without random memory artifacts, transparent pixels are composited onto a solid white `(255, 255, 255)` background—matching Phase 3's `sanitized_preview()` policy.

### 2. Image Tensors (`H x W x C` vs `C x H x W`)
- Pillow and NumPy represent images naturally as **`(Height, Width, Channels)`** (`HWC`).
- PyTorch neural networks expect channels first: **`(Batch, Channels, Height, Width)`** (`NCHW`), i.e. `(1, 3, 224, 224)` for one image.

### 3. Aspect-Ratio-Preserving Resizing & Center Cropping
Stretching a tall phone screenshot directly into a `224 x 224` square distorts shapes (making round watches look oval). Instead, our pinned CLIP recipe:
1. Resizes cleanly using **bicubic** interpolation so the **shorter side equals `224`**, scaling the longer side proportionally (`int(224 * long / short)`).
2. Takes a **`224 x 224` center crop** (`left = (new_w - 224) // 2`, `top = (new_h - 224) // 2`).

### 4. Pixel Rescaling & Channel Mean/Std Normalization
After resizing and cropping to `224 x 224`:
1. Rescale uint8 `[0, 255]` into `[0.0, 1.0]`: $x_{\text{scaled}} = x / 255.0$.
2. Standardize each color channel `c` using OpenCLIP's pinned ImageNet/WIT statistics:
   $$x_{\text{norm}, c} = \frac{x_{\text{scaled}, c} - \mu_c}{\sigma_c}$$
   where $\mu = [0.48145466, 0.4578275, 0.40821073]$ and $\sigma = [0.26862954, 0.26130258, 0.27577711]$.

### 5. Vision Transformer (ViT-B/32) Patches & Feature Extraction
ViT-B/32 splits the `(3, 224, 224)` tensor into a $7 \times 7$ grid of **`49` non-overlapping `32 x 32` RGB patches**. Each patch ($32 \times 32 \times 3 = 3,072$ values) is linearly embedded into a 768-D token vector, concatenated with a `[CLS]` summary token, passed through 12 self-attention layers, and projected via a linear matrix into the final **512-D shared embedding space**.

### 6. Image Embeddings, Text Embeddings & Shared Spaces (Why Hidden States Differ)
Inside `CLIPModel`:
- **Raw pixels (`(3, 224, 224)`):** Color intensities only.
- **Hidden states (`768`-D vision / `512`-D text):** Internal tower representations before cross-modal alignment. Vision and text hidden states live in incompatible spaces!
- **Projected embeddings (`512`-D):** Outputs of `model.get_image_features()` and `model.get_text_features()`, projected into the **same 512-D shared geometric space**.
- **Unit-normalized embeddings (`||v||_2 = 1.0`):** Rescaled to lie cleanly on the 512-D unit hypersphere so cosine similarity reduces to a dot product.

### 7. Why Embedding Dimensions & Recipes Must Match Strictly
Comparing a `512`-D OpenCLIP vector against a `768`-D SigLIP vector fails mechanically, and comparing two `512`-D vectors generated with *different* preprocessing means (`0.5` vs `0.481`) or checkpoints fails semantically. Therefore every vector records `model_name`, `model_revision`, `recipe_version`, `preprocessing_version`, and `source_checksum_sha256`.

### 8. L2 Normalization, Cosine Similarity & Physical Object Identity
- **Manual Pixel Example:** Pixel value `RGB = [128, 64, 255]` rescales to `[0.50196, 0.25098, 1.00000]`. For red channel ($\mu_R = 0.48145$, $\sigma_R = 0.26863$):
  $$\frac{0.50196 - 0.48145}{0.26863} \approx +0.07635$$
- **Manual Vector & Cosine Example:** For $u = [3, 4, 0]$ ($\|u\|_2 = 5 \implies \hat{u} = [0.6, 0.8, 0]$) and $v = [0, 4, 3]$ ($\|v\|_2 = 5 \implies \hat{v} = [0, 0.8, 0.6]$):
  $$\cos(\hat{u}, \hat{v}) = 0.6(0) + 0.8(0.8) + 0(0.6) = 0.64$$
- **Identity Warning:** CLIP maps visual category and coarse appearance (`"matte black wireless earbuds case"`). Two identical retail OnePlus earbuds cases yield cosine `~0.9+` even though they belong to different owners—proving **visual similarity != physical object identity** and why Lost & Found Matchmaker routes every candidate through human ownership verification.

---

## Code Architecture Summary (`Phase 4.9`)

- [image_preprocessing.py](file:///home/suhailpk/Projects/lost-found-matchmaker/backend/matching/image_preprocessing.py): Enforces `8 MiB`, JPEG/PNG only, single frame, `<= 12M` decoded pixels, `<= 6000 px` side, decompression bomb protection, symlink/path-traversal rejection, `ImageOps.exif_transpose()`, RGBA white compositing, EXIF stripping, aspect-preserving bicubic `224x224` crop/normalization, and `ephemeral_query_image_file()` `try/finally` cleanup. Lazy-imports `numpy`.
- [encoders.py](file:///home/suhailpk/Projects/lost-found-matchmaker/backend/matching/encoders.py): Lazy-loads `torch`, `transformers`, and `numpy`, verifies all 8 pinned SHA-256 checksums before weight loading, enforces `local_files_only=True` & `trust_remote_code=False`, caches one thread-safe shared CPU encoder (`num_threads <= 2`), wraps `model.get_image_features()` / `model.get_text_features()`, enforces `(512,)` FP32 unit norms (`<= 1e-5`), and pairs cleanly with Phase 4.5 bilingual text alternatives.
- [generate_gallery_embeddings.py](file:///home/suhailpk/Projects/lost-found-matchmaker/experiments/generate_gallery_embeddings.py): Builds atomic `.npz` arrays (`allow_pickle=False`) and metadata manifests strictly from approved sanitized derivatives while skipping unapproved/pending personal photos and detecting changed checksums cleanly.

---

## 16 AI/ML Interview Questions & Practical Answers

**1. Why enforce image byte and pixel limits before calling `ImageOps.exif_transpose()` or resizing?**
A malicious `100 KB` compressed PNG (`decompression bomb`) can decompress to gigabytes of RAM inside `img.load()` before resizing ever starts. Validating headers, `MAX_IMAGE_PIXELS = 12_000_000`, `MAX_IMAGE_SIDE = 6000`, and `DecompressionBombWarning` first stops OOM crashes before allocating pixel buffers.

**2. Why call `header.verify()` and then reopen the BytesIO buffer for `img.load()`?**
In Pillow, `Image.verify()` checks file structural integrity without decoding pixels, leaving the file handle unusable for pixel reads afterward; reopening to call `img.load()` catches truncated image streams early before inference.

**3. What breaks if you skip `ImageOps.exif_transpose()` on smartphone lost-item photos?**
Mobile cameras frequently save sensor pixels sideways and set an EXIF `Orientation` tag (e.g., `6` = rotate 90°). Without transposing, the neural model sees rotated bottles or sideways bags, distorting vertical spatial patches while losing EXIF metadata upon numpy conversion.

**4. Why copy RGB pixels onto a new `Image.new("RGB", ...)` instead of passing the original Pillow object directly?**
Copying into a fresh buffer discards embedded `exif`, GPS coordinates, camera serial tags, ICC profiles, and PNG text chunks so private finder metadata cannot accidentally follow derived images.

**5. Why composite transparent PNGs onto white `(255, 255, 255)` before CLIP preprocessing?**
Calling `.convert("RGB")` directly on an `RGBA` PNG discards the alpha channel, revealing arbitrary hidden RGB pixel noise (`(0, 0, 0)` black corners) beneath transparent regions. Compositing onto white matches Phase 3 preview sanitization deterministically.

**6. Why match Hugging Face's exact `int(224 * long / short)` integer truncation and `(orig - crop) // 2` floor crop instead of `round()`?**
Using `round()` on odd aspect ratios produces 1-pixel bounding differences (`crop` shifted by 1 px), introducing pixel shifts in bicubic interpolation across the border. Matching the processor formulas identically keeps tensor parity within floating-point `~4.8e-7` ULP.

**7. Why does normalization subtract OpenCLIP's `CLIP_MEAN` and divide by `CLIP_STD` instead of `[0.5, 0.5, 0.5]`?**
Every pretrained checkpoint learns weights conditioned on the exact channel distribution of its pretraining pipeline. Using SigLIP's `0.5/0.5` stats on OpenCLIP shifts brightness and contrast outside learned weight activations.

**8. What is the difference between a ViT backbone's hidden states and `model.get_image_features()`?**
The vision backbone produces 768-D spatial patch/CLS features representing internal visual structure. `get_image_features()` applies the learned linear projection layer (`768 -> 512`) aligning image features into the joint contrastive image-text space.

**9. Why does `backend/matching/encoders.py` keep `torch` and `transformers` lazy-imported inside `ensure_loaded()`?**
Core Django `.venv` runs on `105 MiB` with zero ML packages for migrations, admin, claims, and web workers. Lazy imports allow `manage.py check`, schema checks, and unit tests to import `matching` without crashing when PyTorch is absent.

**10. How do you guard CPU inference concurrency on a 2-core / 4-thread host?**
`get_shared_encoder()` uses a singleton lock (`_SHARED_LOCK`) so only one copy of the `605 MB` model resides in RAM (`~936 MB` RSS), caps `torch.set_num_threads(2)`, and serializes forward passes cleanly under `_infer_lock` inside `torch.inference_mode()`.

**11. Why verify SHA-256 digests on ALL 8 pinned files (`model.safetensors`, `tokenizer.json`, `config.json`, etc.) rather than just the weights?**
Changing `tokenizer.json` or `preprocessor_config.json` silently alters token IDs or normalization constants without changing `model.safetensors`, breaking embedding compatibility while producing plausible-looking floats.

**12. Why reject zero-norm vectors and enforce `| ||v||_2 - 1.0 | <= 1e-5` instead of returning `[0.0] * 512` on errors?**
A zero vector causes division by zero or artificially scores `0.0` against every item without signaling failure, masking corrupted weights or failed preprocessing. Raising explicit typed exceptions lets callers distinguish "no close match" from broken inference.

**13. Why must `np.load(..., allow_pickle=False)` and atomic `os.replace()` be enforced for local `.npz` caches?**
`allow_pickle=True` permits arbitrary code execution from malformed `.npz` files; disabling pickle ensures pure numeric arrays only. Writing `.tmp` files with `os.fsync` and `os.replace()` guarantees a crash never corrupts an existing `.npz` or manifest half-written.

**14. How do you prevent stale embeddings when staff update or revoke a found photo?**
Each generated embedding records `source_checksum_sha256`, `model_revision`, `recipe_version`, and `preprocessing_version`. During incremental updates (`generate_gallery_embeddings.py`) and Phase 4.10 DB serving, any checksum/revision mismatch triggers regeneration or immediate exclusion.

**15. How do you guarantee uploaded owner query images never leak onto disk if encoding crashes?**
`ephemeral_query_image_file()` validates stream size `<= 8 MiB`, writes a `0o600` temp file inside an isolated `0o700` folder if file-backed, and wraps `yield` inside `try ... finally: tmp_path.unlink(missing_ok=True)`, verified with simulated OOM errors in automated tests.

**16. Why can't high image-to-image cosine similarity (e.g., `0.90`) authorize an automatic item handover?**
Contrastive embeddings measure semantic and visual appearance similarity, not unique physical object identity (`SN`, faint scratches, hidden contents inside a wallet). Automated retrieval narrows candidates to `<= 3`, while human verification in the `claims` workflow establishes true ownership.
