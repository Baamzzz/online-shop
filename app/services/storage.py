"""Product image uploads to Google Cloud Storage (Unstructured data)."""

import uuid
from functools import lru_cache

from google.cloud import storage
from google.cloud.storage import Bucket

from app.core.config import settings

MAX_BYTES = 5 * 1024 * 1024  # 5 MB
CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


class UploadError(Exception):
    """The uploaded file was rejected (too big, or not a real image)."""


@lru_cache
def _client() -> storage.Client:
    """One client for the whole app. It finds credentials automatically (no key file)."""
    return storage.Client()


def get_bucket() -> Bucket:
    """FastAPI dependency: the product image bucket. Tests swap in a fake one."""
    return _client().bucket(settings.gcs_bucket_name)


def _detect_image_type(data: bytes) -> str | None:
    """Identify the image from its first bytes ("magic numbers"), not from what the browser claims."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def upload_product_image(bucket: Bucket, data: bytes) -> str:
    """Validate and upload an image, returning its publoc URL."""
    if len(data) > MAX_BYTES:
        raise UploadError("Image must be 5 MB or smaller")
    image_type = _detect_image_type(data)
    if image_type is None:
        raise UploadError("Only JPEG, PNG or WebP images are allowed")

    # A random name, never the uploader's filename: avoids clashses and path tricks like ../../
    blob = bucket.blob(f"products/{uuid.uuid4().hex}.{image_type}")
    blob.cache_control = "public, max-age=86400"  # browsers can cache images for a day
    blob.upload_from_string(data, content_type=CONTENT_TYPES[image_type])
    return blob.public_url
