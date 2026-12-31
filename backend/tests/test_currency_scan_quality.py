"""Focused unit tests for extended currency_scan image-quality checks."""

import io
import math

import numpy as np
from PIL import Image

from app.services.currency_scan import analyze_currency_image


def _to_png_bytes(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8)).save(buf, format="PNG")
    return buf.getvalue()


def test_glare_hotspot_image_is_flagged_with_guidance():
    arr = np.full((300, 600, 3), 120, dtype=np.uint8)
    # Create a large blown-out white flash region (>12% of pixels)
    arr[50:220, 150:450, :] = 255
    result = analyze_currency_image(_to_png_bytes(arr))

    assert result["verdict"] == "inconclusive"
    assert result["quality_checks"]["no_glare_hotspots"] is False
    assert result["signals"]["overexposed_ratio"] > 0.12
    assert any("glare" in tip.lower() for tip in result["recapture_guidance"])


def test_extreme_aspect_ratio_crop_is_flagged():
    arr = np.full((100, 600, 3), 128, dtype=np.uint8)
    result = analyze_currency_image(_to_png_bytes(arr))

    assert result["quality_checks"]["aspect_ratio_plausible"] is False
    assert result["signals"]["aspect_ratio"] == 6.0


def test_tiny_image_returns_finite_signals():
    arr = np.full((1, 1, 3), 100, dtype=np.uint8)
    result = analyze_currency_image(_to_png_bytes(arr))

    for val in result["signals"].values():
        if isinstance(val, float):
            assert math.isfinite(val)


def test_transparent_texture_cannot_pass_photo_quality_checks():
    pixels = np.full((600, 1200, 4), 128, dtype=np.uint8)
    noise = np.random.default_rng(7).integers(40, 216, (480, 1040), dtype=np.uint8)
    pixels[60:-60, 80:-80, :3] = noise[..., None]
    pixels[..., 3] = 0
    hidden = analyze_currency_image(_to_png_bytes(pixels))
    assert hidden["quality_status"] == "needs_retake"
    assert hidden["recapture_guidance"]
    assert hidden["verdict"] == "inconclusive"

    pixels[..., 3] = 255
    opaque = analyze_currency_image(_to_png_bytes(pixels))
    assert opaque["quality_status"] == "acceptable"
    assert opaque == analyze_currency_image(_to_png_bytes(pixels[..., :3]))


def test_partial_alpha_matches_visible_rgb_on_white():
    rgba = np.full((40, 80, 4), (15, 75, 135, 85), dtype=np.uint8)
    visible = np.full((40, 80, 3), (175, 195, 215), dtype=np.uint8)
    assert analyze_currency_image(_to_png_bytes(rgba)) == analyze_currency_image(
        _to_png_bytes(visible)
    )


def test_palette_transparency_is_respected():
    image = Image.new("P", (80, 40), 0)
    image.putpalette([12, 34, 56])
    buf = io.BytesIO()
    image.save(buf, format="PNG", transparency=0)
    result = analyze_currency_image(buf.getvalue())
    assert result["signals"]["mean_brightness"] == 255
