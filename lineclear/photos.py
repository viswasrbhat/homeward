"""Photos from customers. Each one is drawn again as a plain JPEG before it is kept.

That leaves out what a phone writes into a file, such as where the photo was taken, and anything hidden in it.
"""

from io import BytesIO

from PIL import Image, ImageOps

MOST_BYTES = 8_000_000
MOST_PIXELS = 50_000_000  # a small file can unpack into a huge picture
SIDE = 1280


def clean(data: bytes) -> bytes:
    """The photo as a JPEG of a sensible size. ValueError if it is not a photo."""
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as photo:
            if photo.width * photo.height > MOST_PIXELS:
                raise ValueError("too many pixels")
            photo.draft("RGB", (SIDE, SIDE))
            photo = ImageOps.exif_transpose(photo).convert("RGB")
            photo.thumbnail((SIDE, SIDE))
            out = BytesIO()
            photo.save(out, "JPEG", quality=82, optimize=True)
            return out.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("not a photo") from error
