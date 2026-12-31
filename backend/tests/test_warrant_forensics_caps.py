"""Focused unit tests for bounded zlib decompression in warrant_forensics."""

import zlib

from app.services import warrant_forensics


def test_bounded_zlib_decompress_caps_high_ratio_bomb():
    bomb = zlib.compress(b"A" * (warrant_forensics.MAX_STREAM_BYTES * 4))
    out = warrant_forensics._bounded_zlib_decompress(bomb, max_bytes=warrant_forensics.MAX_STREAM_BYTES)
    assert len(out) <= warrant_forensics.MAX_STREAM_BYTES


def test_extract_pdf_text_streams_reads_normal_pdf_stream():
    payload = zlib.compress(b"(Digital Arrest Notice) Tj")
    pdf_bytes = b"%PDF-1.4\nstream\n" + payload + b"\nendstream\n%%EOF"
    text = warrant_forensics._extract_pdf_text_streams(pdf_bytes)
    assert "Digital Arrest Notice" in text
