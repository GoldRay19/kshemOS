import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.official_handle_lookalike import score_official_handle_lookalike  # noqa: E402


def test_flags_typosquat_and_homoglyph_lookalikes():
    typo = score_official_handle_lookalike("@cyberd0st")
    assert typo["verdict"] == "high_risk_lookalike"
    assert typo["best_match"]["official_handle"] == "@cyberdost"
    assert "homoglyph_or_separator_spoof" in typo["best_match"]["signals"]

    cyrillic = score_official_handle_lookalike("@rb\u0456")
    assert cyrillic["verdict"] == "high_risk_lookalike"
    assert cyrillic["best_match"]["entity"] == "Reserve Bank of India"

    sep = score_official_handle_lookalike("@cbi..india")
    assert sep["verdict"] == "high_risk_lookalike"
    assert sep["best_match"]["official_handle"] == "@cbi_india"


def test_exact_official_and_unrelated_handles():
    exact = score_official_handle_lookalike("@CyberDost")
    assert exact["verdict"] == "official_exact"
    assert exact["risk_band"] == "none"

    unrelated = score_official_handle_lookalike("@baking_with_maya")
    assert unrelated["verdict"] == "no_match"
    assert unrelated["risk_band"] == "low"

    with pytest.raises(ValueError):
        score_official_handle_lookalike("   ")
