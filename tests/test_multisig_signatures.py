"""BFT certificate checks against a pinned, Ed25519-signed validator set."""

import json
import subprocess
import sys

import pytest

from solana_tx_lens import ed25519
from solana_tx_lens.mcp_server import SolanaLensMCPServer
from solana_tx_lens.multisig import MultisigConsensusVerifier, MultisigVerificationError

ROOT = "ab" * 32
SEEDS = {name: bytes([i + 1]) * 32 for i, name in enumerate(["val1", "val2", "val3", "val4"])}
PUBKEYS = {name: ed25519.public_key(seed).hex() for name, seed in SEEDS.items()}


def vote(agent, verdict="APPROVE", root=ROOT, rnd=1, weight=1, vote_type="PRECOMMIT", signer=None):
    v = {
        "agent_id": agent,
        "agent_pubkey": PUBKEYS.get(agent, ""),
        "round": rnd,
        "vote_type": vote_type,
        "merkle_root": root,
        "verdict": verdict,
        "weight": weight,
        "timestamp": 1765000000.25,
        "comments": "",
    }
    payload = (
        f"BFT:{rnd}:{vote_type}:{root}:{agent}:{verdict}:{weight}:{int(v['timestamp'])}"
    ).encode()
    v["signature"] = ed25519.sign(SEEDS[signer or agent], payload).hex()
    return v


def cert(precommits, quorum=3, committed=3):
    return {
        "certificate_id": "c1",
        "trajectory_id": "t1",
        "merkle_root": ROOT,
        "round": 1,
        "is_finalized": True,
        "quorum_threshold": quorum,
        "committed_weight": committed,
        "precommits": precommits,
        "slashed_agents": [],
    }


def pinned(**kw):
    return MultisigConsensusVerifier(threshold=1, validators=PUBKEYS, **kw)


def test_signed_quorum_verifies():
    res = pinned().verify_bft_certificate(cert([vote("val1"), vote("val2"), vote("val3")]))
    assert res["signatures_verified"] is True
    assert res["valid_precommit_weight"] == 3
    assert res["quorum_threshold"] == 3  # more than two thirds of 4


def test_forged_signature_is_rejected():
    forged = vote("val2", signer="val1")
    with pytest.raises(MultisigVerificationError, match="Invalid signature"):
        pinned().verify_bft_certificate(cert([vote("val1"), forged, vote("val3")]))


def test_tampered_vote_is_rejected():
    v = vote("val3", verdict="REJECT")
    v["verdict"] = "APPROVE"
    with pytest.raises(MultisigVerificationError, match="Invalid signature"):
        pinned().verify_bft_certificate(cert([vote("val1"), vote("val2"), v]))


def test_unknown_validator_is_rejected():
    rogue = vote("val1")
    rogue["agent_id"] = "rogue"
    with pytest.raises(MultisigVerificationError, match="not in the pinned validator set"):
        pinned().verify_bft_certificate(cert([vote("val1"), vote("val2"), rogue]))


def test_pubkey_swap_is_rejected():
    v = vote("val2")
    v["agent_pubkey"] = PUBKEYS["val4"]
    with pytest.raises(MultisigVerificationError, match="Invalid signature"):
        pinned().verify_bft_certificate(cert([vote("val1"), v, vote("val3")]))


def test_claimed_low_quorum_and_inflated_weight_are_ignored():
    c = cert([vote("val1", weight=100)], quorum=1, committed=100)
    with pytest.raises(MultisigVerificationError, match=r"\(1\) < quorum threshold \(3\)"):
        pinned().verify_bft_certificate(c)


def test_pinned_weights_decide_quorum():
    # Total pinned weight is 5 + 1 + 1 + 1 = 8, so quorum is 6.
    v = pinned(validator_weights={"val1": 5})
    with pytest.raises(MultisigVerificationError, match=r"\(5\) < quorum threshold \(6\)"):
        v.verify_bft_certificate(cert([vote("val1")], quorum=1, committed=1))
    res = v.verify_bft_certificate(cert([vote("val1"), vote("val2")], quorum=1, committed=1))
    assert res["valid_precommit_weight"] == 6 and res["quorum_threshold"] == 6


@pytest.mark.parametrize(
    "bad",
    [
        {"verdict": "REJECT"},
        {"root": "cd" * 32},
        {"rnd": 2},
        {"vote_type": "PREVOTE"},
    ],
)
def test_votes_that_do_not_approve_this_root_do_not_count(bad):
    with pytest.raises(MultisigVerificationError, match="quorum threshold"):
        pinned().verify_bft_certificate(cert([vote("val1"), vote("val2"), vote("val3", **bad)]))


@pytest.mark.parametrize("field, other", [("merkle_root", {"root": "cd" * 32}), ("round", {"rnd": 2})])
def test_signed_votes_for_different_roots_or_rounds_do_not_combine(field, other):
    # Two validators approved one root (or round) and a third approved
    # another. Without the certificate's own value to compare against, all
    # three counted as one 3 of 4 quorum.
    c = cert([vote("val1"), vote("val2"), vote("val3", **other)])
    c.pop(field)
    with pytest.raises(MultisigVerificationError, match=f"does not name its {field}"):
        pinned().verify_bft_certificate(c)


def test_reject_votes_do_not_count_without_pinned_keys():
    c = cert(
        [{"agent_id": "a", "verdict": "APPROVE"}, {"agent_id": "b", "verdict": "REJECT"}],
        quorum=2,
        committed=2,
    )
    with pytest.raises(MultisigVerificationError, match=r"\(1\) < quorum threshold \(2\)"):
        MultisigConsensusVerifier().verify_bft_certificate(c)


def test_unpinned_result_says_signatures_were_not_checked():
    res = MultisigConsensusVerifier().verify_bft_certificate(cert([{"agent_id": "a"}], quorum=1, committed=1))
    assert res["signatures_verified"] is False
    assert "not checked" in res["warning"]


def test_zero_quorum_is_rejected_without_pinned_keys():
    with pytest.raises(MultisigVerificationError, match="no usable quorum"):
        MultisigConsensusVerifier().verify_bft_certificate(cert([], quorum=0, committed=0))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"threshold": 0},
        {"validators": {"val1": "zz"}},
        {"validators": {"val1": "ab" * 16}},
        {"validators": PUBKEYS, "validator_weights": {"other": 2}},
        {"validators": PUBKEYS, "validator_weights": {"val1": 0}},
    ],
)
def test_bad_configuration_is_refused(kwargs):
    with pytest.raises(ValueError):
        MultisigConsensusVerifier(**kwargs)


def test_mcp_tool_checks_signatures_with_pinned_validators():
    server = SolanaLensMCPServer()
    forged = cert([vote("val1"), vote("val2", signer="val1"), vote("val3")])
    res = server.handle_tool_call(
        "solana_simulate_multisig_consensus", {"certificate": forged, "validators": PUBKEYS}
    )
    assert "Invalid signature" in res["error"]
    ok = server.handle_tool_call(
        "solana_simulate_multisig_consensus",
        {"certificate": cert([vote("val1"), vote("val2"), vote("val3")]), "validators": PUBKEYS},
    )
    assert ok["signatures_verified"] is True


def test_cli_validators_file(tmp_path):
    cert_path = tmp_path / "cert.json"
    cert_path.write_text(json.dumps(cert([vote("val1"), vote("val2"), vote("val3")])))
    val_path = tmp_path / "validators.json"
    val_path.write_text(json.dumps({k: {"public_key": v, "weight": 1} for k, v in PUBKEYS.items()}))
    out = subprocess.run(
        [sys.executable, "-m", "solana_tx_lens.cli", "multisig", "--cert", str(cert_path),
         "--validators", str(val_path), "--json"],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(out.stdout)["signatures_verified"] is True
