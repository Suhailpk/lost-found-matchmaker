"""Reusable, deterministic image validation and preprocessing for Phase 4.9.

Mirrors the Phase 3 upload bounds (`8 MiB`, JPEG/PNG only, single frame,
`<= 12M` pixels, `<= 6000 px` per edge, EXIF transposition, and white-canvas
alpha compositing) and transforms images into `(3, 224, 224)` float32 tensors
matching the pinned `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` processor.

Keeps module import free of NumPy/PyTorch so `.venv` Django startup works without
heavy ML dependencies; NumPy is lazy-imported only when creating tensor arrays.
"""
from __future__ import annotations

import hashlib
import io
import os
import tempfile
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from PIL import Image, ImageOps, UnidentifiedImageError

IMAGE_PREPROCESSING_VERSION = "4.9.0"

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 6000
SUPPORTED_IMAGE_FORMATS = ("JPEG", "PNG")
ALPHA_BACKGROUND_RGB = (255, 255, 255)

CLIP_TARGET_SIZE = 224
CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD = (0.26862954, 0.26130258, 0.27577711)


class MissingImageDependencyError(ImportError):
    """Raised when tensor conversion runs without NumPy installed."""


class ImagePreprocessingError(ValueError):
    """Base error with a safe machine-readable `failure_code`."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code


@dataclass(frozen=True)
class PreprocessedImageMetadata:
    input_digest: str
    image_format: str
    original_width: int
    original_height: int
    oriented_width: int
    oriented_height: int
    source_mode: str
    had_alpha: bool
    had_exif_or_metadata: bool
    preprocessing_version: str = IMAGE_PREPROCESSING_VERSION


@dataclass(frozen=True)
class PreprocessedImageResult:
    tensor: Any  # np.ndarray of shape (3, 224, 224), dtype float32
    metadata: PreprocessedImageMetadata


def _require_numpy():
    try:
        import numpy as np
    except ImportError as exc:
        raise MissingImageDependencyError(
            "Image tensor preprocessing requires numpy (available in .venv-ai)."
        ) from exc
    return np


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_bounded_stream(source: BinaryIO, max_bytes: int = MAX_IMAGE_BYTES) -> bytes:
    """Read a binary stream up to `max_bytes`, failing without buffering unbounded uploads."""
    if not hasattr(source, "read"):
        raise ImagePreprocessingError("invalid_source", "Image source must be readable bytes or stream.")
    output = io.BytesIO()
    while output.tell() <= max_bytes:
        remaining = max_bytes + 1 - output.tell()
        chunk = source.read(min(64 * 1024, remaining))
        if not chunk:
            data = output.getvalue()
            if not data:
                raise ImagePreprocessingError("empty_image", "Image data is empty.")
            return data
        if not isinstance(chunk, (bytes, bytearray)):
            raise ImagePreprocessingError("invalid_source", "Image stream must yield bytes.")
        output.write(chunk)
    raise ImagePreprocessingError("file_too_large", "Image exceeds the 8 MiB maximum limit.")


def read_safe_image_file(
    path: Path | str,
    *,
    allowed_root: Path | str | None = None,
    max_bytes: int = MAX_IMAGE_BYTES,
) -> bytes:
    """Read a regular non-symlink JPEG/PNG file safely inside an optional root directory."""
    candidate = Path(path)
    if candidate.is_symlink():
        raise ImagePreprocessingError("unsafe_path", "Symlinked image files are not permitted.")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ImagePreprocessingError("missing_image", "Image file does not exist.") from exc

    if allowed_root is not None:
        root_resolved = Path(allowed_root).resolve(strict=True)
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise ImagePreprocessingError("unsafe_path", "Image path escapes allowed directory.") from exc

    if not resolved.is_file():
        raise ImagePreprocessingError("missing_image", "Image target is not a regular file.")
    file_size = resolved.stat().st_size
    if file_size == 0:
        raise ImagePreprocessingError("empty_image", "Image file is empty.")
    if file_size > max_bytes:
        raise ImagePreprocessingError("file_too_large", "Image file exceeds the 8 MiB maximum limit.")

    with resolved.open("rb") as fh:
        return read_bounded_stream(fh, max_bytes=max_bytes)


def validate_and_decode_rgb(
    data: bytes,
    *,
    max_bytes: int = MAX_IMAGE_BYTES,
    max_pixels: int = MAX_IMAGE_PIXELS,
    max_side: int = MAX_IMAGE_SIDE,
    alpha_background: tuple[int, int, int] = ALPHA_BACKGROUND_RGB,
) -> tuple[Image.Image, PreprocessedImageMetadata]:
    """Validate format/bounds, transpose EXIF, flatten alpha, and return metadata-free RGB PIL Image."""
    if not isinstance(data, (bytes, bytearray)):
        raise ImagePreprocessingError("invalid_source", "Expected raw bytes for image decoding.")
    raw = bytes(data)
    if not raw:
        raise ImagePreprocessingError("empty_image", "Image data is empty.")
    if len(raw) > max_bytes:
        raise ImagePreprocessingError("file_too_large", "Image exceeds the 8 MiB maximum limit.")

    digest = compute_bytes_sha256(raw)

    prev_max_pixels = Image.MAX_IMAGE_PIXELS
    try:
        Image.MAX_IMAGE_PIXELS = max_pixels
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                with Image.open(io.BytesIO(raw), formats=SUPPORTED_IMAGE_FORMATS) as header:
                    fmt = header.format
                    if fmt not in SUPPORTED_IMAGE_FORMATS:
                        raise ImagePreprocessingError("unsupported_format", "Only JPEG and PNG images are supported.")
                    orig_w, orig_h = header.size
                    if orig_w <= 0 or orig_h <= 0:
                        raise ImagePreprocessingError("invalid_dimensions", "Image dimensions must be positive.")
                    if max(orig_w, orig_h) > max_side or (orig_w * orig_h) > max_pixels:
                        raise ImagePreprocessingError("dimensions_too_large", "Image exceeds pixel or side limits.")
                    if getattr(header, "n_frames", 1) != 1:
                        raise ImagePreprocessingError("animated_image_unsupported", "Only single-frame images are supported.")
                    header.verify()

                with Image.open(io.BytesIO(raw), formats=SUPPORTED_IMAGE_FORMATS) as img:
                    img.load()
                    src_mode = img.mode
                    has_meta = bool(
                        img.getexif() or any(k in img.info for k in ("exif", "icc_profile", "xmp"))
                    )
                    had_alpha = (src_mode in ("RGBA", "LA", "PA")) or ("transparency" in img.info)

                    with ImageOps.exif_transpose(img) as oriented:
                        orient_w, orient_h = oriented.size
                        if had_alpha:
                            with oriented.convert("RGBA") as rgba:
                                clean_rgb = Image.new("RGB", rgba.size, alpha_background)
                                clean_rgb.paste(rgba, mask=rgba.getchannel("A"))
                        else:
                            # Copy into a fresh RGB Image buffer so EXIF/GPS/XMP dictionaries are stripped.
                            converted = oriented.convert("RGB")
                            clean_rgb = Image.new("RGB", converted.size)
                            clean_rgb.paste(converted)
                            converted.close()
            except ImagePreprocessingError:
                raise
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise ImagePreprocessingError("decompression_bomb", "Image rejected by decompression bomb guard.") from exc
            except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
                raise ImagePreprocessingError("corrupt_image", "Image bytes could not be decoded safely.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max_pixels

    meta = PreprocessedImageMetadata(
        input_digest=digest,
        image_format=fmt,
        original_width=orig_w,
        original_height=orig_h,
        oriented_width=orient_w,
        oriented_height=orient_h,
        source_mode=src_mode,
        had_alpha=had_alpha,
        had_exif_or_metadata=has_meta,
    )
    return clean_rgb, meta


def transform_rgb_to_clip_tensor(
    rgb_image: Image.Image,
    *,
    target_size: int = CLIP_TARGET_SIZE,
    mean: tuple[float, float, float] = CLIP_MEAN,
    std: tuple[float, float, float] = CLIP_STD,
):
    """Apply pinned OpenCLIP ViT-B/32 transform returning float32 tensor `(3, 224, 224)`."""
    if rgb_image.mode != "RGB":
        raise ImagePreprocessingError("invalid_color_mode", "Tensor transform requires a clean RGB image.")
    np = _require_numpy()

    w, h = rgb_image.size
    if w <= 0 or h <= 0:
        raise ImagePreprocessingError("invalid_dimensions", "Image dimensions must be positive.")

    short, long = (w, h) if w <= h else (h, w)
    new_short = target_size
    new_long = max(1, int(new_short * long / short))
    new_w, new_h = (new_short, new_long) if w <= h else (new_long, new_short)

    resized = rgb_image.resize((new_w, new_h), resample=Image.Resampling.BICUBIC)
    try:
        # Center crop matches HF CLIPImageProcessor integer floor offsets; pads edge if resized < target_size.
        if new_w >= target_size and new_h >= target_size:
            left = (new_w - target_size) // 2
            top = (new_h - target_size) // 2
            cropped = resized.crop((left, top, left + target_size, top + target_size))
        else:
            cropped = Image.new("RGB", (target_size, target_size), (0, 0, 0))
            paste_x = max(0, (target_size - new_w) // 2)
            paste_y = max(0, (target_size - new_h) // 2)
            cropped.paste(resized, (paste_x, paste_y))

        try:
            arr = np.asarray(cropped, dtype=np.float32) * np.float32(1.0 / 255.0)
        finally:
            if cropped is not resized:
                cropped.close()
    finally:
        resized.close()

    mean_arr = np.asarray(mean, dtype=np.float32)
    std_arr = np.asarray(std, dtype=np.float32)
    normalized = (arr - mean_arr) / std_arr
    chw = np.transpose(normalized, (2, 0, 1)).astype(np.float32, copy=False)
    if chw.shape != (3, target_size, target_size) or not np.all(np.isfinite(chw)):
        raise ImagePreprocessingError("invalid_tensor", "Produced nonfinite or malformed image tensor.")
    return np.ascontiguousarray(chw, dtype=np.float32)


def preprocess_image_bytes(
    data: bytes,
    *,
    target_size: int = CLIP_TARGET_SIZE,
    mean: tuple[float, float, float] = CLIP_MEAN,
    std: tuple[float, float, float] = CLIP_STD,
) -> PreprocessedImageResult:
    """Validate, sanitize to clean RGB, and transform image bytes into `(3, 224, 224)` float32."""
    rgb, meta = validate_and_decode_rgb(data)
    try:
        tensor = transform_rgb_to_clip_tensor(rgb, target_size=target_size, mean=mean, std=std)
    finally:
        rgb.close()
    return PreprocessedImageResult(tensor=tensor, metadata=meta)


def preprocess_image_file(
    path: Path | str,
    *,
    allowed_root: Path | str | None = None,
    target_size: int = CLIP_TARGET_SIZE,
    mean: tuple[float, float, float] = CLIP_MEAN,
    std: tuple[float, float, float] = CLIP_STD,
) -> PreprocessedImageResult:
    """Safely read an authorized image file and preprocess it into `(3, 224, 224)` float32."""
    data = read_safe_image_file(path, allowed_root=allowed_root)
    return preprocess_image_bytes(data, target_size=target_size, mean=mean, std=std)


def stack_image_tensors(tensors: list[Any] | tuple[Any, ...]):
    """Stack `(3, 224, 224)` tensors into `(N, 3, 224, 224)` float32 batch."""
    if not tensors:
        raise ImagePreprocessingError("empty_batch", "At least one preprocessed tensor is required.")
    np = _require_numpy()
    batch = np.stack([np.asarray(t, dtype=np.float32) for t in tensors], axis=0)
    if batch.ndim != 4 or batch.shape[1:] != (3, CLIP_TARGET_SIZE, CLIP_TARGET_SIZE):
        raise ImagePreprocessingError("invalid_batch_shape", f"Unexpected batch tensor shape: {batch.shape}")
    return np.ascontiguousarray(batch, dtype=np.float32)


@contextmanager
def ephemeral_query_image_file(
    source: bytes | BinaryIO,
    *,
    temp_root: Path | str | None = None,
) -> Iterator[Path]:
    """Spool a bounded query upload inside an isolated 0700 dir / 0600 file and always remove it."""
    if hasattr(source, "read"):
        raw = read_bounded_stream(source)
    elif isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    else:
        raise ImagePreprocessingError("invalid_source", "Query image source must be bytes or a readable binary stream.")
    if not raw:
        raise ImagePreprocessingError("empty_image", "Query image data is empty.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ImagePreprocessingError("file_too_large", "Query image exceeds the 8 MiB limit.")

    created_isolated_dir: Path | None = None
    if temp_root is not None:
        base_dir = Path(temp_root)
        base_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(base_dir, 0o700)
    else:
        created_isolated_dir = Path(tempfile.mkdtemp(prefix="lf_query_dir_"))
        os.chmod(created_isolated_dir, 0o700)
        base_dir = created_isolated_dir

    fd, tmp_name = tempfile.mkstemp(prefix="lf_query_", suffix=".img", dir=str(base_dir))
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        yield tmp_path
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        if created_isolated_dir is not None:
            try:
                created_isolated_dir.rmdir()
            except OSError:
                pass
