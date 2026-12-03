import io

from PIL import Image, ImageDraw

from odoo.tests import BaseCase, tagged

from ..tools import pictures


def drawing(background=(255, 255, 255), shape=(200, 30, 30), size=(300, 200), box=(60, 40, 200, 160), fmt="PNG",
            quality=90, mode="RGB"):
    image = Image.new(mode, size, background)
    ImageDraw.Draw(image).ellipse(box, fill=shape)
    out = io.BytesIO()
    image.save(out, fmt, **({"quality": quality} if fmt == "JPEG" else {}))
    return out.getvalue()


def smaller(data, size, fmt="JPEG", quality=70):
    image = Image.open(io.BytesIO(data)).convert("RGB").resize(size)
    out = io.BytesIO()
    image.save(out, fmt, quality=quality)
    return out.getvalue()


@tagged("post_install", "-at_install")
class TestPictures(BaseCase):
    """A picture and its smaller copy show the same thing; a product in another
    colour or seen from another side is another picture."""

    def same(self, first, second):
        return pictures.same(pictures.signature(first), pictures.signature(second))

    def test_copies_are_the_same_picture(self):
        original = drawing()
        self.assertTrue(self.same(original, original))
        self.assertTrue(self.same(original, smaller(original, (150, 100))), "a smaller copy, in JPEG")
        self.assertTrue(self.same(original, smaller(original, (60, 40), quality=40)), "a small, poor copy")
        self.assertTrue(self.same(original, smaller(original, (151, 100), fmt="PNG")))

    def test_other_pictures(self):
        original = drawing()
        self.assertFalse(self.same(original, drawing(shape=(30, 30, 200))), "the product in another colour")
        self.assertFalse(self.same(original, drawing(box=(120, 40, 260, 160))), "seen from another side")
        self.assertFalse(self.same(original, drawing(size=(200, 200), box=(30, 40, 170, 160))),
                         "another shape of picture")
        self.assertFalse(self.same(original, drawing(background=(235, 235, 235))), "another background")

    def test_transparency_and_unreadable_pictures(self):
        transparent = drawing(background=(0, 0, 0, 0), shape=(200, 30, 30, 255), mode="RGBA")
        self.assertTrue(self.same(transparent, drawing()), "a transparent background is white")
        self.assertIsNone(pictures.signature(b"<svg xmlns='http://www.w3.org/2000/svg'/>"))
        self.assertIsNone(pictures.signature(b""))
        self.assertFalse(pictures.same(None, pictures.signature(drawing())))
