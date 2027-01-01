"""Fuzzy handle matching and homoglyph lookalike scoring against official-handle registries.

Normalizes Unicode (NFKC), folds common Cyrillic/digit confusables, and computes
normalized Levenshtein similarity. Similarity signals are deterministic indicators
and do not alone establish verified impersonation.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

CONFUSABLE_MAP = str.maketrans(
    {
        "0": "o",
        "1": "l",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "\u0430": "a",  # Cyrillic a
        "\u0435": "e",  # Cyrillic e
        "\u043e": "o",  # Cyrillic o
        "\u0440": "p",  # Cyrillic p
        "\u0441": "c",  # Cyrillic c
        "\u0445": "x",  # Cyrillic x
        "\u0456": "i",  # Cyrillic i
    }
)

DEFAULT_OFFICIAL_REGISTRY: list[dict[str, str]] = [
    {"entity": "Cyber Crime Helpline (I4C)", "handle": "@cyberdost", "platform": "x"},
    {"entity": "Reserve Bank of India", "handle": "@rbi", "platform": "x"},
    {"entity": "RBI Says", "handle": "@rbisays", "platform": "x"},
    {"entity": "Central Bureau of Investigation", "handle": "@cbi_india", "platform": "x"},
    {"entity": "Delhi Police", "handle": "@delhipolice", "platform": "x"},
    {"entity": "Mumbai Police", "handle": "@mumbaipolice", "platform": "x"},
    {"entity": "CERT-In", "handle": "@indiacert", "platform": "x"},
    {"entity": "State Bank of India", "handle": "@theofficialsbi", "platform": "x"},
]


def _normalize_handle(handle: str) -> tuple[str, bool, bool]:
    raw = (handle or "").strip().lstrip("@")
    nfkc = unicodedata.normalize("NFKC", raw).lower()
    stripped = re.sub(r"[._\-\s]+", "", nfkc)
    folded = stripped.translate(CONFUSABLE_MAP)
    used_homoglyph = folded != stripped
    used_separator_variant = stripped != nfkc
    return folded, used_homoglyph, used_separator_variant


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def score_official_handle_lookalike(
    suspect_handle: str,
    *,
    registry: list[dict[str, str]] | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    """Compare `suspect_handle` against an official-handle registry for exact or lookalike matches."""
    raw_suspect = (suspect_handle or "").strip()
    if not raw_suspect:
        raise ValueError("suspect_handle is required.")

    norm_suspect, used_homoglyph, used_sep_variant = _normalize_handle(raw_suspect)
    if not norm_suspect:
        raise ValueError("suspect_handle contains no valid handle characters.")

    clean_suspect_exact = unicodedata.normalize("NFKC", raw_suspect.lstrip("@")).lower()
    entries = registry if registry is not None else DEFAULT_OFFICIAL_REGISTRY
    target_platform = (platform or "").strip().lower() or None

    candidates: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ent_platform = str(entry.get("platform") or "").strip().lower()
        if target_platform and ent_platform and ent_platform != target_platform:
            continue
        official_handle = str(entry.get("handle") or "").strip()
        entity_name = str(entry.get("entity") or "").strip()
        if not official_handle or not entity_name:
            continue

        clean_official_exact = unicodedata.normalize("NFKC", official_handle.lstrip("@")).lower()
        norm_official, _, _ = _normalize_handle(official_handle)
        if not norm_official:
            continue

        exact = clean_suspect_exact == clean_official_exact
        if exact:
            similarity = 1.0
            distance = 0
        else:
            distance = _levenshtein(norm_suspect, norm_official)
            max_len = max(len(norm_suspect), len(norm_official), 1)
            similarity = round(1.0 - (distance / max_len), 4)

        signals: list[str] = []
        if not exact and norm_suspect == norm_official:
            signals.append("homoglyph_or_separator_spoof")
        elif not exact and distance == 1:
            signals.append("single_char_typosquat")
        elif not exact and distance == 2 and similarity >= 0.72:
            signals.append("near_edit_lookalike")
        if used_homoglyph and not exact:
            signals.append("contains_confusable_characters")
        if used_sep_variant and not exact:
            signals.append("punctuation_variation")

        candidates.append(
            {
                "entity": entity_name,
                "official_handle": official_handle,
                "platform": ent_platform or "any",
                "exact_match": exact,
                "edit_distance": distance,
                "similarity_score": similarity,
                "signals": signals,
            }
        )

    candidates.sort(key=lambda c: (-int(c["exact_match"]), -c["similarity_score"], c["official_handle"]))
    best = candidates[0] if candidates else None

    if best is None:
        verdict = "no_match"
        risk_band = "low"
    elif best["exact_match"]:
        verdict = "official_exact"
        risk_band = "none"
    elif best["similarity_score"] >= 0.78 or "homoglyph_or_separator_spoof" in best["signals"]:
        verdict = "high_risk_lookalike"
        risk_band = "high"
    elif best["similarity_score"] >= 0.62:
        verdict = "moderate_similarity"
        risk_band = "medium"
    else:
        verdict = "no_match"
        risk_band = "low"

    return {
        "suspect_handle": raw_suspect,
        "verdict": verdict,
        "risk_band": risk_band,
        "best_match": best,
        "matches": [c for c in candidates if c["exact_match"] or c["similarity_score"] >= 0.62][:5],
        "assessment_note": (
            "Handle similarity scores are deterministic triage indicators only and do not "
            "alone prove impersonation without corroborating account evidence."
        ),
    }
