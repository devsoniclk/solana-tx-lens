"""Fee totals must match what the runtime charges."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from solana_tx_lens.fee_guide import generate_fee_guide
from solana_tx_lens.optimizer import (
    optimize_compute_budget,
    priority_fee_lamports,
    transaction_fee_lamports,
)


@pytest.mark.parametrize(
    "limit, price, expected",
    [
        (200_000, 0, 0),
        (200_000, 1, 1),          # 0.2 lamports rounds up to 1
        (138_000, 1_000, 138),    # exact
        (1_000_001, 1, 2),        # just over one lamport
        (999_999, 1, 1),
        (1_400_000, 2_000_000, 2_800_000),
    ],
)
def test_priority_fee_rounds_up_like_the_runtime(limit, price, expected):
    assert priority_fee_lamports(limit, price) == expected


def test_large_values_stay_exact():
    # Float division drifted for big products; integer math does not.
    assert priority_fee_lamports(1_400_000, 10**12 + 1) == 1_400_000_000_002


def test_transaction_fee_counts_every_signature():
    assert transaction_fee_lamports(200_000, 0) == 5_000
    assert transaction_fee_lamports(200_000, 0, num_signatures=3) == 15_000
    with pytest.raises(ValueError):
        transaction_fee_lamports(200_000, 0, num_signatures=0)


def test_optimizer_low_tier_is_rounded_up():
    # 1,000 CUs * 1,000 micro-lamports = 1 lamport; 1,500 CUs is 1.5 -> 2.
    opt = optimize_compute_budget(1_000, safety_buffer_pct=0.3)  # limit 2,000
    assert opt.recommended_limit == 2_000
    assert opt.estimated_tx_fees_sol["low"] == round(5_002 / 1e9, 9)


def test_fee_guide_totals_and_signatures():
    guide = generate_fee_guide(estimated_cus=200_000, tx_type="dex_swap", num_signatures=2)
    assert guide.recommended_cu_limit == 230_000
    assert guide.num_signatures == 2
    high = next(t for t in guide.priority_fee_tiers if t.tier == "high")
    assert high.total_fee_lamports == 2 * 5_000 + 23_000
    assert high.total_fee_sol == 0.000033


def test_fee_guide_recommendation_uses_the_real_total():
    # The text used to say "~0.000025 SOL total" whatever the limit was.
    small = generate_fee_guide(estimated_cus=100_000, tx_type="dex_swap")
    big = generate_fee_guide(estimated_cus=1_000_000, tx_type="dex_swap")
    small_high = next(t for t in small.priority_fee_tiers if t.tier == "high").total_fee_lamports
    big_high = next(t for t in big.priority_fee_tiers if t.tier == "high").total_fee_lamports
    assert f"{small_high / 1e9:.6f} SOL total" in small.recommendation
    assert f"{big_high / 1e9:.6f} SOL total" in big.recommendation
    assert small.recommendation != big.recommendation

    generic = generate_fee_guide(estimated_cus=100_000, tx_type="generic")
    medium = next(t for t in generic.priority_fee_tiers if t.tier == "medium").total_fee_lamports
    assert f"{medium / 1e9:.6f} SOL total" in generic.recommendation


def test_fee_guide_warns_when_estimate_exceeds_the_cap():
    guide = generate_fee_guide(estimated_cus=2_000_000)
    assert guide.recommended_cu_limit == 1_400_000
    assert guide.recommendation.startswith("Warning: 2,000,000 CUs is above the 1,400,000 CU")
    assert "Warning" not in generate_fee_guide(estimated_cus=1_000_000).recommendation


@pytest.mark.parametrize("kwargs", [{"num_signatures": 0}, {"safety_buffer_pct": -0.5}])
def test_fee_guide_rejects_bad_arguments(kwargs):
    with pytest.raises(ValueError):
        generate_fee_guide(**kwargs)


def _cli(*args):
    repo_root = Path(__file__).parent.parent
    return subprocess.run(
        [sys.executable, "-m", "solana_tx_lens.cli", "fee-guide", *args],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        env={"PYTHONPATH": str(repo_root)},
    )


def test_cli_signatures_flag():
    res = _cli("--cus", "200000", "--signatures", "2", "--json")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["num_signatures"] == 2
    assert data["priority_fee_tiers"][0]["total_fee_lamports"] == 10_000


def test_cli_rejects_zero_signatures():
    res = _cli("--signatures", "0")
    assert res.returncode == 2
    assert "--signatures must be at least 1" in res.stderr


def test_cli_table_shows_lamport_precision():
    res = _cli("--cus", "200000", "--type", "generic")
    assert res.returncode == 0, res.stderr
    assert "0.000005000 SOL" in res.stdout  # min tier: base fee only
