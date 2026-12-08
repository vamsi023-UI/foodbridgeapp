"""Food photo validation and storage for FoodBridge.

The web request never trusts an uploaded filename or MIME type. Images are
decoded, orientation-corrected, resized, stripped of metadata, and re-encoded
before they are stored in the configured cloud or local media backend.
"""

from __future__ import annotations

from .processing import (
    HARD_MAX_UPLOAD_BYTES,
    MediaValidationError,
    ProcessedImage,
    process_image,
)
from .storage import (
    CACHE_CONTROL,
    MediaStorage,
    StorageError,
    build_media_url,
    content_type_for_key,
    get_storage,
    new_storage_key,
    reset_storage,
    storage_key_is_safe,
)

__all__ = [
    "CACHE_CONTROL",
    "HARD_MAX_UPLOAD_BYTES",
    "MediaStorage",
    "MediaValidationError",
    "ProcessedImage",
    "StorageError",
    "build_media_url",
    "content_type_for_key",
    "get_storage",
    "new_storage_key",
    "process_image",
    "reset_storage",
    "storage_key_is_safe",
]
