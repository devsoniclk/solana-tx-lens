import json

from solana_tx_lens import SolanaLensMCPServer, SolanaSimulator

JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
RAY = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"

RAW_SIMULATION = {
    "logs": [
        f"Program {JUP} invoke [1]",
        "Program log: Instruction: Route",
        f"Program {RAY} invoke [2]",
        f"Program {RAY} consumed 30000 of 160000 compute units",
        f"Program {RAY} success",
        f"Program {JUP} consumed 190000 of 199850 compute units",
        f"Program {JUP} success",
    ],
    "err": None,
    "unitsConsumed": 190_000,
}

RULES = [
    {"rule_id": "cu_cap", "rule_type": "max_compute_units", "params": {"limit": 100_000}},
    {"rule_id": "no_jupiter", "rule_type": "forbidden_programs", "params": {"program_ids": [JUP]}},
]


def _serialized():
    return SolanaSimulator.parse_raw_simulation(dict(RAW_SIMULATION)).to_json()


def test_verify_policy_checks_a_serialized_simulation_result():
    server = SolanaLensMCPServer()
    raw = server.handle_tool_call("solana_verify_policy", {"target": json.dumps(RAW_SIMULATION), "rules": RULES})
    serialized = server.handle_tool_call("solana_verify_policy", {"target": _serialized(), "rules": RULES})

    assert raw["violations_count"] == 2
    assert serialized["passed"] is False
    assert {v["rule_id"] for v in serialized["violations"]} == {"cu_cap", "no_jupiter"}


def test_route_and_stress_test_read_a_serialized_simulation_result():
    server = SolanaLensMCPServer()
    route = server.handle_tool_call("solana_analyze_route", {"simulation_json": _serialized()})
    assert route["total_hops"] == 2

    stress = server.handle_tool_call("solana_stress_test", {"target": _serialized()})
    assert stress["cu_sensitivity"]["simulated_cus"] == 190_000


def test_mev_radar_keeps_the_error_of_a_serialized_simulation_result():
    failed = dict(RAW_SIMULATION, err={"InstructionError": [0, {"Custom": 6001}]})
    serialized = SolanaSimulator.parse_raw_simulation(failed).to_json()

    radar = SolanaLensMCPServer().handle_tool_call(
        "solana_mev_radar", {"simulation_json": serialized, "is_public_mempool": False}
    )
    assert any(v["vector_type"] == "SLIPPAGE_BREACH" for v in radar["attack_vectors"])


def test_verify_policy_accepts_rules_sent_as_a_json_string():
    server = SolanaLensMCPServer()
    report = server.handle_tool_call(
        "solana_verify_policy", {"target": json.dumps(RAW_SIMULATION), "rules": json.dumps(RULES)}
    )
    assert report["total_rules_evaluated"] == 2
    assert {v["rule_id"] for v in report["violations"]} == {"cu_cap", "no_jupiter"}


def test_verify_policy_reports_rules_that_are_not_json():
    server = SolanaLensMCPServer()
    response = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "solana_verify_policy",
                "arguments": {"target": json.dumps(RAW_SIMULATION), "rules": "[{not json"},
            },
        }
    )
    result = response["result"]
    assert result["isError"] is True
    assert "rules is not valid JSON" in result["content"][0]["text"]
