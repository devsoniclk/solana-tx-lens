from __future__ import annotations

import json

from solana_tx_lens.mcp_server import SolanaLensMCPServer


def _run_stdio(server, lines, monkeypatch):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("".join(line + "\n" for line in lines)))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    server.run_stdio()
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_mcp_stdio_survives_malformed_requests(monkeypatch):
    # One bad message must not take the server down: each gets a JSON-RPC
    # error and the request after it is still answered.
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1}),  # no method
        json.dumps([1, 2]),  # not an object
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": None}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "solana_fee_guide", "arguments": None}}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"}),
    ]
    responses = _run_stdio(SolanaLensMCPServer(), lines, monkeypatch)
    assert len(responses) == 5
    assert responses[0]["id"] == 1 and responses[0]["error"]["code"] == -32600
    assert responses[1]["id"] is None and responses[1]["error"]["code"] == -32600
    assert responses[2]["id"] == 2 and responses[2]["error"]["code"] == -32602
    assert responses[3]["id"] == 3 and responses[3]["result"]["isError"] is False
    assert responses[4] == {"jsonrpc": "2.0", "id": 4, "result": {}}
