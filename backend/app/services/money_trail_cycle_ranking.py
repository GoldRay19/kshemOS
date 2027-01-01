"""Bounded multi-hop money-trail cycle pruning and net-beneficiary ranking.

Prunes self-loops and revisits deterministically during bounded traversal and ranks
terminal/sink accounts by net retained inflow. Graph association alone is not proof
of wrongdoing.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def analyze_money_trail_beneficiaries(
    transfers: list[dict[str, Any]],
    *,
    source_account: str | None = None,
    max_hops: int = 5,
    max_paths: int = 200,
    top_n: int = 10,
) -> dict[str, Any]:
    """Prune self-loops and bounded cycles, then rank accounts by net retained inflow."""
    if max_hops < 1 or max_hops > 12:
        raise ValueError("max_hops must be between 1 and 12.")
    if max_paths < 1 or max_paths > 1000:
        raise ValueError("max_paths must be between 1 and 1000.")
    if top_n < 1 or top_n > 100:
        raise ValueError("top_n must be between 1 and 100.")

    adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    inflow: dict[str, float] = defaultdict(float)
    outflow: dict[str, float] = defaultdict(float)
    nodes: set[str] = set()
    seen_tx_ids: set[str] = set()

    self_loops_pruned = 0
    duplicates_ignored = 0
    invalid_ignored = 0

    for tx in transfers or []:
        if not isinstance(tx, dict):
            invalid_ignored += 1
            continue
        tx_id = str(tx.get("tx_id") or "").strip()
        if tx_id:
            if tx_id in seen_tx_ids:
                duplicates_ignored += 1
                continue
            seen_tx_ids.add(tx_id)

        src = str(tx.get("from_account") or tx.get("sender") or "").strip()
        dst = str(tx.get("to_account") or tx.get("receiver") or "").strip()
        try:
            amount = float(tx.get("amount", 0.0))
        except (TypeError, ValueError):
            invalid_ignored += 1
            continue
        if not src or not dst or amount <= 0:
            invalid_ignored += 1
            continue
        if src == dst:
            self_loops_pruned += 1
            continue

        adj[src].append((dst, amount))
        nodes.add(src)
        nodes.add(dst)
        outflow[src] += amount
        inflow[dst] += amount

    for src in adj:
        adj[src].sort(key=lambda pair: (pair[0], -pair[1]))

    paths: list[list[str]] = []
    cycles_pruned = 0

    if source_account and source_account.strip():
        start = source_account.strip()
        if start in nodes:
            stack: list[tuple[str, list[str], set[str]]] = [(start, [start], {start})]
            while stack and len(paths) < max_paths:
                curr, path, visited = stack.pop()
                if len(path) - 1 >= max_hops:
                    paths.append(path)
                    continue
                neighbors = adj.get(curr, [])
                if not neighbors:
                    paths.append(path)
                    continue
                progressed = False
                for nxt, _amt in neighbors:
                    if nxt in visited:
                        cycles_pruned += 1
                        continue
                    progressed = True
                    stack.append((nxt, [*path, nxt], visited | {nxt}))
                if not progressed:
                    paths.append(path)

    ranked_accounts: list[dict[str, Any]] = []
    for acc in sorted(nodes):
        if source_account and acc == source_account.strip():
            continue
        inf = round(inflow[acc], 2)
        out = round(outflow[acc], 2)
        net = round(inf - out, 2)
        is_terminal_sink = len(adj.get(acc, [])) == 0 and inf > 0
        ranked_accounts.append(
            {
                "account_id": acc,
                "total_inflow": inf,
                "total_outflow": out,
                "net_retained": net,
                "is_terminal_sink": is_terminal_sink,
            }
        )

    ranked_accounts.sort(key=lambda a: (-int(a["is_terminal_sink"]), -a["net_retained"], -a["total_inflow"], a["account_id"]))
    top_beneficiaries = ranked_accounts[:top_n]

    return {
        "source_account": source_account.strip() if source_account else None,
        "self_loops_pruned": self_loops_pruned,
        "cycles_pruned": cycles_pruned,
        "duplicates_ignored": duplicates_ignored,
        "invalid_ignored": invalid_ignored,
        "paths_explored": len(paths),
        "paths": paths[:50],
        "ranked_beneficiaries": top_beneficiaries,
        "assessment_note": (
            "Beneficiary rankings summarize observed transfer topology only and do not "
            "establish wrongdoing or criminal intent."
        ),
    }
