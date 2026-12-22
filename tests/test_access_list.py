from __future__ import annotations

from solana_tx_lens.access_list import (
    MAX_TX_BYTE_SIZE,
    analyze_access_list,
    estimate_tx_serialized_size,
)


def test_estimate_tx_serialized_size():
    keys = ["Account" + str(i).zfill(25) for i in range(10)]
    stats = estimate_tx_serialized_size(keys, signatures_count=1, instructions_data_bytes=100)
    assert stats.within_mtu_limit
    assert stats.estimated_serialized_bytes > 300
    assert stats.remaining_bytes == MAX_TX_BYTE_SIZE - stats.estimated_serialized_bytes


def test_analyze_access_list_clean():
    keys = [
        "Signer1111111111111111111111111111111111111",
        "WritableAcc111111111111111111111111111111111",
        "ReadOnlyAcc111111111111111111111111111111111",
    ]
    rep = analyze_access_list(
        keys,
        writable_indices=[0, 1],
        signer_indices=[0],
    )
    assert rep.total_accounts == 3
    assert len(rep.write_locks) == 2
    assert len(rep.read_locks) == 1
    assert len(rep.signers) == 1
    assert rep.concurrency_score == 100
    assert len(rep.lock_anti_patterns) == 0


def test_analyze_access_list_anti_pattern_program_writable():
    # Marking Tokenkeg program as writable is a severe anti-pattern
    keys = [
        "Signer1111111111111111111111111111111111111",
        "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    ]
    rep = analyze_access_list(
        keys,
        writable_indices=[0, 1],
        signer_indices=[0],
    )
    assert rep.concurrency_score < 100
    assert len(rep.lock_anti_patterns) > 0
    assert any("Tokenkeg" in p or "WRITABLE" in p for p in rep.lock_anti_patterns)


def test_analyze_access_list_lut_recommendation():
    # Many read-only accounts should trigger an Address Lookup Table recommendation
    keys = ["Signer1111111111111111111111111111111111111"] + [
        f"StaticReadOnlyKey{i:020d}" for i in range(5)
    ]
    rep = analyze_access_list(
        keys,
        writable_indices=[0],
        signer_indices=[0],
    )
    assert rep.lut_recommendation is not None
    assert len(rep.lut_recommendation.candidate_pubkeys) == 5
    assert rep.lut_recommendation.bytes_saved > 0


def test_lut_savings_account_for_v0_message_overhead():
    # Moving n keys into a table saves 31 bytes each (32 byte key out, 1 byte
    # index in) but a v0 message also pays a version byte, the lookup count,
    # the 32 byte table address and two index list lengths: 36 bytes.
    keys = ["Signer1111111111111111111111111111111111111"] + [
        f"StaticReadOnlyKey{i:020d}" for i in range(5)
    ]
    rep = analyze_access_list(keys, writable_indices=[0], signer_indices=[0])
    lut = rep.lut_recommendation
    assert lut.current_bytes == 5 * 32
    assert lut.compressed_bytes == 5 + 36
    assert lut.bytes_saved == 5 * 32 - (5 + 36)


def test_no_lut_recommendation_without_candidates():
    # Twenty writable accounts leave nothing to move into a table, so there
    # must be no "compress 0 accounts" advice.
    keys = [f"WritableKey{i:032d}" for i in range(20)]
    rep = analyze_access_list(keys, signer_indices=[0])
    assert rep.lut_recommendation is None
    assert not any("ALT to save" in imp for imp in rep.actionable_improvements)


def test_no_lut_recommendation_when_table_costs_more_than_it_saves():
    keys = ["Signer1111111111111111111111111111111111111"] + [f"WritableKey{i:032d}" for i in range(15)] + [
        "LoneReadOnly11111111111111111111111111111111"
    ]
    rep = analyze_access_list(keys, writable_indices=list(range(16)), signer_indices=[0])
    assert rep.lut_recommendation is None


def test_serialized_size_counts_v0_lookup_section():
    keys = ["Account" + str(i).zfill(25) for i in range(4)]
    legacy = estimate_tx_serialized_size(keys, instructions_data_bytes=50)
    v0 = estimate_tx_serialized_size(keys, instructions_data_bytes=50, has_lut=True, lut_indices_count=3)
    assert v0.estimated_serialized_bytes - legacy.estimated_serialized_bytes == 36 + 3


def test_serialized_size_uses_two_byte_compact_u16_from_128():
    small = estimate_tx_serialized_size(["k"] * 127, instructions_data_bytes=0)
    large = estimate_tx_serialized_size(["k"] * 128, instructions_data_bytes=0)
    assert large.estimated_serialized_bytes - small.estimated_serialized_bytes == 32 + 1


def test_instructions_sysvar_is_known_read_only():
    # The Instructions sysvar address spells "1nstructions": base58 has no "I".
    sysvar = "Sysvar1nstructions1111111111111111111111111"
    payer = "Signer1111111111111111111111111111111111111"

    writable = analyze_access_list([payer, sysvar], writable_indices=[0, 1], signer_indices=[0])
    assert writable.account_roles[1].is_program_or_sysvar
    assert any(sysvar[:8] in warning for warning in writable.lock_anti_patterns)

    others = [f"ReadOnlyAcc{i}11111111111111111111111111111111" for i in range(3)]
    read_only = analyze_access_list([payer, sysvar, *others], writable_indices=[0], signer_indices=[0])
    # Sysvars are left out of the lookup table candidates like programs are.
    assert read_only.lut_recommendation.candidate_pubkeys == others
