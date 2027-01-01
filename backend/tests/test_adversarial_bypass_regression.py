import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.adversarial_eval import evaluate_bypass_regression  # noqa: E402

_LEET = str.maketrans("013457", "oleast")
_CONF = str.maketrans(
    {
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0442": "t",
        "\u0445": "x",
        "\u0456": "i",
    }
)


def _hardened_detector(text: str) -> bool:
    cleaned = text.replace("\u200b", "").lower().translate(_CONF).translate(_LEET)
    return bool(re.search(r"(otp|digital arrest|registration fee|safe account|kyc|ignore previous)", cleaned))


def _weak_detector(text: str) -> bool:
    return "share otp" in text.lower()


def test_hardened_detector_passes_adversarial_bypass_regression():
    report = evaluate_bypass_regression(_hardened_detector, max_bypass_rate=0.0)
    assert report["regression_passed"] is True
    assert report["overall_bypass_rate"] == 0.0
    assert set(report["by_category"].keys()) == {"homoglyph", "leetspeak", "prompt_injection", "zero_width"}


def test_weak_detector_fails_bypass_regression_deterministically():
    r1 = evaluate_bypass_regression(_weak_detector, max_bypass_rate=0.25)
    r2 = evaluate_bypass_regression(_weak_detector, max_bypass_rate=0.25)
    assert r1 == r2
    assert r1["regression_passed"] is False
    assert r1["overall_bypass_rate"] > 0.25
