"""Tell whether two pictures show the same thing.

A picture exported from Odoo (a smaller copy, recompressed when the file is
saved again by Excel or WPS) and imported back is not written again: their
bytes differ, not what they show. Each picture is reduced to 16 x 16 pixels on
a white background, and the two are the same when their pixels are close and
their shapes alike: a product in another colour, or seen from another side, is
another picture.
"""

import io

from PIL import Image, ImageOps

SIDE = 16
TOLERANCE = 6  # mean difference of the channels, out of 255
RATIO_TOLERANCE = 0.03


def signature(data):
    """``(width / height, pixels)`` of a picture, or ``None`` when it can't be read."""
    if not data:
        return None
    try:
        with Image.open(io.BytesIO(bytes(data))) as image:
            image = ImageOps.exif_transpose(image)
            width, height = image.size
            if not width or not height:
                return None
            rgba = image.convert("RGBA")
            flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            flat.alpha_composite(rgba)
            small = flat.convert("RGB").resize((SIDE, SIDE), Image.Resampling.BOX)
            return width / height, small.tobytes()
    except (ValueError, OSError, Image.DecompressionBombError):
        return None


def same(first, second):
    """Whether two signatures are those of the same picture."""
    if not first or not second:
        return False
    if abs(first[0] - second[0]) > RATIO_TOLERANCE * max(first[0], second[0]):
        return False
    pixels_a, pixels_b = first[1], second[1]
    return sum(abs(a - b) for a, b in zip(pixels_a, pixels_b)) / len(pixels_a) <= TOLERANCE
