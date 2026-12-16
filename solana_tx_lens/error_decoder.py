import re
from typing import Any, Dict, Optional
from .models import ErrorInfo

# Framework error codes from anchor-lang (lang/src/error.rs, ErrorCode enum).
# Program-defined errors start at ERROR_CODE_OFFSET (6000).
ANCHOR_STANDARD_ERRORS = {
    # Instructions
    100: ("InstructionMissing", "8 byte instruction identifier not provided"),
    101: ("InstructionFallbackNotFound", "Fallback functions are not supported"),
    102: ("InstructionDidNotDeserialize", "The program could not deserialize the given instruction"),
    103: ("InstructionDidNotSerialize", "The program could not serialize the given instruction"),
    # IDL instructions
    1000: ("IdlInstructionStub", "The program was compiled without idl instructions"),
    1001: ("IdlInstructionInvalidProgram", "Invalid program given to the IDL instruction"),
    1002: ("IdlAccountNotEmpty", "IDL account must be empty in order to resize, try closing first"),
    # Event instructions
    1500: ("EventInstructionStub", "The program was compiled without `event-cpi` feature"),
    # Constraints
    2000: ("ConstraintMut", "A mut constraint was violated"),
    2001: ("ConstraintHasOne", "A has one constraint was violated"),
    2002: ("ConstraintSigner", "A signer constraint was violated"),
    2003: ("ConstraintRaw", "A raw constraint was violated"),
    2004: ("ConstraintOwner", "An owner constraint was violated"),
    2005: ("ConstraintRentExempt", "A rent exemption constraint was violated"),
    2006: ("ConstraintSeeds", "A seeds constraint was violated"),
    2007: ("ConstraintExecutable", "An executable constraint was violated"),
    2008: ("ConstraintState", "Deprecated state constraint error"),
    2009: ("ConstraintAssociated", "An associated constraint was violated"),
    2010: ("ConstraintAssociatedInit", "An associated init constraint was violated"),
    2011: ("ConstraintClose", "A close constraint was violated"),
    2012: ("ConstraintAddress", "An address constraint was violated"),
    2013: ("ConstraintZero", "Expected zero account discriminant"),
    2014: ("ConstraintTokenMint", "A token mint constraint was violated"),
    2015: ("ConstraintTokenOwner", "A token owner constraint was violated"),
    2016: ("ConstraintMintMintAuthority", "A mint mint authority constraint was violated"),
    2017: ("ConstraintMintFreezeAuthority", "A mint freeze authority constraint was violated"),
    2018: ("ConstraintMintDecimals", "A mint decimals constraint was violated"),
    2019: ("ConstraintSpace", "A space constraint was violated"),
    2020: ("ConstraintAccountIsNone", "A required account for the constraint is None"),
    2021: ("ConstraintTokenTokenProgram", "A token account token program constraint was violated"),
    2022: ("ConstraintMintTokenProgram", "A mint token program constraint was violated"),
    2023: (
        "ConstraintAssociatedTokenTokenProgram",
        "An associated token account token program constraint was violated",
    ),
    # Require macros
    2500: ("RequireViolated", "A require expression was violated"),
    2501: ("RequireEqViolated", "A require_eq expression was violated"),
    2502: ("RequireKeysEqViolated", "A require_keys_eq expression was violated"),
    2503: ("RequireNeqViolated", "A require_neq expression was violated"),
    2504: ("RequireKeysNeqViolated", "A require_keys_neq expression was violated"),
    2505: ("RequireGtViolated", "A require_gt expression was violated"),
    2506: ("RequireGteViolated", "A require_gte expression was violated"),
    # Accounts
    3000: ("AccountDiscriminatorAlreadySet", "The account discriminator was already set on this account"),
    3001: ("AccountDiscriminatorNotFound", "No discriminator was found on the account"),
    3002: ("AccountDiscriminatorMismatch", "Account discriminator did not match what was expected"),
    3003: ("AccountDidNotDeserialize", "Failed to deserialize the account"),
    3004: ("AccountDidNotSerialize", "Failed to serialize the account"),
    3005: ("AccountNotEnoughKeys", "Not enough account keys given to the instruction"),
    3006: ("AccountNotMutable", "The given account is not mutable"),
    3007: ("AccountOwnedByWrongProgram", "The given account is owned by a different program than expected"),
    3008: ("InvalidProgramId", "Program ID was not as expected"),
    3009: ("InvalidProgramExecutable", "Program account is not executable"),
    3010: ("AccountNotSigner", "The given account did not sign"),
    3011: ("AccountNotSystemOwned", "The given account is not owned by the system program"),
    3012: ("AccountNotInitialized", "The program expected this account to be already initialized"),
    3013: ("AccountNotProgramData", "The given account is not a program data account"),
    3014: ("AccountNotAssociatedTokenAccount", "The given account is not the associated token account"),
    3015: ("AccountSysvarMismatch", "The given public key does not match the required sysvar"),
    3016: (
        "AccountReallocExceedsLimit",
        "The account reallocation exceeds the MAX_PERMITTED_DATA_INCREASE limit",
    ),
    3017: ("AccountDuplicateReallocs", "The account was duplicated for more than one reallocation"),
    # Miscellaneous
    4100: ("DeclaredProgramIdMismatch", "The declared program id does not match the actual program id"),
    4101: (
        "TryingToInitPayerAsProgramAccount",
        "You cannot/should not initialize the payer account as a program account",
    ),
    4102: ("InvalidNumericConversion", "Error during numeric conversion"),
    # Deprecated
    5000: ("Deprecated", "The API being used is deprecated and should no longer be used"),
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
CUSTOM_KEY_RE = re.compile(r"['\"]Custom['\"]\s*:\s*(\d+)")
HEX_ERR_RE = re.compile(r"custom program error: (0x[0-9a-fA-F]+)", re.IGNORECASE)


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
        m_dict = CUSTOM_KEY_RE.search(err_str)
        if m_cust:
            code = int(m_cust.group(1))
        elif m_dict:
            # Matches both Python reprs ('Custom': 1) and raw RPC JSON ("Custom":1)
            code = int(m_dict.group(1))
        else:
            m_hex = HEX_ERR_RE.search(err_str)
            if m_hex:
                code = int(m_hex.group(1), 16)
            elif err_str.strip().lower().startswith("0x"):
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
