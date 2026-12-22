from solana_tx_lens.events import b58decode
from solana_tx_lens.idl_decoder import (
    AnchorIDLRegistry,
    compute_instruction_discriminator,
)

PROGRAM = "MyCustomProgram1111111111111111111111111111"
RAYDIUM = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"


def _registry(args):
    reg = AnchorIDLRegistry()
    reg.register_idl(PROGRAM, {"instructions": [{"name": "configure", "accounts": [], "args": args}]})
    return reg


def _decode(reg, payload):
    return reg.decode_instruction(PROGRAM, compute_instruction_discriminator("configure") + payload)


def test_pubkey_args_decode_to_base58_addresses():
    # Anchor IDLs call the type "publicKey" (before 0.30) or "pubkey".
    reg = _registry([{"name": "pool", "type": "publicKey"}, {"name": "owner", "type": "pubkey"}])
    decoded = _decode(reg, b58decode(RAYDIUM) + bytes(32))
    assert decoded.args["pool"] == RAYDIUM
    assert decoded.args["owner"] == "11111111111111111111111111111111"


def test_pubkey_arg_with_too_few_bytes_is_not_decoded():
    reg = _registry([{"name": "pool", "type": "pubkey"}, {"name": "amount", "type": "u64"}])
    decoded = _decode(reg, b58decode(RAYDIUM)[:20])
    assert decoded.args["pool"] == "<decoding_failed_at_offset_0>"
    assert "amount" not in decoded.args


def test_decoding_stops_after_an_arg_type_it_cannot_size():
    # option<u64> is not supported; reading the next arg from the same
    # offset would report the option's bytes as "amount".
    reg = _registry([{"name": "limit", "type": {"option": "u64"}}, {"name": "amount", "type": "u64"}])
    payload = b"\x01" + (5).to_bytes(8, "little") + (7).to_bytes(8, "little")
    decoded = _decode(reg, payload)
    assert decoded.args["limit"].startswith("<unsupported_type:")
    assert "amount" not in decoded.args


def test_string_longer_than_the_data_is_not_decoded():
    reg = _registry([{"name": "name", "type": "string"}, {"name": "amount", "type": "u64"}])
    payload = (50).to_bytes(4, "little") + b"abc" + (7).to_bytes(8, "little")
    decoded = _decode(reg, payload)
    assert decoded.args["name"] == "<decoding_failed_at_offset_0>"
    assert "amount" not in decoded.args


def test_truncated_u128_and_missing_args_are_not_decoded():
    reg = _registry([{"name": "amount", "type": "u64"}, {"name": "liquidity", "type": "u128"}])
    decoded = _decode(reg, (7).to_bytes(8, "little") + bytes(10))
    assert decoded.args == {"amount": 7, "liquidity": "<decoding_failed_at_offset_8>"}

    decoded = _decode(reg, (7).to_bytes(8, "little"))
    assert decoded.args == {"amount": 7, "liquidity": "<decoding_failed_at_offset_8>"}


def test_complete_args_still_decode():
    reg = _registry(
        [
            {"name": "name", "type": "string"},
            {"name": "blob", "type": "bytes"},
            {"name": "liquidity", "type": "u128"},
            {"name": "flag", "type": "bool"},
        ]
    )
    payload = (3).to_bytes(4, "little") + b"abc" + (2).to_bytes(4, "little") + b"\xbe\xef"
    payload += (10**20).to_bytes(16, "little") + b"\x01"
    decoded = _decode(reg, payload)
    assert decoded.args == {"name": "abc", "blob": "beef", "liquidity": 10**20, "flag": True}
