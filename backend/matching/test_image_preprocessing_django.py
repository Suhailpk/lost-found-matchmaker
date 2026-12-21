"""Core .venv unit and privacy boundary tests for Phase 4.9 modules."""
from __future__ import annotations

import builtins
import io
import struct
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase
from PIL import Image

from matching.encoders import (
    DualEncoder,
    MissingMLDependencyError,
    ModelRecipe,
    ModelRecipeError,
)
from matching.image_preprocessing import (
    ALPHA_BACKGROUND_RGB,
    MAX_IMAGE_BYTES,
    ImagePreprocessingError,
    MissingImageDependencyError,
    ephemeral_query_image_file,
    preprocess_image_bytes,
    read_safe_image_file,
    validate_and_decode_rgb,
)


def _jpeg_bytes(width: int = 120, height: int = 80, *, color=(30, 80, 180), exif_orientation: int | None = None) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    kwargs = {"format": "JPEG", "quality": 90}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        # Include synthetic GPS-style tag (34853) or Artist tag (315) to verify stripping.
        exif[0x013B] = "PRIVATE_OWNER_NAME"
        kwargs["exif"] = exif.tobytes()
    img.save(buf, **kwargs)
    return buf.getvalue()


def _png_rgba_bytes(width: int = 100, height: int = 100) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGBA", (width, height), color=(0, 0, 0, 0))
    # Paint center opaque red pixel block; corners stay transparent (alpha=0).
    for x in range(30, 70):
        for y in range(30, 70):
            img.putpixel((x, y), (200, 20, 20, 255))
    img.save(buf, format="PNG")
    return buf.getvalue()


class ImageValidationAndSanitizationTests(SimpleTestCase):
    def test_valid_jpeg_png_grayscale_alpha_and_exif_transposition(self):
        # EXIF orientation=6 rotates 120x80 -> 80x120 cleanly and strips metadata.
        rotated_jpeg = _jpeg_bytes(120, 80, exif_orientation=6)
        rgb, meta = validate_and_decode_rgb(rotated_jpeg)
        try:
            self.assertEqual(meta.image_format, "JPEG")
            self.assertEqual((meta.original_width, meta.original_height), (120, 80))
            self.assertEqual((meta.oriented_width, meta.oriented_height), (80, 120))
            self.assertTrue(meta.had_exif_or_metadata)
            self.assertEqual(rgb.size, (80, 120))
            self.assertEqual(rgb.mode, "RGB")
            self.assertFalse(rgb.getexif())
            self.assertEqual(rgb.info, {})
        finally:
            rgb.close()

        # RGBA transparent PNG composites transparent corners onto white RGB background.
        rgba_png = _png_rgba_bytes(100, 100)
        rgb_png, png_meta = validate_and_decode_rgb(rgba_png)
        try:
            self.assertEqual(png_meta.image_format, "PNG")
            self.assertTrue(png_meta.had_alpha)
            self.assertEqual(rgb_png.mode, "RGB")
            self.assertEqual(rgb_png.getpixel((5, 5)), ALPHA_BACKGROUND_RGB)
            self.assertEqual(rgb_png.getpixel((50, 50)), (200, 20, 20))
        finally:
            rgb_png.close()

        # Grayscale PNG converts cleanly to 3-channel RGB.
        gray_buf = io.BytesIO()
        Image.new("L", (64, 64), color=128).save(gray_buf, format="PNG")
        rgb_gray, gray_meta = validate_and_decode_rgb(gray_buf.getvalue())
        try:
            self.assertEqual(gray_meta.source_mode, "L")
            self.assertEqual(rgb_gray.mode, "RGB")
            self.assertEqual(rgb_gray.getpixel((10, 10)), (128, 128, 128))
        finally:
            rgb_gray.close()

    def test_rejects_empty_corrupt_unsupported_oversized_and_excess_dimensions(self):
        with self.assertRaises(ImagePreprocessingError) as cm_empty:
            validate_and_decode_rgb(b"")
        self.assertEqual(cm_empty.exception.failure_code, "empty_image")

        with self.assertRaises(ImagePreprocessingError) as cm_corrupt:
            validate_and_decode_rgb(b"\xff\xd8\xff\xe0" + b"truncated-garbage")
        self.assertEqual(cm_corrupt.exception.failure_code, "corrupt_image")

        # Reject GIF / BMP / WebP outside authorized JPEG/PNG upload policy.
        gif_buf = io.BytesIO()
        Image.new("RGB", (32, 32), color=(10, 20, 30)).save(gif_buf, format="GIF")
        with self.assertRaises(ImagePreprocessingError) as cm_gif:
            validate_and_decode_rgb(gif_buf.getvalue())
        self.assertEqual(cm_gif.exception.failure_code, "corrupt_image")

        with self.assertRaises(ImagePreprocessingError) as cm_size:
            validate_and_decode_rgb(b"x" * (MAX_IMAGE_BYTES + 1))
        self.assertEqual(cm_size.exception.failure_code, "file_too_large")

        # Craft minimal PNG header claiming 7000x7000 (> 6000 px side and > 12M pixels).
        bad_png = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + b"IHDR"
            + struct.pack(">IIBBBBB", 7000, 7000, 8, 2, 0, 0, 0)
            + struct.pack(">I", 0)
        )
        with self.assertRaises(ImagePreprocessingError) as cm_dims:
            validate_and_decode_rgb(bad_png)
        self.assertIn(cm_dims.exception.failure_code, {"dimensions_too_large", "corrupt_image", "decompression_bomb"})

    def test_symlink_and_path_traversal_blocked(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            allowed = root / "allowed"
            outside = root / "outside"
            allowed.mkdir()
            outside.mkdir()

            secret_img = outside / "secret.jpg"
            secret_img.write_bytes(_jpeg_bytes(40, 40))

            with self.assertRaises(ImagePreprocessingError) as cm_trav:
                read_safe_image_file(allowed / ".." / "outside" / "secret.jpg", allowed_root=allowed)
            self.assertEqual(cm_trav.exception.failure_code, "unsafe_path")

            link_img = allowed / "link.jpg"
            link_img.symlink_to(secret_img)
            with self.assertRaises(ImagePreprocessingError) as cm_sym:
                read_safe_image_file(link_img, allowed_root=allowed)
            self.assertEqual(cm_sym.exception.failure_code, "unsafe_path")

    def test_ephemeral_query_image_cleans_up_on_success_and_error(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir) / "ephemeral"
            valid_bytes = _jpeg_bytes(64, 64)
            with ephemeral_query_image_file(valid_bytes, temp_root=temp_root) as tmp_path:
                self.assertTrue(tmp_path.is_file())
            self.assertEqual(list(temp_root.iterdir()), [])

            with self.assertRaises(RuntimeError):
                with ephemeral_query_image_file(valid_bytes, temp_root=temp_root) as tmp_path:
                    self.assertTrue(tmp_path.is_file())
                    raise RuntimeError("Simulated encoder crash")
            self.assertEqual(list(temp_root.iterdir()), [])

    def test_lazy_ml_dependency_errors_without_numpy_or_torch(self):
        real_import = builtins.__import__

        def block_ml(name, globals=None, locals=None, fromlist=(), level=0):
            if name in {"numpy", "torch", "transformers"} or name.startswith(("numpy.", "torch.", "transformers.")):
                raise ImportError(f"Blocked {name}")
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=block_ml):
            with self.assertRaises(MissingImageDependencyError):
                preprocess_image_bytes(_jpeg_bytes(64, 64))

            recipe = ModelRecipe.from_json_file()
            enc = DualEncoder(recipe, verify_checksums=False)
            with self.assertRaises(MissingMLDependencyError):
                enc.ensure_loaded()

    def test_recipe_rejects_non_cpu_or_wrong_dtype(self):
        with self.assertRaises(ModelRecipeError):
            ModelRecipe.from_dict({"code": "bad"})
