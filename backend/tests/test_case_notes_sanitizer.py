import pytest

from app.services.case_notes_sanitizer import sanitize_case_note


def test_removes_script_content_and_escapes_remaining_html():
    result = sanitize_case_note(
        '<p>Review <b>payment</b></p><script>alert(1)</script>'
        '<img src=x onerror="alert(2)">'
    )

    assert "alert(1)" not in result["text"]
    assert "onerror" not in result["safe_html"]
    assert "<img" not in result["safe_html"]
    assert "&lt;b&gt;payment&lt;/b&gt;" not in result["safe_html"]
    assert "Review payment" in result["text"]


def test_neutralizes_javascript_urls_and_extracts_deduplicated_references():
    result = sanitize_case_note(
        'Contact @Officer.One and @officer.one. See #INC-42 and inc-42. '
        '[open](javascript:alert(1))'
    )

    assert result["mentions"] == ["Officer.One"]
    assert result["incident_references"] == ["INC-42"]
    assert "javascript:" not in result["text"].lower()
    assert "unsafe URL removed" in result["text"]


def test_suppresses_style_and_embedded_content():
    result = sanitize_case_note(
        '<style>body { background: url(javascript:bad) }</style>'
        '<iframe>embedded secret</iframe>Visible text'
    )

    assert result["text"] == "Visible text"
    assert result["safe_html"] == "Visible text"


def test_rejects_non_string_and_overlong_notes():
    with pytest.raises(TypeError):
        sanitize_case_note(None)
    with pytest.raises(ValueError, match="character limit"):
        sanitize_case_note("x" * 11, max_length=10)
