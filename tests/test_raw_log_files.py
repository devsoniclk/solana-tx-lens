import json
import subprocess
import sys
from pathlib import Path

from solana_tx_lens import SolanaSimulator

REPO_ROOT = Path(__file__).parent.parent
JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
RAY = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
CB = "ComputeBudget111111111111111111111111111111"

SWAP_LOGS = [
    f"Program {CB} invoke [1]",
    f"Program {CB} success",
    f"Program {JUP} invoke [1]",
    "Program log: Instruction: Route",
    f"Program {RAY} invoke [2]",
    f"Program {TOKEN} invoke [3]",
    "Program log: Instruction: Transfer",
    f"Program {TOKEN} consumed 4645 of 150000 compute units",
    f"Program {TOKEN} success",
    f"Program {RAY} consumed 30000 of 160000 compute units",
    f"Program {RAY} success",
    f"Program {JUP} consumed 190000 of 199850 compute units",
    f"Program {JUP} success",
]


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "solana_tx_lens.cli", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env={"PYTHONPATH": str(REPO_ROOT)},
        check=False,
    )


def test_compute_units_come_from_logs_when_units_consumed_is_missing():
    res = SolanaSimulator.parse_raw_simulation({"logs": SWAP_LOGS, "err": None})
    # Top level invocations only; the inner CPIs are part of Jupiter's 190,000.
    assert res.total_compute_units == 190_000
    assert res.health.cu_utilization_pct == 95.0


def test_reported_units_consumed_still_wins():
    res = SolanaSimulator.parse_raw_simulation({"logs": SWAP_LOGS, "err": None, "unitsConsumed": 190_150})
    assert res.total_compute_units == 190_150


def test_cli_simulate_raw_log_file_reports_compute_units(tmp_path):
    log_file = tmp_path / "swap.log"
    log_file.write_text("\n".join(SWAP_LOGS) + "\n")

    res = _run_cli("simulate", str(log_file), "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["total_compute_units"] == 190_000


FAILED_SWAP_LOGS = [
    f"Program {JUP} invoke [1]",
    "Program log: Instruction: Route",
    f"Program {RAY} invoke [2]",
    f"Program {RAY} consumed 30000 of 160000 compute units",
    f"Program {RAY} failed: custom program error: 0x1771",
    f"Program {JUP} consumed 52000 of 200000 compute units",
    f"Program {JUP} failed: custom program error: 0x1771",
]


def test_failure_comes_from_logs_when_err_is_missing():
    res = SolanaSimulator.parse_raw_simulation({"logs": FAILED_SWAP_LOGS})
    assert res.success is False
    assert res.error.code == 6001
    assert res.error.name == "SlippageExceeded"
    assert res.error.program_id == RAY
    assert res.health.status == "CRITICAL_FAILURE"


def test_reported_err_still_wins():
    # An explicit null err from the RPC means the transaction succeeded.
    res = SolanaSimulator.parse_raw_simulation({"logs": FAILED_SWAP_LOGS, "err": None, "unitsConsumed": 52_000})
    assert res.success is True


def test_cli_simulate_failed_raw_log_file_reports_failure(tmp_path):
    log_file = tmp_path / "failed_swap.log"
    log_file.write_text("\n".join(FAILED_SWAP_LOGS) + "\n")

    res = _run_cli("simulate", str(log_file), "--json")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["success"] is False
    assert data["error"]["name"] == "SlippageExceeded"


def _optimize_json(path):
    res = _run_cli("optimize", str(path), "--json")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_cli_optimize_log_file_uses_the_transaction_total(tmp_path):
    # The first "consumed" line belongs to the innermost CPI (4,645 CUs);
    # sizing the limit from it would make the transaction run out of CUs.
    log_file = tmp_path / "swap.log"
    log_file.write_text("\n".join(SWAP_LOGS) + "\n")

    opt = _optimize_json(log_file)
    assert opt["simulated_cus"] == 190_000
    assert opt["recommended_limit"] >= 190_000


def test_cli_optimize_reads_a_saved_rpc_response(tmp_path):
    rpc_file = tmp_path / "rpc.json"
    rpc_file.write_text(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "context": {"slot": 1},
                    "value": {"err": None, "logs": SWAP_LOGS, "unitsConsumed": 190_150},
                },
            }
        )
    )
    assert _optimize_json(rpc_file)["simulated_cus"] == 190_150


def test_cli_optimize_reads_simulate_json_output(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(
        SolanaSimulator.parse_raw_simulation({"logs": SWAP_LOGS, "err": None, "unitsConsumed": 190_150}).to_json()
    )
    assert _optimize_json(report)["simulated_cus"] == 190_150
