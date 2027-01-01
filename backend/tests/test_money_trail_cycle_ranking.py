import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.money_trail_cycle_ranking import analyze_money_trail_beneficiaries  # noqa: E402


def test_prunes_cycles_and_self_loops_and_ranks_terminal_sinks():
    transfers = [
        {"tx_id": "t1", "from_account": "VICTIM", "to_account": "MULE_A", "amount": 100000},
        {"tx_id": "t2", "from_account": "MULE_A", "to_account": "MULE_B", "amount": 90000},
        {"tx_id": "t3", "from_account": "MULE_B", "to_account": "MULE_A", "amount": 10000},  # cycle
        {"tx_id": "t4", "from_account": "MULE_B", "to_account": "MULE_B", "amount": 5000},   # self-loop
        {"tx_id": "t5", "from_account": "MULE_B", "to_account": "CASHOUT_X", "amount": 75000},
        {"tx_id": "t5", "from_account": "MULE_B", "to_account": "CASHOUT_X", "amount": 75000},  # dup
    ]

    result = analyze_money_trail_beneficiaries(transfers, source_account="VICTIM", max_hops=5)

    assert result["self_loops_pruned"] == 1
    assert result["cycles_pruned"] >= 1
    assert result["duplicates_ignored"] == 1
    assert result["ranked_beneficiaries"][0]["account_id"] == "CASHOUT_X"
    assert result["ranked_beneficiaries"][0]["is_terminal_sink"] is True
    assert result["ranked_beneficiaries"][0]["net_retained"] == 75000.0
