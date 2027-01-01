"""Safe static PDF metadata, timestamp, and font-consistency inspector.

Parses bounded raw PDF bytes using regular expressions only — never executes
embedded scripts or objects. Metadata findings are indicators only and do not
alone establish document authenticity or deliberate forgery.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

MAX_PDF_BYTES = 10 * 1024 * 1024

_META_FIELD_RE = {
    "producer": re.compile(rb"/Producer\s*\(([^()]{0,200})\)"),
    "creator": re.compile(rb"/Creator\s*\(([^()]{0,200})\)"),
    "creation_date": re.compile(rb"/CreationDate\s*\(([^()]{0,64})\)"),
    "mod_date": re.compile(rb"/ModDate\s*\(([^()]{0,64})\)"),
}
_BASEFONT_RE = re.compile(rb"/BaseFont\s*/([A-Za-z0-9_+\-]{1,80})")
_PDF_DATE_RE = re.compile(r"D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?")

CONSUMER_EDITOR_SIGNATURES = (
    "canva",
    "photoshop",
    "ilovepdf",
    "sejda",
    "smallpdf",
    "picsart",
    "wps",
    "pdfescape",
)


def _decode_pdf_str(raw: bytes) -> str:
    return raw.decode("latin-1", errors="replace").strip()


def _parse_pdf_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    m = _PDF_DATE_RE.search(raw)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2) or 1)
    day = int(m.group(3) or 1)
    hour = int(m.group(4) or 0)
    minute = int(m.group(5) or 0)
    second = int(m.group(6) or 0)
    try:
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None


def inspect_pdf_metadata(
    pdf_bytes: bytes,
    *,
    purported_government: bool = True,
) -> dict[str, Any]:
    """Inspect bounded PDF bytes for metadata, timestamp, font, and active-content anomalies."""
    if not pdf_bytes:
        raise ValueError("PDF payload is empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds maximum allowed size ({MAX_PDF_BYTES} bytes).")
    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded file does not have a valid PDF header.")

    meta: dict[str, str | None] = {}
    for key, pattern in _META_FIELD_RE.items():
        match = pattern.search(pdf_bytes)
        meta[key] = _decode_pdf_str(match.group(1)) if match else None

    fonts = sorted({_decode_pdf_str(m.group(1)) for m in _BASEFONT_RE.finditer(pdf_bytes)})
    has_js = bool(re.search(rb"/(?:JavaScript|JS)\b", pdf_bytes))
    has_embedded_files = bool(re.search(rb"/EmbeddedFiles\b", pdf_bytes))

    indicators: list[dict[str, Any]] = []
    score = 0

    editor_text = f"{meta.get('producer') or ''} {meta.get('creator') or ''}".lower()
    matched_editors = [sig for sig in CONSUMER_EDITOR_SIGNATURES if sig in editor_text]
    if matched_editors and purported_government:
        score += 40
        indicators.append(
            {
                "type": "consumer_editor_signature",
                "severity": "high",
                "detail": f"Purported official notice lists consumer PDF editor(s): {', '.join(matched_editors)}.",
            }
        )

    c_dt = _parse_pdf_date(meta.get("creation_date"))
    m_dt = _parse_pdf_date(meta.get("mod_date"))
    if c_dt and m_dt:
        if m_dt < c_dt:
            score += 30
            indicators.append(
                {
                    "type": "mod_date_precedes_creation_date",
                    "severity": "high",
                    "detail": "PDF ModDate is earlier than CreationDate.",
                }
            )
        elif (m_dt - c_dt).total_seconds() > 86400:
            score += 15
            indicators.append(
                {
                    "type": "post_creation_modification",
                    "severity": "medium",
                    "detail": "PDF was modified more than 24 hours after initial creation.",
                }
            )

    if len(fonts) >= 6:
        score += 15
        indicators.append(
            {
                "type": "font_inconsistency",
                "severity": "medium",
                "detail": f"Document declares {len(fonts)} distinct base fonts, which may indicate pasted edits.",
            }
        )

    if has_js:
        score += 25
        indicators.append(
            {
                "type": "embedded_javascript",
                "severity": "high",
                "detail": "PDF contains /JavaScript or /JS object markers.",
            }
        )

    if has_embedded_files:
        score += 10
        indicators.append(
            {
                "type": "embedded_files",
                "severity": "low",
                "detail": "PDF contains /EmbeddedFiles markers.",
            }
        )

    final_score = min(100, score)
    risk_band = "high" if final_score >= 50 else ("medium" if final_score >= 20 else "low")

    return {
        "risk_score": final_score,
        "risk_band": risk_band,
        "extracted_metadata": meta,
        "fonts_detected": fonts,
        "has_javascript": has_js,
        "has_embedded_files": has_embedded_files,
        "indicators": indicators,
        "assessment_note": (
            "PDF metadata and font anomalies are forensic indicators only; consistent metadata "
            "does not prove document authenticity."
        ),
    }
