import io
import unittest

from PIL import Image

from app.services.currency_scan import analyze_currency_image


def scan(image):
    data = io.BytesIO()
    image.save(data, format="PNG")
    return analyze_currency_image(data.getvalue())


class SharpnessTests(unittest.TestCase):
    def test_flat_photos_have_no_edge_response(self):
        for size in ((100, 50), (900, 450), (2, 12), (1, 1)):
            with self.subTest(size=size):
                result = scan(Image.new("L", size, 200))
                self.assertEqual(result["signals"]["sharpness_variance"], 0.0)
                self.assertFalse(result["quality_checks"]["sharpness_acceptable"])

    def test_interior_detail_still_counts(self):
        image = Image.new("L", (100, 50), 30)
        for x in range(5, 96, 5):
            image.paste(220, (x, 5, x + 1, 45))
        self.assertTrue(scan(image)["quality_checks"]["sharpness_acceptable"])
