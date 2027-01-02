"""Sanitize officer case notes and extract references for safe previews."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any

MAX_NOTE_LENGTH = 10_000
_BLOCKED_CONTENT_TAGS = {"script", "style", "iframe", "object", "embed", "svg", "math"}
_MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9][A-Za-z0-9_.-]{0,63})")
_INCIDENT_RE = re.compile(r"(?<![A-Za-z0-9])#?(INC-[A-Za-z0-9][A-Za-z0-9_-]{0,63})", re.IGNORECASE)
_UNSAFE_SCHEME_RE = re.compile(r"\b(?:javascript|vbscript|data)\s*:", re.IGNORECASE)


class _VisibleTextParser(HTMLParser):
    """Extract visible text while dropping executable/embed content entirely."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._blocked_depth = 0
        self._blocked_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if self._blocked_depth:
            if lowered in _BLOCKED_CONTENT_TAGS:
                self._blocked_stack.append(lowered)
                self._blocked_depth += 1
            return
        if lowered in _BLOCKED_CONTENT_TAGS:
            self._blocked_stack = [lowered]
            self._blocked_depth = 1
            return
        if lowered in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "blockquote"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if self._blocked_depth:
            if lowered in self._blocked_stack:
                self._blocked_stack.pop()
                self._blocked_depth -= 1
            return
        if lowered in {"p", "div", "li", "tr", "h1", "h2", "h3", "blockquote"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._blocked_depth:
            self.parts.append(data)


def _visible_text(note: str) -> str:
    parser = _VisibleTextParser()
    try:
        parser.feed(note)
        parser.close()
        text = "".join(parser.parts)
    except Exception:
        # Fail closed: malformed input must not be returned as markup.
        text = re.sub(r"<[^>]*>", " ", note)
    text = html.unescape(text)
    text = _UNSAFE_SCHEME_RE.sub("[unsafe URL removed]", text)
    return re.sub(r"\s+", " ", text).strip()


def sanitize_case_note(note: str, *, max_length: int = MAX_NOTE_LENGTH) -> dict[str, Any]:
    """Return escaped plain text plus deduplicated officer/incident references.

    All markup is reduced to visible text and then HTML-escaped. This deliberately
    does not preserve user-provided HTML or attributes (including event handlers).
    """
    if not isinstance(note, str):
        raise TypeError("case note must be a string")
    if not isinstance(max_length, int) or max_length < 1:
        raise ValueError("max_length must be a positive integer")
    if len(note) > max_length:
        raise ValueError(f"case note exceeds the {max_length} character limit")

    text = _visible_text(note)
    mentions: list[str] = []
    seen_mentions: set[str] = set()
    for match in _MENTION_RE.finditer(text):
        mention = match.group(1)
        key = mention.casefold()
        if key not in seen_mentions:
            mentions.append(mention)
            seen_mentions.add(key)

    incidents: list[str] = []
    seen_incidents: set[str] = set()
    for match in _INCIDENT_RE.finditer(text):
        incident = match.group(1).upper()
        key = incident.casefold()
        if key not in seen_incidents:
            incidents.append(incident)
            seen_incidents.add(key)

    return {
        "text": text,
        "safe_html": html.escape(text, quote=True),
        "mentions": mentions,
        "incident_references": incidents,
        "length": len(text),
    }
