from __future__ import annotations

import json
import os
import tempfile
from solana_tx_lens.mcp_server import SolanaLensMCPServer


def test_mcp_initialize():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {},
    }
    resp = server.handle_request(req)
    assert resp["id"] == 1
    assert resp["result"]["protocolVersion"] == "2024-11-05"
    assert resp["result"]["serverInfo"]["name"] == "solana-tx-lens-mcp"
    # serverInfo carries the installed package version, not a hardcoded one.
    import solana_tx_lens

    assert resp["result"]["serverInfo"]["version"] == solana_tx_lens.__version__


def test_mcp_tools_list():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/list",
        "params": {},
    }
    resp = server.handle_request(req)
    tools = resp["result"]["tools"]
    tool_names = [t["name"] for t in tools]
    assert "solana_simulate" in tool_names
    assert "solana_inspect_cpi" in tool_names
    assert "solana_optimize_cu" in tool_names
    assert "solana_audit_contention" in tool_names
    assert "solana_audit_guard" in tool_names
    assert "solana_simulate_bundle" in tool_names
    assert "solana_generate_dossier" in tool_names


def test_mcp_call_optimize_cu():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "solana_optimize_cu",
            "arguments": {
                "simulated_cus": 80000,
                "safety_buffer_pct": 0.15,
            },
        },
    }
    resp = server.handle_request(req)
    assert resp["id"] == 3
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["simulated_cus"] == 80000
    assert content["recommended_limit"] == 92000
    assert content["cu_savings"] == 108000


def test_mcp_call_inspect_cpi():
    server = SolanaLensMCPServer()
    logs = [
        "Program 11111111111111111111111111111111 invoke [1]",
        "Program 11111111111111111111111111111111 success",
    ]
    req = {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "solana_inspect_cpi",
            "arguments": {"logs": logs},
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["root_invocations"] == 1
    assert "sequenceDiagram" in content["mermaid_sequence"]


def test_mcp_call_audit_contention():
    server = SolanaLensMCPServer()
    accounts = [
        {"pubkey": "Account1111111111111111111111111111111111111", "writable": False, "signer": False},
        {"pubkey": "Account2222222222222222222222222222222222222", "writable": True, "signer": True},
    ]
    req = {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {
            "name": "solana_audit_contention",
            "arguments": {"accounts": accounts},
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["total_accounts"] == 2
    assert content["writable_count"] == 1
    assert content["readonly_count"] == 1


def test_mcp_call_simulate_bundle():
    server = SolanaLensMCPServer()
    bundle = [
        {
            "unitsConsumed": 18000,
            "logs": ["Program 11111111111111111111111111111111 invoke [1]", "Program 11111111111111111111111111111111 success"],
        }
    ]
    req = {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {
            "name": "solana_simulate_bundle",
            "arguments": {"bundle_json": json.dumps(bundle)},
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["success"] is True
    assert content["transaction_count"] == 1
    assert content["total_compute_units"] == 18000


def test_mcp_call_generate_dossier():
    server = SolanaLensMCPServer()
    sim_data = {
        "unitsConsumed": 20000,
        "logs": ["Program 11111111111111111111111111111111 invoke [1]", "Program 11111111111111111111111111111111 success"],
    }
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        out_path = f.name

    try:
        req = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "solana_generate_dossier",
                "arguments": {
                    "simulation_json": json.dumps(sim_data),
                    "output_path": out_path,
                },
            },
        }
        resp = server.handle_request(req)
        content = json.loads(resp["result"]["content"][0]["text"])
        assert content["written"] is True
        assert os.path.exists(out_path)
        with open(out_path) as fp:
            html = fp.read()
            assert "<!DOCTYPE html>" in html
    finally:
        if os.path.exists(out_path):
            os.remove(out_path)


def test_mcp_call_mev_radar():
    server = SolanaLensMCPServer()
    sim_data = {
        "unitsConsumed": 80_000,
        "logs": [
            "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 invoke [1]",
            "Program log: Instruction: SwapBaseIn",
            "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 success",
        ],
    }
    req = {
        "jsonrpc": "2.0",
        "id": 8,
        "method": "tools/call",
        "params": {
            "name": "solana_mev_radar",
            "arguments": {
                "simulation_json": json.dumps(sim_data),
                "slippage_tolerance_bps": 250,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert "risk_level" in content
    assert content["is_dex_swap"] is True
    assert content["is_sandwich_vulnerable"] is True


def test_mcp_call_analyze_route():
    server = SolanaLensMCPServer()
    sim_data = {
        "unitsConsumed": 120_000,
        "logs": [
            "Program whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc invoke [1]",
            "Program log: Instruction: Swap",
            "Program whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc success",
        ],
    }
    req = {
        "jsonrpc": "2.0",
        "id": 9,
        "method": "tools/call",
        "params": {
            "name": "solana_analyze_route",
            "arguments": {
                "simulation_json": json.dumps(sim_data),
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert "total_hops" in content
    assert "dexes_involved" in content
    assert "Orca Whirlpool" in content["dexes_involved"]


def test_mcp_call_fee_guide():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {
            "name": "solana_fee_guide",
            "arguments": {
                "estimated_cus": 150_000,
                "tx_type": "dex_swap",
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["tx_type"] == "dex_swap"
    assert len(content["priority_fee_tiers"]) == 6
    assert len(content["jito_tip_tiers"]) == 4


def test_mcp_call_decode_events():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {
            "name": "solana_decode_events",
            "arguments": {
                "logs": [
                    "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 invoke [1]",
                    "Program return: 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 VGVzdFJldHVybg==",
                    "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 success",
                ]
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["has_return_data"] is True
    assert content["return_data"]["as_utf8"] == "TestReturn"


def test_mcp_call_stress_test():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 12,
        "method": "tools/call",
        "params": {
            "name": "solana_stress_test",
            "arguments": {
                "target": json.dumps({"unitsConsumed": 80000, "logs": []}),
                "configured_cu_limit": 100000,
                "slippage_bps": 50,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert "robustness_score" in content
    assert content["risk_tier"] in ("ROBUST", "INSTITUTIONAL", "MODERATE_RISK")


def test_mcp_call_shadow_diff():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 13,
        "method": "tools/call",
        "params": {
            "name": "solana_shadow_diff",
            "arguments": {
                "pre_accounts": [{"pubkey": "Acct1", "lamports": 1000}],
                "post_accounts": [{"pubkey": "Acct1", "lamports": 5000}],
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["total_accounts_touched"] == 1
    assert content["total_lamports_delta"] == 4000


def test_mcp_call_inspect_token_extensions():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 14,
        "method": "tools/call",
        "params": {
            "name": "solana_inspect_token_extensions",
            "arguments": {
                "mint": "Token2022Mint11111111111111111111111111111",
                "account_data_extensions": [
                    {"type": "TransferFeeConfig", "fee_basis_points": 100, "maximum_fee": 10000000}
                ],
                "transfer_amount": 50.0,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["is_token_2022"] is True
    assert content["fee_deducted"] == 0.5


def test_mcp_call_analyze_access_list():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 15,
        "method": "tools/call",
        "params": {
            "name": "solana_analyze_access_list",
            "arguments": {
                "account_keys": [
                    "Signer1111111111111111111111111111111111111",
                    "Writable11111111111111111111111111111111111",
                ],
                "writable_indices": [0, 1],
                "signer_indices": [0],
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["total_accounts"] == 2
    assert content["concurrency_score"] == 100


def test_mcp_call_verify_policy():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 16,
        "method": "tools/call",
        "params": {
            "name": "solana_verify_policy",
            "arguments": {
                "target": json.dumps({"unitsConsumed": 50000, "logs": []}),
                "rules": [
                    {"rule_id": "r1", "rule_type": "max_compute_units", "params": {"limit": 100000}}
                ],
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["passed"] is True
    assert content["total_rules_evaluated"] == 1


def test_mcp_call_audit_zero_copy():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 17,
        "method": "tools/call",
        "params": {
            "name": "solana_audit_zero_copy",
            "arguments": {
                "struct_name": "TestVault",
                "fields": [["admin", "Pubkey"], ["balance", "u64"]],
                "has_discriminator": True,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["struct_name"] == "TestVault"
    assert content["is_8byte_aligned"] is True
    assert content["is_bpf_safe"] is True


def test_mcp_call_benchmark_zero_copy():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 18,
        "method": "tools/call",
        "params": {
            "name": "solana_benchmark_zero_copy",
            "arguments": {
                "total_size": 512,
                "num_fields": 8,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["account_size_bytes"] == 512
    assert content["zero_copy_deserialization"]["compute_units"] == 125


def test_mcp_call_decode_idl():
    server = SolanaLensMCPServer()
    # Builtin pump.fun buy instruction: disc + amount + maxSolCost
    import struct
    import hashlib
    disc = hashlib.sha256("global:buy".encode()).digest()[:8]
    data_hex = (disc + struct.pack("<QQ", 5000, 1000)).hex()
    req = {
        "jsonrpc": "2.0",
        "id": 19,
        "method": "tools/call",
        "params": {
            "name": "solana_decode_idl",
            "arguments": {
                "program_id": "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P",
                "data_hex": data_hex,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["instruction_name"] == "buy"
    assert content["args"]["amount"] == 5000


def test_mcp_call_generate_flamegraph():
    server = SolanaLensMCPServer()
    logs = [
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA invoke [1]",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA consumed 3500 of 200000 compute units",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA success",
    ]
    req = {
        "jsonrpc": "2.0",
        "id": 20,
        "method": "tools/call",
        "params": {
            "name": "solana_generate_flamegraph",
            "arguments": {"logs": logs, "format": "json"},
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["total_cus_consumed"] == 3500
    assert content["max_depth"] == 1


def test_mcp_call_export_flamegraph_svg():
    server = SolanaLensMCPServer()
    logs = [
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA invoke [1]",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA consumed 3500 of 200000 compute units",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA success",
    ]
    req = {
        "jsonrpc": "2.0",
        "id": 21,
        "method": "tools/call",
        "params": {
            "name": "solana_export_flamegraph_svg",
            "arguments": {"logs": logs, "width": 800},
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert "<svg" in content["svg"]
    assert content["total_compute_units"] == 3500


def test_mcp_call_audit_compression():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 22,
        "method": "tools/call",
        "params": {
            "name": "solana_audit_compression",
            "arguments": {
                "max_depth": 14,
                "max_buffer_size": 64,
                "canopy_depth": 0,
            },
        },
    }
    resp = server.handle_request(req)
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["max_capacity_nodes"] == 16384
    assert content["is_mtu_safe"] is True


def test_mcp_unknown_tool():
    server = SolanaLensMCPServer()
    req = {
        "jsonrpc": "2.0",
        "id": 8,
        "method": "tools/call",
        "params": {"name": "non_existent_tool", "arguments": {}},
    }
    resp = server.handle_request(req)
    assert resp["result"]["isError"] is True


def _call(server, name, arguments):
    return server.handle_request(
        {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    )


def test_mcp_successful_simulation_is_not_flagged_as_error():
    # solana_simulate always returns an "error" key (None when the
    # transaction succeeded), which must not mark the call as failed.
    sim = {
        "unitsConsumed": 1_000,
        "err": None,
        "logs": [
            "Program 11111111111111111111111111111111 invoke [1]",
            "Program 11111111111111111111111111111111 success",
        ],
    }
    resp = _call(SolanaLensMCPServer(), "solana_simulate", {"target": json.dumps(sim)})
    assert resp["result"]["success"] is True
    assert resp["result"]["isError"] is False


def test_mcp_failed_transaction_report_is_not_a_tool_error():
    # Inspecting a reverted transaction is a successful tool call; the
    # decoded transaction error is part of the result.
    sim = {"unitsConsumed": 5_000, "err": {"InstructionError": [0, {"Custom": 6001}]}, "logs": []}
    resp = _call(SolanaLensMCPServer(), "solana_simulate", {"target": json.dumps(sim)})
    assert resp["result"]["error"]["name"] == "SlippageExceeded"
    assert resp["result"]["isError"] is False


def test_mcp_tool_exception_is_flagged_as_error():
    resp = _call(SolanaLensMCPServer(), "solana_optimize_cu", {})
    assert resp["result"]["isError"] is True
