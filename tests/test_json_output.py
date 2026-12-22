import json

from solana_tx_lens import BundleSimulator, SolanaLensMCPServer, SolanaSimulator

JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"

# Programs that return data (Jupiter, many Anchor programs) log a
# "Program return:" line, which the events report keeps as raw bytes.
SIM_WITH_RETURN_DATA = {
    "logs": [
        f"Program {JUP} invoke [1]",
        f"Program return: {JUP} QEIPAAAAAAA=",
        f"Program {JUP} consumed 1000 of 200000 compute units",
        f"Program {JUP} success",
    ],
    "err": None,
    "unitsConsumed": 1000,
}


def test_simulation_with_return_data_serializes_to_json():
    res = SolanaSimulator.parse_raw_simulation(dict(SIM_WITH_RETURN_DATA))
    assert res.events_report.has_return_data

    data = json.loads(res.to_json())
    ret = data["events_report"]["return_data"]
    assert ret["hex_data"] == "40420f0000000000"
    assert "raw_bytes" not in ret


def test_bundle_with_return_data_serializes_to_json():
    bundle = BundleSimulator().simulate_bundle([dict(SIM_WITH_RETURN_DATA)])
    data = json.loads(bundle.to_json())
    assert data["transactions"][0]["events_report"]["return_data"]["as_u64_le"] == 1_000_000


def test_mcp_bundle_tool_with_return_data_returns_a_result():
    server = SolanaLensMCPServer()
    resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "solana_simulate_bundle",
                "arguments": {"bundle_json": json.dumps([SIM_WITH_RETURN_DATA])},
            },
        }
    )
    assert "error" not in resp
    assert resp["result"]["isError"] is False
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["transaction_count"] == 1
