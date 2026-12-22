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
