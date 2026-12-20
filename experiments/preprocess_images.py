"""Repeatable Pillow-based image validation and metadata-free sanitization."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import warnings

from PIL import Image, ImageOps

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 6000
MIN_IMAGE_SIDE = 320
DEFAULT_MAX_DERIVED_SIDE = 1600


def compute_dhash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) for near-duplicate detection."""
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.tobytes())
    bits: list[str] = []
    for row in range(hash_size):
        offset = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
    return f"{int(''.join(bits), 2):016x}"


def hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    """Return Hamming distance between two 16-char hex dHashes."""
    if not hex_a or not hex_b:
        return 64
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def inspect_and_validate_image(path: Path, min_side: int = MIN_IMAGE_SIDE) -> dict:
    """Validate file safety, format, dimensions, and single-frame integrity."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("non_regular_file")
    data = path.read_bytes()
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("too_large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as img:
                fmt = img.format
                width, height = img.size
                if max(width, height) > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("too_many_pixels")
                if max(width, height) < min_side:
                    raise ValueError("too_small")
                if getattr(img, "n_frames", 1) != 1:
                    raise ValueError("multiple_frames")
                img.verify()
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as img:
                img.load()
                dhash = compute_dhash(img)
                has_metadata = bool(
                    img.getexif() or any(k in img.info for k in ("exif", "icc_profile", "xmp"))
                )
    except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("invalid_image") from exc

    return {
        "checksum_sha256": hashlib.sha256(data).hexdigest(),
        "width": width,
        "height": height,
        "format": fmt,
        "file_bytes": len(data),
        "dhash": dhash,
        "has_metadata": has_metadata,
    }


def sanitize_image(
    source_path: Path,
    dest_path: Path,
    *,
    output_format: str = "JPEG",
    max_side: int = DEFAULT_MAX_DERIVED_SIDE,
    overwrite: bool = False,
) -> dict:
    """Create a metadata-free, EXIF-transposed RGB derivative preserving aspect ratio."""
    if source_path.is_symlink() or not source_path.is_file():
        raise ValueError("non_regular_file")
    if dest_path.exists() and not overwrite:
        return inspect_and_validate_image(dest_path)

    raw_bytes = source_path.read_bytes()
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("too_large")

    fmt_upper = output_format.upper()
    if fmt_upper not in {"JPEG", "PNG"}:
        raise ValueError("unsupported_output_format")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw_bytes), formats=("JPEG", "PNG", "WEBP")) as img:
                width, height = img.size
                if max(width, height) > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("too_many_pixels")
                if getattr(img, "n_frames", 1) != 1:
                    raise ValueError("multiple_frames")
                img.load()
                transposed = ImageOps.exif_transpose(img)
                if max_side and max(transposed.size) > max_side:
                    transposed.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                if transposed.mode in ("RGBA", "LA", "PA"):
                    bg = Image.new("RGB", transposed.size, (255, 255, 255))
                    alpha = transposed.convert("RGBA").split()[-1]
                    bg.paste(transposed.convert("RGBA"), mask=alpha)
                    rgb = bg
                else:
                    rgb = transposed.convert("RGB")
                buf = io.BytesIO()
                if fmt_upper == "JPEG":
                    rgb.save(buf, format="JPEG", quality=90, optimize=True)
                else:
                    rgb.save(buf, format="PNG", optimize=True)
                out_bytes = buf.getvalue()
                dhash = compute_dhash(rgb)
                out_w, out_h = rgb.size
    except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("invalid_image") from exc

    dest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest_path.write_bytes(out_bytes)
    return {
        "checksum_sha256": hashlib.sha256(out_bytes).hexdigest(),
        "width": out_w,
        "height": out_h,
        "format": fmt_upper,
        "file_bytes": len(out_bytes),
        "dhash": dhash,
        "has_metadata": False,
    }
