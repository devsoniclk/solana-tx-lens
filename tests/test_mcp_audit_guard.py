from __future__ import annotations

import json

from solana_tx_lens.mcp_server import SolanaLensMCPServer


def test_mcp_audit_guard_accepts_serialized_simulation_result():
    # The tool documents "JSON serialized SimulationResult" as input, which
    # is what `sol-lens simulate --json` and SimulationResult.to_json() emit.
    from solana_tx_lens.simulator import SolanaSimulator

    failed = SolanaSimulator.parse_raw_simulation(
        {
            "unitsConsumed": 60_000,
            "err": {"InstructionError": [1, {"Custom": 6001}]},
            "logs": [
                "Program ComputeBudget111111111111111111111111111111 invoke [1]",
                "Program ComputeBudget111111111111111111111111111111 success",
            ],
        }
    )
    req = {
        "jsonrpc": "2.0",
        "id": 30,
        "method": "tools/call",
        "params": {"name": "solana_audit_guard", "arguments": {"simulation_json": failed.to_json()}},
    }
    resp = SolanaLensMCPServer().handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert "error" not in content
    assert content["status"] == "CRITICAL_FAILURE"
    assert content["has_critical_failure"] is True
    checks = {issue["check"] for issue in content["issues"]}
    assert "SLIPPAGE_BREACH" in checks
    # The Compute Budget root survives the round trip, so no fee advisory.
    assert "PRIORITY_FEE_ADVISORY" not in checks
