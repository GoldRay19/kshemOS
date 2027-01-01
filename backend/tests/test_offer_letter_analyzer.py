import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.offer_letter_analyzer import analyze_offer_letter_patterns  # noqa: E402


def test_fee_demand_webmail_and_high_salary_score_high_risk():
    res = analyze_offer_letter_patterns(
        offer_text=(
            "Congratulations! Guaranteed selection. Pay registration fee and refundable deposit "
            "immediately to hr.desk@ybl. Offer expires in 2 hours."
        ),
        recruiter_email="hiring.team@gmail.com",
        company_domain="acme-corp.com",
        monthly_salary_inr=250000,
        experience_years=0,
    )
    assert res["risk_band"] == "high"
    assert res["risk_score"] >= 80
    flag_types = {f["type"] for f in res["red_flags"]}
    assert {
        "upfront_fee_demand",
        "urgency_pressure",
        "personal_upi_fee_channel",
        "free_webmail_recruiter",
        "unrealistic_salary_ratio",
    } <= flag_types


def test_legitimate_offer_letter_scores_low():
    res = analyze_offer_letter_patterns(
        offer_text="We are pleased to offer you the Software Engineer role starting next month.",
        recruiter_email="talent@acme-corp.com",
        company_domain="acme-corp.com",
        monthly_salary_inr=85000,
        experience_years=2,
    )
    assert res["risk_band"] == "low"
    assert res["risk_score"] == 0
    assert res["red_flags"] == []
