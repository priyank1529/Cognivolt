"""Image processing utilities -- Pillow-based resize/crop for avatar uploads."""

import io

from PIL import Image, ImageOps

AVATAR_SIZE = (400, 400)
SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def resize_to_avatar(image_bytes: bytes) -> bytes:
    """Center-crop and resize image to 400x400 JPEG using LANCZOS resampling."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        # Convert to RGB (handles RGBA PNG, palette images, etc.)
        if img.mode != "RGB":
            img = img.convert("RGB")
        # ImageOps.fit: center-crops then resizes to exact dimensions
        resized = ImageOps.fit(img, AVATAR_SIZE, method=Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=85, optimize=True)
        buf.seek(0)
        return buf.read()
