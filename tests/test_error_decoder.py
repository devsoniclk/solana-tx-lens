from solana_tx_lens.error_decoder import decode_solana_error


def test_decode_anchor_standard_error():
    err = decode_solana_error("InstructionError(0, Custom(2000))")
    assert err.error_type == "Anchor"
    assert err.code == 2000
    assert err.name == "ConstraintMut"
    assert "mut constraint" in err.description


def test_decode_dex_slippage_error_numeric():
    err = decode_solana_error("InstructionError(1, Custom(6001))")
    assert err.error_type == "DEX"
    assert err.code == 6001
    assert err.name == "SlippageExceeded"
    assert "Slippage tolerance" in err.description


def test_decode_dex_slippage_error_hex():
    # 0x1771 == 6001
    err = decode_solana_error("custom program error: 0x1771")
    assert err.error_type == "DEX"
    assert err.code == 6001
    assert err.name == "SlippageExceeded"


def test_decode_native_compute_budget_error():
    err = decode_solana_error("Program failed to complete: ComputationalBudgetExceeded")
    assert err.error_type == "Native"
    assert err.name == "ComputationalBudgetExceeded"
    assert "compute unit limit was exceeded" in err.description


def test_decode_anchor_codes_use_real_numbering():
    # Anchor's ErrorCode enum: constraints 2000+, require macros 2500+, accounts 3000+
    cases = {
        "custom program error: 0x7d6": (2006, "ConstraintSeeds"),
        "custom program error: 0xbbf": (3007, "AccountOwnedByWrongProgram"),
        "custom program error: 0xbc4": (3012, "AccountNotInitialized"),
        "custom program error: 0x9c5": (2501, "RequireEqViolated"),
        "custom program error: 0x1004": (4100, "DeclaredProgramIdMismatch"),
        "custom program error: 0x65": (101, "InstructionFallbackNotFound"),
    }
    for payload, (code, name) in cases.items():
        err = decode_solana_error(payload)
        assert err.error_type == "Anchor", payload
        assert err.code == code
        assert err.name == name


def test_codes_from_old_misnumbered_table_are_not_anchor_errors():
    # 200 and 406 are not Anchor framework codes; they must not be labelled as such.
    for code in (200, 206, 302, 406):
        err = decode_solana_error(code)
        assert err.error_type == "Custom"
        assert err.name == f"Custom({code})"


def test_decode_raw_rpc_json_string():
    err = decode_solana_error('{"InstructionError":[2,{"Custom":3012}]}')
    assert err.error_type == "Anchor"
    assert err.code == 3012
    assert err.name == "AccountNotInitialized"


def test_decode_rpc_dict_payload():
    err = decode_solana_error({"InstructionError": [0, {"Custom": 6001}]})
    assert err.code == 6001
    assert err.name == "SlippageExceeded"


def test_decode_uppercase_hex():
    err = decode_solana_error("0X7D0")
    assert err.code == 2000
    assert err.name == "ConstraintMut"
