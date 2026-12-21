from __future__ import annotations

import json

from solana_tx_lens.mcp_server import SolanaLensMCPServer


def _dossier_call(out_path):
    sim_data = {"unitsConsumed": 1_000, "logs": []}
    req = {
        "jsonrpc": "2.0",
        "id": 40,
        "method": "tools/call",
        "params": {
            "name": "solana_generate_dossier",
            "arguments": {"simulation_json": json.dumps(sim_data), "output_path": out_path},
        },
    }
    return SolanaLensMCPServer().handle_request(req)


def test_mcp_dossier_refuses_non_html_output_path(tmp_path):
    # A prompt-injected agent must not be able to overwrite shell profiles,
    # authorized_keys and the like through this tool.
    target = tmp_path / ".bashrc"
    target.write_text("original\n")
    resp = _dossier_call(str(target))
    assert resp["result"]["isError"] is True
    assert target.read_text() == "original\n"


def test_mcp_dossier_does_not_follow_symlinks(tmp_path):
    victim = tmp_path / "authorized_keys"
    victim.write_text("ssh-ed25519 AAAA user\n")
    link = tmp_path / "report.html"
    link.symlink_to(victim)
    resp = _dossier_call(str(link))
    assert resp["result"]["isError"] is True
    assert victim.read_text() == "ssh-ed25519 AAAA user\n"


def test_mcp_dossier_accepts_htm_suffix(tmp_path):
    out = tmp_path / "Report.HTM"
    resp = _dossier_call(str(out))
    assert resp["result"]["written"] is True
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
