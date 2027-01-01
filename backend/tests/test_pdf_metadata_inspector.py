import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.pdf_metadata_inspector import inspect_pdf_metadata  # noqa: E402


def test_forged_government_pdf_triggers_metadata_and_timestamp_warnings():
    forged = (
        b"%PDF-1.7\n"
        b"<< /Producer (Canva) /Creator (iLovePDF) "
        b"/CreationDate (D:20261220120000Z) /ModDate (D:20261210100000Z) >>\n"
        b"/BaseFont /Arial /BaseFont /Times /BaseFont /Courier "
        b"/BaseFont /Verdana /BaseFont /Tahoma /BaseFont /Calibri\n"
        b"%%EOF"
    )
    res = inspect_pdf_metadata(forged, purported_government=True)
    assert res["risk_band"] == "high"
    types = {i["type"] for i in res["indicators"]}
    assert "consumer_editor_signature" in types
    assert "mod_date_precedes_creation_date" in types
    assert "font_inconsistency" in types


def test_clean_pdf_and_non_pdf_rejection():
    clean = (
        b"%PDF-1.7\n"
        b"<< /Producer (OfficialGovRenderer) /CreationDate (D:20261220120000Z) "
        b"/ModDate (D:20261220120000Z) >>\n/BaseFont /NotoSans\n%%EOF"
    )
    res = inspect_pdf_metadata(clean)
    assert res["risk_band"] == "low"
    assert res["indicators"] == []

    with pytest.raises(ValueError, match="PDF header"):
        inspect_pdf_metadata(b"not a pdf")
