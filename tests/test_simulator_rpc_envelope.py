from solana_tx_lens.simulator import SolanaSimulator

JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def _failed_swap():
    return {
        "err": {"InstructionError": [0, {"Custom": 1}]},
        "unitsConsumed": 45_000,
        "logs": [
            f"Program {JUP} invoke [1]",
            f"Program {TOKEN} invoke [2]",
            "Program log: Error: insufficient funds",
            f"Program {TOKEN} failed: custom program error: 0x1",
            f"Program {JUP} failed: custom program error: 0x1",
        ],
    }


def _rpc_envelope(value):
    return {"jsonrpc": "2.0", "id": 1, "result": {"context": {"slot": 312_000_000}, "value": value}}


def test_parse_raw_simulation_unwraps_full_rpc_response():
    # Saving `curl ... simulateTransaction` output gives the whole JSON-RPC
    # response. It used to parse as an empty, successful simulation.
    res = SolanaSimulator.parse_raw_simulation(_rpc_envelope(_failed_swap()))
    assert res.success is False
    assert res.total_compute_units == 45_000
    assert res.error.name == "InsufficientFunds"
    assert len(res.cpi_roots) == 1


def test_parse_raw_simulation_unwraps_result_object():
    inner = _rpc_envelope(_failed_swap())["result"]
    res = SolanaSimulator.parse_raw_simulation(inner)
    assert res.success is False
    assert res.total_compute_units == 45_000


def test_parse_raw_simulation_raises_on_rpc_error_response():
    import pytest

    envelope = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "invalid transaction"}}
    with pytest.raises(RuntimeError, match="invalid transaction"):
        SolanaSimulator.parse_raw_simulation(envelope)
