"""Decode and normalise uploaded food photos before storage.

Only JPEG, PNG, and WebP images are accepted. Pillow decodes the bytes rather
than trusting the browser-supplied MIME type. The output is re-encoded so EXIF
metadata (including GPS coordinates) and embedded payloads are discarded.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from PIL.Image import DecompressionBombError, DecompressionBombWarning

HARD_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
FORMAT_CONTENT_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}
FORMAT_EXTENSIONS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}
SUFFIX_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}
SUPPORTED_SUFFIX_TEXT = "JPG, PNG, or WebP"


class MediaValidationError(ValueError):
    """Raised when an uploaded image cannot be accepted safely."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 422,
        code: str = "INVALID_IMAGE",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


@dataclass(frozen=True)
class ProcessedImage:
    """The safe, re-encoded image that may be persisted."""

    data: bytes
    extension: str
    content_type: str
    width: int
    height: int

    @property
    def size(self) -> int:
        return len(self.data)


def _size_label(byte_count: int) -> str:
    if byte_count >= 1024 * 1024 and byte_count % (1024 * 1024) == 0:
        return f"{byte_count // (1024 * 1024)} MB"
    if byte_count >= 1024 and byte_count % 1024 == 0:
        return f"{byte_count // 1024} KB"
    return f"{byte_count} bytes"


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Convert any mode to RGB, painting transparent areas white."""

    has_alpha = (
        "A" in image.getbands()
        or (image.mode == "P" and "transparency" in image.info)
    )
    if has_alpha:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        rgba.close()
        return background
    return image.convert("RGB")


def _prepare_mode(image: Image.Image, image_format: str) -> Image.Image:
    if image_format == "JPEG":
        return _flatten_to_rgb(image)

    if image.mode == "P":
        image = image.convert(
            "RGBA" if "transparency" in image.info else "RGB"
        )
    elif image.mode == "CMYK":
        image = image.convert("RGB")
    elif image.mode not in {"RGB", "RGBA", "L", "LA"}:
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")

    if image_format == "WEBP" and image.mode in {"L", "LA"}:
        image = image.convert("RGBA" if image.mode == "LA" else "RGB")
    return image


def _encode(image: Image.Image, image_format: str) -> bytes:
    buffer = io.BytesIO()
    if image_format == "JPEG":
        image.save(
            buffer,
            format="JPEG",
            quality=84,
            optimize=True,
            progressive=True,
        )
    elif image_format == "PNG":
        image.save(buffer, format="PNG", optimize=True)
    else:
        image.save(buffer, format="WEBP", quality=84, method=6)
    return buffer.getvalue()


def process_image(
    data: bytes,
    filename: str,
    *,
    max_bytes: int,
    max_dimension: int,
    max_pixels: int,
) -> ProcessedImage:
    """Validate and return a normalised image ready for object storage.

    Raises ``MediaValidationError`` with a user-safe message and an HTTP status
    suitable for the API error envelope.
    """

    if not data:
        raise MediaValidationError(
            "Choose a photo to upload.",
            code="IMAGE_REQUIRED",
        )
    if len(data) > max_bytes:
        raise MediaValidationError(
            f"Photo must be {_size_label(max_bytes)} or smaller.",
            status=413,
            code="IMAGE_TOO_LARGE",
        )

    suffix = Path(filename or "").suffix.lower()
    expected_format = SUFFIX_FORMATS.get(suffix)
    if expected_format is None:
        raise MediaValidationError(
            f"Choose a {SUPPORTED_SUFFIX_TEXT} photo.",
            status=415,
            code="UNSUPPORTED_IMAGE_TYPE",
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as probe:
                image_format = (probe.format or "").upper()
                width, height = probe.size
                animated = bool(getattr(probe, "is_animated", False))
                probe.verify()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        DecompressionBombWarning,
        DecompressionBombError,
    ) as error:
        raise MediaValidationError(
            "The selected file is not a valid photo.",
            code="INVALID_IMAGE",
        ) from error

    if image_format not in FORMAT_CONTENT_TYPES:
        raise MediaValidationError(
            f"Choose a {SUPPORTED_SUFFIX_TEXT} photo.",
            status=415,
            code="UNSUPPORTED_IMAGE_TYPE",
        )
    if image_format != expected_format:
        raise MediaValidationError(
            "The photo content does not match its file extension.",
            status=415,
            code="IMAGE_TYPE_MISMATCH",
        )
    if width <= 0 or height <= 0 or width * height > max_pixels:
        raise MediaValidationError(
            "Photo dimensions are too large. Choose a smaller image.",
            code="IMAGE_DIMENSIONS_TOO_LARGE",
        )
    if animated:
        raise MediaValidationError(
            "Animated photos are not supported.",
            code="ANIMATED_IMAGE",
        )

    try:
        with Image.open(io.BytesIO(data)) as source:
            source.load()
            transposed = ImageOps.exif_transpose(source)
            owns_transposed = transposed is not source
            try:
                working = _prepare_mode(transposed, image_format)
                owns_working = working is not transposed
                canvas = working
                try:
                    if max(canvas.size) > max_dimension:
                        canvas.thumbnail(
                            (max_dimension, max_dimension),
                            Image.Resampling.LANCZOS,
                        )

                    encoded = _encode(canvas, image_format)
                    while len(encoded) > max_bytes:
                        if min(canvas.size) <= 480:
                            raise MediaValidationError(
                                "The photo is still too large after "
                                "optimisation. Choose a smaller image.",
                                status=413,
                                code="IMAGE_TOO_LARGE",
                            )
                        new_size = (
                            max(1, int(canvas.width * 0.8)),
                            max(1, int(canvas.height * 0.8)),
                        )
                        resized = canvas.resize(
                            new_size, Image.Resampling.LANCZOS
                        )
                        if canvas is not working:
                            canvas.close()
                        canvas = resized
                        encoded = _encode(canvas, image_format)

                    return ProcessedImage(
                        data=encoded,
                        extension=FORMAT_EXTENSIONS[image_format],
                        content_type=FORMAT_CONTENT_TYPES[image_format],
                        width=canvas.width,
                        height=canvas.height,
                    )
                finally:
                    if canvas is not working:
                        canvas.close()
                    if owns_working:
                        working.close()
            finally:
                if owns_transposed:
                    transposed.close()
    except MediaValidationError:
        raise
    except (OSError, ValueError, DecompressionBombError) as error:
        raise MediaValidationError(
            "The selected file could not be processed as a photo.",
            code="INVALID_IMAGE",
        ) from error
