"""Structured offer-letter and recruitment fee-demand pattern analyzer.

Scores upfront fee demands, free-webmail recruiter domains, urgency cues, and
unrealistic salary-to-experience ratios. Separates observed cues from inferred risk
and never classifies an offer as fraudulent from a single isolated keyword.
"""

from __future__ import annotations

import re
from typing import Any

FREE_WEBMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "yahoo.in",
    "outlook.com",
    "hotmail.com",
    "rediffmail.com",
    "proton.me",
    "protonmail.com",
}

FEE_DEMAND_RE = re.compile(
    r"\b(registration fee|training fee|security deposit|refundable deposit|laptop fee|"
    r"processing fee|verification fee|pay\s+(?:rs\.?|inr|₹)?\s*\d+|onboarding fee)\b",
    re.I,
)
URGENCY_RE = re.compile(
    r"\b(pay immediately|offer expires in \d+|limited slots|urgent joining|respond within \d+ hours|"
    r"confirm today or lose|guaranteed selection)\b",
    re.I,
)
UPI_PAYMENT_RE = re.compile(r"\b[a-zA-Z0-9._-]{2,64}@(?:ybl|okicici|okhdfcbank|okaxis|oksbi|paytm|ibl|axl|upi)\b", re.I)


def _extract_domain(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    return email.strip().lower().rsplit("@", 1)[-1]


def analyze_offer_letter_patterns(
    *,
    offer_text: str,
    recruiter_email: str | None = None,
    company_domain: str | None = None,
    monthly_salary_inr: float = 0.0,
    experience_years: float = 0.0,
) -> dict[str, Any]:
    """Analyze offer-letter text and metadata for recruitment-scam risk indicators."""
    text = (offer_text or "").strip()
    if not text:
        raise ValueError("offer_text is required.")

    red_flags: list[dict[str, Any]] = []
    score = 0

    fee_hits = sorted({m.group(0).lower() for m in FEE_DEMAND_RE.finditer(text)})
    if fee_hits:
        weight = 40 if len(fee_hits) >= 2 else 30
        score += weight
        red_flags.append(
            {
                "type": "upfront_fee_demand",
                "severity": "critical" if len(fee_hits) >= 2 else "high",
                "weight": weight,
                "evidence": fee_hits,
                "detail": "Offer references upfront registration, training, security, or processing fees.",
            }
        )

    urgency_hits = sorted({m.group(0).lower() for m in URGENCY_RE.finditer(text)})
    if urgency_hits:
        score += 18
        red_flags.append(
            {
                "type": "urgency_pressure",
                "severity": "medium",
                "weight": 18,
                "evidence": urgency_hits,
                "detail": "Offer contains high-pressure urgency or guaranteed-selection phrasing.",
            }
        )

    upi_hits = sorted({m.group(0).lower() for m in UPI_PAYMENT_RE.finditer(text)})
    if upi_hits and fee_hits:
        score += 20
        red_flags.append(
            {
                "type": "personal_upi_fee_channel",
                "severity": "high",
                "weight": 20,
                "evidence": upi_hits,
                "detail": "Fee demand references a direct UPI VPA.",
            }
        )

    rec_domain = _extract_domain(recruiter_email)
    comp_domain = (company_domain or "").strip().lower() or None
    if rec_domain:
        if rec_domain in FREE_WEBMAIL_DOMAINS:
            score += 20
            red_flags.append(
                {
                    "type": "free_webmail_recruiter",
                    "severity": "high",
                    "weight": 20,
                    "evidence": [rec_domain],
                    "detail": f"Recruiter uses a free webmail provider ({rec_domain}).",
                }
            )
        elif comp_domain and rec_domain != comp_domain and not rec_domain.endswith(f".{comp_domain}"):
            score += 16
            red_flags.append(
                {
                    "type": "domain_mismatch",
                    "severity": "medium",
                    "weight": 16,
                    "evidence": [rec_domain, comp_domain],
                    "detail": "Recruiter email domain does not match the stated company domain.",
                }
            )

    if monthly_salary_inr >= 150000 and experience_years <= 1.0:
        score += 18
        red_flags.append(
            {
                "type": "unrealistic_salary_ratio",
                "severity": "medium",
                "weight": 18,
                "evidence": [f"{monthly_salary_inr:.0f} INR/mo", f"{experience_years:.1f} yrs"],
                "detail": "Compensation appears unusually high relative to declared experience.",
            }
        )

    final_score = min(100, score)
    if final_score >= 60:
        risk_band = "high"
        guidance = (
            "Do NOT pay any registration, training, or deposit fee. Verify the opening directly on "
            "the company's official careers portal before sharing personal documents."
        )
    elif final_score >= 25:
        risk_band = "medium"
        guidance = "Independently confirm the recruiter's email domain and job requisition ID with the employer."
    else:
        risk_band = "low"
        guidance = "No strong fee-demand or impersonation indicators detected; still verify employer details before onboarding."

    return {
        "risk_score": final_score,
        "risk_band": risk_band,
        "red_flags": red_flags,
        "guidance": guidance,
        "assessment_note": (
            "Pattern scores are heuristic triage indicators only and do not verify official "
            "company registry records."
        ),
    }
