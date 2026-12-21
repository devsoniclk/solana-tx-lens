from solana_tx_lens.diff_engine import compute_account_diffs
from solana_tx_lens.simulator import SolanaSimulator

TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def test_parse_raw_simulation_handles_null_accounts():
    # simulateTransaction returns null in "accounts" for every requested
    # address that does not exist after the simulation (for example an
    # account the transaction closed).
    sim = {
        "err": None,
        "unitsConsumed": 3_000,
        "logs": [],
        "accounts": [
            None,
            {"lamports": 2_039_280, "owner": TOKEN, "data": ["", "base64"], "executable": False, "rentEpoch": 0},
        ],
    }
    res = SolanaSimulator.parse_raw_simulation(sim)
    assert res.success is True
    assert res.total_compute_units == 3_000


def test_compute_account_diffs_skips_null_entries():
    post = [None, {"pubkey": "Acct", "lamports": 10, "owner": "o", "data": ""}]
    diffs = compute_account_diffs([None], post)
    assert [d.pubkey for d in diffs] == ["Acct"]
