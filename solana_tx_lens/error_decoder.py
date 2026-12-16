import re
from typing import Any, Dict, Optional
from .models import ErrorInfo

ANCHOR_STANDARD_ERRORS = {
    100: ("InstructionMissing", "8-byte instruction identifier not provided"),
    101: ("InstructionFallbackNotFound", "Fallback instruction not found"),
    102: ("InstructionDidNotDeserialize", "Instruction data did not deserialize"),
    103: ("InstructionDidNotSerialize", "Instruction data did not serialize"),
    200: ("ConstraintMut", "A mut constraint was violated"),
    201: ("ConstraintHasOne", "A has_one constraint was violated"),
    202: ("ConstraintSigner", "A signer constraint was violated"),
    203: ("ConstraintRaw", "A raw constraint was violated"),
    204: ("ConstraintOwner", "An owner constraint was violated"),
    205: ("ConstraintRentExempt", "A rent exemption constraint was violated"),
    206: ("ConstraintSeeds", "A seeds constraint was violated"),
    207: ("ConstraintExecutable", "An executable constraint was violated"),
    300: ("RequireEqViolated", "require_eq expression violated"),
    301: ("RequireNeqViolated", "require_neq expression violated"),
    302: ("RequireGtViolated", "require_gt expression violated"),
    303: ("RequireGteViolated", "require_gte expression violated"),
    400: ("AccountDiscriminatorAlreadySet", "Account discriminator already set"),
    401: ("AccountDiscriminatorNotFound", "Account discriminator not found"),
    402: ("AccountDiscriminatorMismatch", "Account discriminator mismatch"),
    403: ("AccountDidNotDeserialize", "Account did not deserialize"),
    404: ("AccountDidNotSerialize", "Account did not serialize"),
    405: ("AccountNotEnoughKeys", "Not enough account keys provided"),
    406: ("AccountNotMutable", "Account is not mutable"),
    407: ("AccountOwnedByWrongProgram", "Account owned by wrong program"),
}

COMMON_DEX_ERRORS = {
    # Raydium / Orca / Pump custom common ranges
    6000: ("ZeroAmount", "Swap amount or input liquidity is zero"),
    6001: ("SlippageExceeded", "Slippage tolerance exceeded; output below min expected"),
    6002: ("InsufficientLiquidity", "Insufficient liquidity in pool to complete swap"),
    6003: ("InvalidPrice", "Pool price is outside allowed tick range"),
    6004: ("ExceededMaxInput", "Input amount exceeds user specified maximum"),
    6005: ("PoolFrozen", "Target liquidity pool is paused or frozen"),
}

SYSTEM_PROGRAM_ID = "11111111111111111111111111111111"
SPL_TOKEN_PROGRAM_IDS = {
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",  # SPL Token
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",  # Token-2022 (shares codes 0-19)
}
ASSOCIATED_TOKEN_PROGRAM_ID = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"

# Native (non-Anchor) programs return small custom codes that collide across
# programs, so they are only decoded when the failing program is known.
SYSTEM_PROGRAM_ERRORS = {
    0: ("AccountAlreadyInUse", "An account with the same address already exists"),
    1: ("ResultWithNegativeLamports", "Account does not have enough SOL to perform the operation"),
    2: ("InvalidProgramId", "Cannot assign account to this program id"),
    3: ("InvalidAccountDataLength", "Cannot allocate account data of this length"),
    4: ("MaxSeedLengthExceeded", "Length of requested seed is too long"),
    5: ("AddressWithSeedMismatch", "Provided address does not match addressed derived from seed"),
    6: ("NonceNoRecentBlockhashes", "Advancing stored nonce requires a populated RecentBlockhashes sysvar"),
    7: ("NonceBlockhashNotExpired", "Stored nonce is still in recent_blockhashes"),
    8: ("NonceUnexpectedBlockhashValue", "Specified nonce does not match stored nonce"),
}

SPL_TOKEN_ERRORS = {
    0: ("NotRentExempt", "Lamport balance below rent-exempt threshold"),
    1: ("InsufficientFunds", "Insufficient funds"),
    2: ("InvalidMint", "Invalid Mint"),
    3: ("MintMismatch", "Account not associated with this Mint"),
    4: ("OwnerMismatch", "Owner does not match"),
    5: ("FixedSupply", "Fixed supply"),
    6: ("AlreadyInUse", "Already in use"),
    7: ("InvalidNumberOfProvidedSigners", "Invalid number of provided signers"),
    8: ("InvalidNumberOfRequiredSigners", "Invalid number of required signers"),
    9: ("UninitializedState", "State is uninitialized"),
    10: ("NativeNotSupported", "Instruction does not support native tokens"),
    11: ("NonNativeHasBalance", "Non-native account can only be closed if its balance is zero"),
    12: ("InvalidInstruction", "Invalid instruction"),
    13: ("InvalidState", "State is invalid for requested operation"),
    14: ("Overflow", "Operation overflowed"),
    15: ("AuthorityTypeNotSupported", "Account does not support specified authority type"),
    16: ("MintCannotFreeze", "This token mint cannot freeze accounts"),
    17: ("AccountFrozen", "Account is frozen"),
    18: ("MintDecimalsMismatch", "The provided decimals value different from the Mint decimals"),
    19: ("NonNativeNotSupported", "Instruction does not support non-native tokens"),
}

ASSOCIATED_TOKEN_ERRORS = {
    0: ("InvalidOwner", "Associated token account owner does not match address derivation"),
}

PROGRAM_ERROR_TABLES = {
    SYSTEM_PROGRAM_ID: ("System", SYSTEM_PROGRAM_ERRORS),
    ASSOCIATED_TOKEN_PROGRAM_ID: ("AssociatedToken", ASSOCIATED_TOKEN_ERRORS),
    **{pid: ("Token", SPL_TOKEN_ERRORS) for pid in SPL_TOKEN_PROGRAM_IDS},
}

SOLANA_NATIVE_ERRORS = {
    "ComputationalBudgetExceeded": "Transaction compute unit limit was exceeded",
    "InsufficientFundsForRent": "Account does not have enough lamports to be rent-exempt",
    "ProgramFailedToComplete": "Program execution failed to complete within limits",
    "InvalidAccountData": "Instruction passed invalid or corrupted account data",
    "MissingRequiredSignature": "An account required to sign did not sign the transaction",
}

CUSTOM_ERR_RE = re.compile(r"Custom\((\d+)\)")
HEX_ERR_RE = re.compile(r"custom program error: (0x[0-9a-fA-F]+)")


def decode_solana_error(error_payload: Any, program_id: Optional[str] = None) -> ErrorInfo:
    """
    Decodes a raw Solana RPC simulation error into a structured ErrorInfo object.
    Supports Anchor standard codes, DEX error codes, and native runtime errors.
    """
    err_str = str(error_payload)

    # 1. Check Native Errors
    for nat_key, nat_desc in SOLANA_NATIVE_ERRORS.items():
        if nat_key in err_str:
            return ErrorInfo(
                error_type="Native",
                code=0,
                name=nat_key,
                description=nat_desc,
                program_id=program_id,
            )

    # 2. Extract numeric custom code
    code: Optional[int] = None
    if isinstance(error_payload, int):
        code = error_payload
    elif isinstance(error_payload, dict):
        # Extract from InstructionError or nested Custom dict
        if "InstructionError" in error_payload:
            inst_err = error_payload["InstructionError"]
            if isinstance(inst_err, list) and len(inst_err) > 1 and isinstance(inst_err[1], dict):
                code = inst_err[1].get("Custom")
        elif "Custom" in error_payload:
            code = error_payload.get("Custom")
    elif isinstance(error_payload, str) and error_payload.strip().isdigit():
        code = int(error_payload.strip())
    else:
        m_cust = CUSTOM_ERR_RE.search(err_str)
        if m_cust:
            code = int(m_cust.group(1))
        elif "'Custom': " in err_str:
            m_dict = re.search(r"['\"]Custom['\"]\s*:\s*(\d+)", err_str)
            if m_dict:
                code = int(m_dict.group(1))
        else:
            m_hex = HEX_ERR_RE.search(err_str)
            if m_hex:
                code = int(m_hex.group(1), 16)
            elif err_str.strip().startswith("0x"):
                try:
                    code = int(err_str.strip(), 16)
                except ValueError:
                    pass

    if code is not None:
        # Native programs with their own small error enums
        if program_id in PROGRAM_ERROR_TABLES:
            err_type, table = PROGRAM_ERROR_TABLES[program_id]
            if code in table:
                name, desc = table[code]
                return ErrorInfo(error_type=err_type, code=code, name=name, description=desc, program_id=program_id)

        # Check Anchor Standard
        if code in ANCHOR_STANDARD_ERRORS:
            name, desc = ANCHOR_STANDARD_ERRORS[code]
            return ErrorInfo(error_type="Anchor", code=code, name=name, description=desc, program_id=program_id)

        # Check Common DEX
        if code in COMMON_DEX_ERRORS:
            name, desc = COMMON_DEX_ERRORS[code]
            return ErrorInfo(error_type="DEX", code=code, name=name, description=desc, program_id=program_id)

        # Unregistered Custom Program Error
        return ErrorInfo(
            error_type="Custom",
            code=code,
            name=f"Custom({code})",
            description=f"Program-defined custom error code {code} (0x{code:x})",
            program_id=program_id,
        )

    return ErrorInfo(
        error_type="Unknown",
        code=-1,
        name="UnknownError",
        description=err_str,
        program_id=program_id,
    )
