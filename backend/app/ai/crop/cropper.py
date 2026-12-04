import io
import logging

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)


def crop_image_bbox(
    image_bytes: bytes,
    bbox: list[float],
    padding_percent: float = 0.02,
    output_format: str = "JPEG",
    quality: int = 90,
) -> bytes:
    """
    Crops an image given bounding box coordinates [xmin, ymin, xmax, ymax].
    Applies EXIF orientation normalization (matching OpenCV/MMDetection coordinate space),
    clamps within image boundaries, and handles RGB conversion.
    Returns the cropped image bytes without EXIF metadata.
    """
    with Image.open(io.BytesIO(image_bytes)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        # Convert image to RGB if needed (handles RGBA, P, CMYK, etc.)
        if img.mode != "RGB":
            img = img.convert("RGB")

        img_w, img_h = img.size

        xmin, ymin, xmax, ymax = bbox

        # Optional subtle padding (default 2%)
        w = xmax - xmin
        h = ymax - ymin
        pad_x = w * padding_percent
        pad_y = h * padding_percent

        box_left = max(0, int(round(xmin - pad_x)))
        box_top = max(0, int(round(ymin - pad_y)))
        box_right = min(img_w, int(round(xmax + pad_x)))
        box_bottom = min(img_h, int(round(ymax + pad_y)))

        # Sanity check
        if box_right <= box_left or box_bottom <= box_top:
            logger.warning(
                "Invalid crop box [%s, %s, %s, %s] for image size %s",
                box_left,
                box_top,
                box_right,
                box_bottom,
                img.size,
            )
            box_left, box_top = 0, 0
            box_right, box_bottom = img_w, img_h

        cropped = img.crop((box_left, box_top, box_right, box_bottom))

        output_buf = io.BytesIO()
        cropped.save(output_buf, format=output_format, quality=quality)
        return output_buf.getvalue()
