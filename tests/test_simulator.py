from solana_tx_lens.error_decoder import decode_solana_error
from solana_tx_lens.simulator import SolanaSimulator

JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
SYSTEM = "11111111111111111111111111111111"


def _swap_failing_in_token_program():
    return {
        "err": {"InstructionError": [1, {"Custom": 1}]},
        "unitsConsumed": 45_000,
        "logs": [
            "Program ComputeBudget111111111111111111111111111111 invoke [1]",
            "Program ComputeBudget111111111111111111111111111111 success",
            f"Program {JUP} invoke [1]",
            "Program log: Instruction: Route",
            f"Program {TOKEN} invoke [2]",
            "Program log: Instruction: Transfer",
            "Program log: Error: insufficient funds",
            f"Program {TOKEN} consumed 4645 of 180000 compute units",
            f"Program {TOKEN} failed: custom program error: 0x1",
            f"Program {JUP} consumed 40000 of 200000 compute units",
            f"Program {JUP} failed: custom program error: 0x1",
        ],
    }


def test_parse_raw_simulation_attributes_error_to_innermost_failed_program():
    res = SolanaSimulator.parse_raw_simulation(_swap_failing_in_token_program())
    assert res.success is False
    assert res.error is not None
    assert res.error.program_id == TOKEN
    assert res.error.error_type == "Token"
    assert res.error.name == "InsufficientFunds"

    jup_root = res.cpi_roots[1]
    assert jup_root.program_id == JUP and jup_root.failed
    assert jup_root.children[0].program_id == TOKEN and jup_root.children[0].failed


def test_parse_raw_simulation_success_has_no_error():
    sim = {
        "err": None,
        "unitsConsumed": 300,
        "logs": [
            f"Program {SYSTEM} invoke [1]",
            f"Program {SYSTEM} success",
        ],
    }
    res = SolanaSimulator.parse_raw_simulation(sim)
    assert res.success is True
    assert res.error is None


def test_system_program_custom_error_decoding():
    err = decode_solana_error({"InstructionError": [0, {"Custom": 1}]}, SYSTEM)
    assert err.error_type == "System"
    assert err.name == "ResultWithNegativeLamports"


def test_small_codes_stay_generic_without_known_program():
    err = decode_solana_error("custom program error: 0x1", JUP)
    assert err.error_type == "Custom"
    assert err.name == "Custom(1)"


def test_token_2022_shares_spl_token_codes():
    err = decode_solana_error("custom program error: 0x11", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
    assert err.error_type == "Token"
    assert err.name == "AccountFrozen"


def test_simulate_refuses_non_http_rpc_url(tmp_path):
    # urllib also opens file:// (and ftp://, data:) URLs. An RPC URL taken
    # from an agent must not turn the simulator into a local file reader.
    import json

    import pytest

    secret = tmp_path / "secrets.json"
    secret.write_text(json.dumps({"error": "TOP-SECRET-VALUE"}))
    sim = SolanaSimulator(rpc_url=secret.as_uri())
    with pytest.raises(ValueError) as excinfo:
        sim.simulate_encoded_transaction("AQ==")
    assert "TOP-SECRET-VALUE" not in str(excinfo.value)


def test_mcp_simulate_rejects_file_rpc_url(tmp_path):
    import json

    from solana_tx_lens.mcp_server import SolanaLensMCPServer

    secret = tmp_path / "secrets.json"
    secret.write_text(json.dumps({"error": "TOP-SECRET-VALUE"}))
    res = SolanaLensMCPServer().handle_tool_call(
        "solana_simulate", {"target": "AQ==", "rpc_url": secret.as_uri()}
    )
    assert "error" in res
    assert "TOP-SECRET-VALUE" not in res["error"]
