from solana_tx_lens.diff_engine import (
    compute_account_diffs,
    compute_token_diffs,
    parse_token_transfers_from_logs,
)


def test_compute_account_diffs_lamport_transfer():
    pre = [{"pubkey": "AccountA", "lamports": 1_000_000_000, "owner": "11111111111111111111111111111111"}]
    post = [{"pubkey": "AccountA", "lamports": 900_000_000, "owner": "11111111111111111111111111111111"}]

    diffs = compute_account_diffs(pre, post)
    assert len(diffs) == 1
    assert diffs[0].pubkey == "AccountA"
    assert diffs[0].lamports_delta == -100_000_000


def test_compute_token_diffs_pre_post():
    pre = [
        {
            "account": "TokenAcc1",
            "mint": "USDC_MINT",
            "owner": "OwnerX",
            "uiTokenAmount": {"uiAmount": 250.0, "decimals": 6},
        }
    ]
    post = [
        {
            "account": "TokenAcc1",
            "mint": "USDC_MINT",
            "owner": "OwnerX",
            "uiTokenAmount": {"uiAmount": 100.0, "decimals": 6},
        },
        {
            "account": "TokenAcc2",
            "mint": "SOL_MINT",
            "owner": "OwnerX",
            "uiTokenAmount": {"uiAmount": 1.25, "decimals": 9},
        },
    ]

    diffs = compute_token_diffs(pre, post)
    assert len(diffs) == 2

    # Verify deltas
    diff_map = {d.account: d for d in diffs}
    assert diff_map["TokenAcc1"].delta == -150.0
    assert diff_map["TokenAcc1"].decimals == 6

    assert diff_map["TokenAcc2"].delta == 1.25
    assert diff_map["TokenAcc2"].decimals == 9


def test_parse_token_transfers_from_logs():
    logs = [
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA invoke [2]",
        "Program log: Instruction: TransferChecked: 15000000",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA success",
    ]
    transfers = parse_token_transfers_from_logs(logs)
    assert len(transfers) == 1
    assert transfers[0].delta == 15000000.0


def _rpc_token_balance(raw_amount, decimals=9):
    ui = int(raw_amount) / 10**decimals
    return {
        "accountIndex": 2,
        "mint": "So11111111111111111111111111111111111111112",
        "owner": "Owner1111111111111111111111111111111111111",
        "uiTokenAmount": {
            "amount": raw_amount,
            "decimals": decimals,
            "uiAmount": ui,
            "uiAmountString": str(ui),
        },
    }


def test_compute_token_diffs_uses_exact_raw_amounts():
    # uiAmount is an f64. On a 12.3M token balance with 9 decimals a one unit
    # change is below float resolution and the transfer used to vanish.
    diffs = compute_token_diffs(
        [_rpc_token_balance("12345678901234567")], [_rpc_token_balance("12345678901234568")]
    )
    assert len(diffs) == 1
    assert diffs[0].delta == 1e-9


def test_compute_token_diffs_delta_is_not_skewed_by_float_rounding():
    diffs = compute_token_diffs(
        [_rpc_token_balance("9000000000000000001")], [_rpc_token_balance("9000000000000500001")]
    )
    assert diffs[0].delta == 0.0005


def test_compute_token_diffs_raw_amount_for_new_account():
    diffs = compute_token_diffs([], [_rpc_token_balance("1500000", decimals=6)])
    assert diffs[0].pre_amount == 0.0
    assert diffs[0].post_amount == 1.5
    assert diffs[0].delta == 1.5


def test_transfer_logs_without_an_amount_add_no_token_diff():
    # The SPL Token program logs only "Instruction: Transfer"; it never
    # logs the amount, so there is no balance change to report.
    logs = [
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA invoke [1]",
        "Program log: Instruction: Transfer",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA consumed 4645 of 200000 compute units",
        "Program TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA success",
    ]
    assert parse_token_transfers_from_logs(logs) == []
    assert parse_token_transfers_from_logs(logs + ["Program log: Instruction: TransferChecked: 0"]) == []
