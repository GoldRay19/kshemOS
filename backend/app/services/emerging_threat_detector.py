"""Emerging scam pattern and statistical surge detection."""

from __future__ import annotations

from collections import Counter
from typing import Any


def detect_emerging_threats(
    recent_incidents: list[dict[str, Any]],
    baseline_incidents: list[dict[str, Any]],
    *,
    growth_ratio_threshold: float = 1.5,
    min_recent_count: int = 2,
) -> list[dict[str, Any]]:
    """Detect emerging scam categories/channels using configurable statistical thresholds."""
    recent_counts = Counter(
        (str(i.get("category") or "unknown").lower(), str(i.get("channel") or "unknown").lower())
        for i in recent_incidents
    )
    baseline_counts = Counter(
        (str(i.get("category") or "unknown").lower(), str(i.get("channel") or "unknown").lower())
        for i in baseline_incidents
    )

    findings: list[dict[str, Any]] = []
    for (category, channel), r_count in sorted(recent_counts.items()):
        if r_count < min_recent_count:
            continue
        b_count = baseline_counts.get((category, channel), 0)
        if b_count == 0:
            findings.append(
                {
                    "threat_id": f"emg-{category}-{channel}",
                    "category": category,
                    "channel": channel,
                    "classification": "newly_emerging_pattern",
                    "recent_count": r_count,
                    "baseline_count": 0,
                    "growth_ratio": None,
                    "explanation": f"Observed {r_count} recent incident(s) for ({category}, {channel}) with zero baseline occurrences.",
                }
            )
        else:
            ratio = round(r_count / float(b_count), 2)
            if ratio >= growth_ratio_threshold:
                findings.append(
                    {
                        "threat_id": f"emg-{category}-{channel}",
                        "category": category,
                        "channel": channel,
                        "classification": "unusual_surge",
                        "recent_count": r_count,
                        "baseline_count": b_count,
                        "growth_ratio": ratio,
                        "explanation": f"Incident count increased {ratio}x ({b_count} -> {r_count}, threshold: {growth_ratio_threshold}x).",
                    }
                )
    return findings
