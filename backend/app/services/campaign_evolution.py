"""Campaign variant grouping and evolution history tracking."""

from __future__ import annotations

import re
from typing import Any

_STOPWORDS = {"the", "and", "for", "with", "your", "this", "that", "from", "you", "are", "have", "will"}


def _tokenize(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    return {t for t in tokens if t not in _STOPWORDS}


def script_similarity(a: str, b: str) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 3)


def group_campaign_variants(
    incidents: list[dict[str, Any]],
    *,
    similarity_threshold: float = 0.35,
) -> list[dict[str, Any]]:
    """Group historical incidents into evolving scam campaigns using deterministic similarity."""
    sorted_inc = sorted(incidents, key=lambda x: str(x.get("timestamp") or ""))
    campaigns: list[dict[str, Any]] = []

    for inc in sorted_inc:
        category = str(inc.get("category") or "unknown").lower()
        script = str(inc.get("script") or inc.get("summary") or "")
        org = str(inc.get("impersonated_org") or "").strip()
        channel = str(inc.get("channel") or "unknown").strip().lower()
        domains = sorted({str(d).lower() for d in (inc.get("domains") or []) if d})
        payment_ids = sorted({str(p).lower() for p in (inc.get("payment_ids") or []) if p})

        best_camp = None
        best_sim = 0.0
        for camp in campaigns:
            if camp["category"] != category:
                continue
            sim = script_similarity(camp["_representative_script"], script)
            if org and org.lower() in {o.lower() for o in camp["impersonated_orgs"]}:
                sim = min(1.0, sim + 0.25)
            if sim > best_sim:
                best_sim = sim
                best_camp = camp

        if best_camp is not None and best_sim >= similarity_threshold:
            cid = best_camp["campaign_id"]
            if org and org not in best_camp["impersonated_orgs"]:
                best_camp["impersonated_orgs"].append(org)
            if channel not in best_camp["channels"]:
                best_camp["channels"].append(channel)
            for d in domains:
                if d not in best_camp["shared_domains"]:
                    best_camp["shared_domains"].append(d)
            for p in payment_ids:
                if p not in best_camp["shared_payment_ids"]:
                    best_camp["shared_payment_ids"].append(p)
            best_camp["incident_count"] += 1
            best_camp["last_seen"] = inc.get("timestamp")
            best_camp["evolution_history"].append(
                {
                    "incident_id": inc.get("incident_id"),
                    "timestamp": inc.get("timestamp"),
                    "channel": channel,
                    "impersonated_org": org or None,
                    "domains": domains,
                    "similarity_to_origin": round(best_sim, 3),
                    "confidence": round(min(1.0, 0.5 + best_sim * 0.5), 3),
                }
            )
            best_camp["confidence"] = round(
                sum(e["confidence"] for e in best_camp["evolution_history"]) / len(best_camp["evolution_history"]),
                3,
            )
        else:
            cid = f"camp-{len(campaigns) + 1:03d}"
            campaigns.append(
                {
                    "campaign_id": cid,
                    "category": category,
                    "impersonated_orgs": [org] if org else [],
                    "channels": [channel],
                    "shared_domains": list(domains),
                    "shared_payment_ids": list(payment_ids),
                    "region": inc.get("region") or "Unknown",
                    "language": inc.get("language") or "en",
                    "incident_count": 1,
                    "first_seen": inc.get("timestamp"),
                    "last_seen": inc.get("timestamp"),
                    "confidence": 0.6,
                    "evolution_history": [
                        {
                            "incident_id": inc.get("incident_id"),
                            "timestamp": inc.get("timestamp"),
                            "channel": channel,
                            "impersonated_org": org or None,
                            "domains": domains,
                            "similarity_to_origin": 1.0,
                            "confidence": 0.6,
                        }
                    ],
                    "_representative_script": script,
                }
            )

    for c in campaigns:
        c.pop("_representative_script", None)
    return campaigns
