from contextlib import ExitStack, contextmanager
from io import BytesIO

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps


MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 6000
PREVIEW_SIDE = 1600
IMAGE_EXTENSIONS = {"JPEG": "jpg", "PNG": "png"}


def _bounded_bytes(source):
    output = BytesIO()
    while output.tell() <= MAX_IMAGE_BYTES:
        chunk = source.read(min(64 * 1024, MAX_IMAGE_BYTES + 1 - output.tell()))
        if not chunk:
            return output.getvalue()
        output.write(chunk)
    raise ValidationError("The image exceeds the 8 MiB upload limit.")


@contextmanager
def _decoded_image(data):
    with ExitStack() as cleanup:
        try:
            with Image.open(BytesIO(data), formats=tuple(IMAGE_EXTENSIONS)) as header:
                if header.format not in IMAGE_EXTENSIONS:
                    raise ValidationError("Only JPEG and PNG originals are supported.")
                width, height = header.size
                if max(width, height) > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
                    raise ValidationError("The image dimensions exceed the supported limits.")
                if getattr(header, "n_frames", 1) != 1:
                    raise ValidationError("Only single-frame images are supported.")
                header.verify()
            image = Image.open(BytesIO(data), formats=tuple(IMAGE_EXTENSIONS))
            cleanup.callback(image.close)
            image.load()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValidationError("Upload a complete JPEG or PNG image.") from exc
        yield image


def validated_original(source):
    data = _bounded_bytes(source)
    with _decoded_image(data) as image:
        return data, IMAGE_EXTENSIONS[image.format]


def sanitized_preview(source):
    with _decoded_image(_bounded_bytes(source)) as image:
        with ImageOps.exif_transpose(image) as oriented:
            oriented.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE))
            with oriented.convert("RGBA") as pixels, Image.new("RGB", oriented.size, "white") as clean:
                # Flatten transparency and use a new canvas so metadata cannot follow the pixels.
                clean.paste(pixels, mask=pixels.getchannel("A"))
                output = BytesIO()
                clean.save(output, format="JPEG", quality=86)
                return output.getvalue()
