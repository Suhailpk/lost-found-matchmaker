"""Reusable, deterministic image validation and preprocessing for Phase 4.9.

Mirrors the Phase 3 upload bounds (`8 MiB`, JPEG/PNG only, single frame,
`<= 12M` pixels, `<= 6000 px` per edge, EXIF transposition, and white-canvas
alpha compositing) and transforms images into `(3, 224, 224)` float32 tensors
matching the pinned `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` processor.

Keeps module import free of NumPy/PyTorch so `.venv` Django startup works without
heavy ML dependencies; NumPy is lazy-imported only when creating tensor arrays.
"""
from __future__ import annotations

import fcntl
import hashlib
import io
import logging
import os
import tempfile
import threading
import time
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger("matching.ephemeral")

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

    with _PIL_DECODE_LOCK:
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


DEFAULT_STALE_TEMP_MAX_AGE_SECONDS = 1800
_QUERY_DIR_PREFIX = "lf_query_dir_"
_QUERY_FILE_PREFIX = "lf_query_"
_PIL_DECODE_LOCK = threading.Lock()


@dataclass(frozen=True)
class StaleTempReconciliationResult:
    scanned_dirs: int
    removed_files: int
    removed_dirs: int
    skipped_active: int
    skipped_unsafe: int
    error_codes: tuple[str, ...] = ()


def validate_temp_root(temp_root: Path | str | None = None) -> Path:
    """Validate an existing or creatable temp root without mutating shared roots."""
    if temp_root is None:
        raw_path = Path(tempfile.gettempdir())
    elif isinstance(temp_root, (str, Path)):
        text = str(temp_root)
        if not text.strip() or "\x00" in text:
            raise ImagePreprocessingError("unsafe_temp_root", "Configured temporary root path is invalid.")
        raw_path = Path(text)
    else:
        raise ImagePreprocessingError("unsafe_temp_root", "Configured temporary root must be a path.")

    if ".." in raw_path.parts:
        raise ImagePreprocessingError("unsafe_temp_root", "Temporary root path must not traverse parents.")
    if raw_path.is_symlink():
        raise ImagePreprocessingError("unsafe_temp_root", "Temporary root cannot be a symlink.")

    # Inspect every existing ancestor/component from filesystem root downward to reject intermediate symlinks.
    expanded = raw_path if raw_path.is_absolute() else (Path.cwd() / raw_path)
    probe = Path(expanded.anchor or "/")
    for part in expanded.parts[1:]:
        probe = probe / part
        if probe.is_symlink():
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary root cannot traverse symlinks.")

    current_uid = os.geteuid() if hasattr(os, "geteuid") else None
    if expanded.exists():
        if not expanded.is_dir():
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary root must be a directory.")
        st = expanded.stat()
        if current_uid is not None and st.st_uid not in (current_uid, 0):
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary root is owned by an untrusted user.")
        # Reject world-writable directories lacking sticky bit (e.g., accidental 0o777).
        if (st.st_mode & 0o002) and not (st.st_mode & 0o1000):
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary root has unsafe world-writable permissions.")
    else:
        # Walk up to nearest existing ancestor and verify its ownership/permissions before mkdir.
        ancestor = expanded.parent
        while ancestor != ancestor.parent and not ancestor.exists():
            ancestor = ancestor.parent
        if ancestor.exists():
            if not ancestor.is_dir() or ancestor.is_symlink():
                raise ImagePreprocessingError("unsafe_temp_root", "Temporary root ancestor is invalid.")
            ast = ancestor.stat()
            if current_uid is not None and ast.st_uid not in (current_uid, 0):
                raise ImagePreprocessingError("unsafe_temp_root", "Temporary root ancestor has untrusted ownership.")
        expanded.mkdir(parents=True, exist_ok=True)

    resolved = expanded.resolve(strict=True)
    if not os.access(resolved, os.W_OK | os.X_OK):
        raise ImagePreprocessingError("unsafe_temp_root", "Temporary root is not writable.")
    return resolved


@contextmanager
def query_directory_lease(directory: Path) -> Iterator[bool]:
    """Hold a process-safe lease on a private directory; cleanup must acquire the same lock."""
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)


def reconcile_stale_query_temp_dirs(
    temp_root: Path | str | None = None,
    *,
    max_age_seconds: int = DEFAULT_STALE_TEMP_MAX_AGE_SECONDS,
) -> StaleTempReconciliationResult:
    """Safely remove abandoned `lf_query_dir_*` directories older than `max_age_seconds`."""
    if max_age_seconds < 0:
        raise ValueError("max_age_seconds cannot be negative.")
    validated_root = validate_temp_root(temp_root)
    now = time.time()
    cutoff = now - max_age_seconds
    current_uid = os.geteuid() if hasattr(os, "geteuid") else None

    scanned = 0
    removed_files = 0
    removed_dirs = 0
    skipped_active = 0
    skipped_unsafe = 0
    error_codes: list[str] = []

    for entry in sorted(validated_root.iterdir(), key=lambda p: p.name):
        if not entry.name.startswith(_QUERY_DIR_PREFIX):
            continue
        scanned += 1
        try:
            if entry.is_symlink() or not entry.is_dir():
                skipped_unsafe += 1
                continue
            st = entry.lstat()
            if current_uid is not None and st.st_uid != current_uid:
                skipped_unsafe += 1
                continue
            if st.st_mtime >= cutoff:
                skipped_active += 1
                continue
            with query_directory_lease(entry) as acquired:
                if not acquired:
                    skipped_active += 1
                    continue
                # Recheck age once the lease is acquired.
                if entry.stat().st_mtime >= cutoff:
                    skipped_active += 1
                    continue
                for child in list(entry.iterdir()):
                    if child.is_symlink() or not child.is_file() or not child.name.startswith(_QUERY_FILE_PREFIX):
                        skipped_unsafe += 1
                        continue
                    try:
                        child.unlink(missing_ok=True)
                        removed_files += 1
                    except OSError:
                        error_codes.append("temp_file_unlink_failed")
                        logger.warning("Stale ephemeral query file cleanup failed", extra={"failure_code": "temp_file_unlink_failed"})
                try:
                    entry.rmdir()
                    removed_dirs += 1
                except OSError:
                    error_codes.append("temp_dir_rmdir_failed")
                    logger.warning("Stale ephemeral query dir cleanup failed", extra={"failure_code": "temp_dir_rmdir_failed"})
        except OSError:
            error_codes.append("temp_reconcile_stat_failed")

    return StaleTempReconciliationResult(
        scanned_dirs=scanned,
        removed_files=removed_files,
        removed_dirs=removed_dirs,
        skipped_active=skipped_active,
        skipped_unsafe=skipped_unsafe,
        error_codes=tuple(dict.fromkeys(error_codes)),
    )


@contextmanager
def ephemeral_query_image_file(
    source: bytes | BinaryIO,
    *,
    temp_root: Path | str | None = None,
    cleanup_diagnostics: list[str] | None = None,
) -> Iterator[Path]:
    """Spool a bounded query upload inside an isolated per-query 0700 dir / 0600 file and always remove it."""
    if isinstance(source, (str, Path)):
        raise ImagePreprocessingError("invalid_source", "Query image source must be bytes or binary stream, not a path.")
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

    validated_root = validate_temp_root(temp_root)
    # Always create a dedicated per-query 0700 directory so shared temp_root is never modified or removed.
    created_isolated_dir = Path(tempfile.mkdtemp(prefix=_QUERY_DIR_PREFIX, dir=str(validated_root)))
    with query_directory_lease(created_isolated_dir) as acquired:
        if not acquired:
            raise ImagePreprocessingError("unsafe_temp_root", "Temporary query lease unavailable.")
        tmp_path: Path | None = None
        try:
            os.chmod(created_isolated_dir, 0o700)
            fd, tmp_name = tempfile.mkstemp(prefix=_QUERY_FILE_PREFIX, suffix=".img", dir=str(created_isolated_dir))
            tmp_path = Path(tmp_name)
            try:
                os.chmod(tmp_path, 0o600)
            except Exception:
                os.close(fd)
                raise
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
            yield tmp_path
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    code = "temp_file_unlink_failed"
                    if cleanup_diagnostics is not None:
                        cleanup_diagnostics.append(code)
                    logger.warning("Ephemeral query file cleanup failed", extra={"failure_code": code})
            try:
                created_isolated_dir.rmdir()
            except OSError:
                code = "temp_dir_rmdir_failed"
                if cleanup_diagnostics is not None:
                    cleanup_diagnostics.append(code)
                logger.warning("Ephemeral query dir cleanup failed", extra={"failure_code": code})
