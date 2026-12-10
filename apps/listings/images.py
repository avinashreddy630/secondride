"""Image validation, resizing, thumbnail generation, and EXIF stripping via Pillow."""

import io
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAIN_MAX_DIMENSIONS = (1600, 1200)
THUMB_DIMENSIONS = (640, 400)


def validate_uploaded_image(uploaded_file) -> None:
    """Validate uploaded photo size (<= 5 MB) and true image format (JPEG/PNG/WEBP)."""
    if uploaded_file.size > MAX_IMAGE_SIZE_BYTES:
        size_mb = uploaded_file.size / (1024 * 1024)
        raise ValidationError(
            f"'{uploaded_file.name}' is {size_mb:.1f} MB. Maximum allowed size per photo is 5 MB."
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            img_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError(
            f"'{uploaded_file.name}' is not a valid JPEG, PNG, or WebP image."
        ) from exc
    finally:
        uploaded_file.seek(0)

    if img_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(
            f"'{uploaded_file.name}' has unsupported format '{img_format}'. "
            "Upload JPEG, PNG, or WebP images only."
        )


def _to_rgb(img: Image.Image) -> Image.Image:
    """Apply EXIF orientation and convert image to clean RGB without metadata."""
    transposed = ImageOps.exif_transpose(img)
    if transposed.mode in ("RGBA", "LA") or (
        transposed.mode == "P" and "transparency" in transposed.info
    ):
        rgba = transposed.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        rgb = background
    elif transposed.mode != "RGB":
        rgb = transposed.convert("RGB")
    else:
        rgb = transposed.copy()

    # Clear all info/EXIF dictionaries so GPS & camera metadata are never retained.
    rgb.info.clear()
    return rgb


def process_listing_image(uploaded_file) -> tuple[ContentFile, ContentFile]:
    """Validate, strip EXIF, resize main photo, and generate thumbnail JPEG files."""
    validate_uploaded_image(uploaded_file)

    uploaded_file.seek(0)
    with Image.open(uploaded_file) as raw_img:
        rgb = _to_rgb(raw_img)

    main_img = rgb.copy()
    main_img.thumbnail(MAIN_MAX_DIMENSIONS, Image.Resampling.LANCZOS)
    main_buf = io.BytesIO()
    main_img.save(main_buf, format="JPEG", quality=85, optimize=True)

    thumb_img = ImageOps.fit(rgb, THUMB_DIMENSIONS, method=Image.Resampling.LANCZOS)
    thumb_buf = io.BytesIO()
    thumb_img.save(thumb_buf, format="JPEG", quality=82, optimize=True)

    token = uuid.uuid4().hex
    uploaded_file.seek(0)
    return (
        ContentFile(main_buf.getvalue(), name=f"{token}.jpg"),
        ContentFile(thumb_buf.getvalue(), name=f"{token}_thumb.jpg"),
    )
