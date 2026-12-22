from __future__ import annotations

import base64
import binascii
import json
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional
from .contention import audit_account_contention
from .cpi_parser import parse_cpi_tree
from .diff_engine import compute_account_diffs, compute_token_diffs, parse_token_transfers_from_logs
from .error_decoder import decode_solana_error
from .events import decode_program_events_and_returns
from .guard import assess_simulation_health
from .mev_radar import scan_mev_vulnerabilities
from .models import CPIInvocation, SimulationResult
from .optimizer import optimize_compute_budget
from .route_analyzer import analyze_swap_route
from .snapshot import create_account_snapshot_delta
from .stress_tester import stress_test_simulation

# Smallest legacy transaction on the wire: signature count (1) + one
# signature (64) + header (3) + account count (1) + fee payer (32) +
# recent blockhash (32) + instruction count (1).
MIN_TRANSACTION_BYTES = 134


def _innermost_failed(nodes: List[CPIInvocation]) -> Optional[CPIInvocation]:
    """Returns the deepest invocation marked failed, searching depth-first."""
    for node in nodes:
        if node.failed:
            return _innermost_failed(node.children) or node
        inner = _innermost_failed(node.children)
        if inner:
            return inner
    return None


def _unwrap_rpc_response(payload: Any) -> Any:
    """Returns the simulation value from a saved simulateTransaction response.

    Accepts the full JSON-RPC response ({"jsonrpc", "result": {"context",
    "value"}}), its result object ({"context", "value"}) or the value itself.
    """
    if not isinstance(payload, dict) or "logs" in payload or "err" in payload:
        return payload
    if "jsonrpc" in payload and "error" in payload:
        raise RuntimeError(f"RPC simulation call failed: {payload['error']}")
    result = payload.get("result")
    if isinstance(result, dict):
        payload = result
    value = payload.get("value")
    if isinstance(value, dict) and "context" in payload:
        return value
    return payload


class SolanaSimulator:
    """
    Headless Solana transaction simulator and diagnostic client.
    Interacts with standard Solana JSON-RPC without third-party dependencies.
    """

    def __init__(self, rpc_url: str = "https://api.mainnet-beta.solana.com", timeout: int = 15):
        self.rpc_url = rpc_url
        self.timeout = timeout

    def simulate_encoded_transaction(self, tx_base64: str) -> SimulationResult:
        """
        Submits simulateTransaction to the RPC endpoint and decodes the result.
        """
        try:
            raw_tx = base64.b64decode(tx_base64, validate=True)
        except (binascii.Error, ValueError, TypeError):
            raw_tx = b""
        if len(raw_tx) < MIN_TRANSACTION_BYTES:
            preview = tx_base64 if len(str(tx_base64)) <= 64 else f"{str(tx_base64)[:61]}..."
            raise ValueError(f"Expected a base64 encoded transaction, got {preview!r}")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "simulateTransaction",
            "params": [
                tx_base64,
                {
                    "encoding": "base64",
                    "sigVerify": False,
                    "replaceRecentBlockhash": True,
                    "accounts": {
                        "encoding": "base64",
                        "addresses": [],
                    },
                },
            ],
        }

        # urllib also opens file://, ftp:// and data: URLs; only talk JSON-RPC
        # over HTTP(S) so a supplied rpc_url cannot read local files.
        if urllib.parse.urlsplit(self.rpc_url).scheme.lower() not in ("http", "https"):
            raise ValueError(f"rpc_url must be an http:// or https:// URL, got {self.rpc_url!r}")

        req = urllib.request.Request(
            self.rpc_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )

        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if "error" in data:
            raise RuntimeError(f"RPC simulation call failed: {data['error']}")

        val = data.get("result", {}).get("value", {})
        return self.parse_raw_simulation(val)

    @staticmethod
    def parse_raw_simulation(
        sim_value: Dict[str, Any],
        pre_accounts: Optional[List[Dict[str, Any]]] = None,
        pre_token_balances: Optional[List[Dict[str, Any]]] = None,
        post_token_balances: Optional[List[Dict[str, Any]]] = None,
        account_keys: Optional[List[Dict[str, Any]]] = None,
    ) -> SimulationResult:
        """
        Parses a raw RPC simulation value dictionary into a structured SimulationResult,
        including account diffs, token balance deltas, pre-flight security health checks,
        dynamic compute budget optimization, and write-lock contention audit.
        """
        sim_value = _unwrap_rpc_response(sim_value)
        logs = sim_value.get("logs", []) or []
        err = sim_value.get("err")

        cpi_roots = parse_cpi_tree(logs)
        if "err" not in sim_value:
            # Raw log files carry no err either. A failed top level
            # instruction fails the whole transaction.
            failed_root = next((root for root in cpi_roots if root.failed), None)
            if failed_root is not None:
                err = failed_root.error_message or "Transaction failed"
        units_consumed = sim_value.get("unitsConsumed")
        if units_consumed is None:
            # Raw log files carry no unitsConsumed. Each top level
            # invocation logs a total that already includes its CPIs.
            units_consumed = sum(root.consumed_cus for root in cpi_roots)
        post_accounts = sim_value.get("accounts", []) or []
        account_diffs = compute_account_diffs(pre_accounts or [], post_accounts)

        # Extract token balances if provided directly or embedded in sim_value
        pre_tb = pre_token_balances or sim_value.get("preTokenBalances", []) or []
        post_tb = post_token_balances or sim_value.get("postTokenBalances", []) or []
        token_diffs = compute_token_diffs(pre_tb, post_tb)

        if not token_diffs and logs:
            token_diffs = parse_token_transfers_from_logs(logs)

        error_info = None
        if err:
            # A failed CPI aborts the transaction with the callee's error, which the
            # outer programs then report too. Attribute the code to the innermost
            # failed invocation so program-specific tables (SPL Token, System) apply.
            failing = _innermost_failed(cpi_roots)
            error_info = decode_solana_error(err, failing.program_id if failing else None)

        max_cus = 200_000 if units_consumed <= 200_000 else 1_400_000

        # Compute budget optimization
        optimization = optimize_compute_budget(units_consumed, default_limit=max_cus)

        # Contention audit
        keys = account_keys or sim_value.get("accountKeys") or sim_value.get("accounts")
        contention = None
        if keys and isinstance(keys, list):
            # Format could be list of dicts or list of strings
            formatted_keys = []
            for k in keys:
                if isinstance(k, dict):
                    formatted_keys.append(k)
                elif isinstance(k, str):
                    formatted_keys.append({"pubkey": k, "signer": False, "writable": True})
            contention = audit_account_contention(formatted_keys, raw_logs=logs)

        result = SimulationResult(
            success=(err is None),
            total_compute_units=units_consumed,
            max_compute_units=max_cus,
            cpi_roots=cpi_roots,
            account_diffs=account_diffs,
            token_diffs=token_diffs,
            error=error_info,
            optimization=optimization,
            contention=contention,
            raw_logs=logs,
        )

        result.health = assess_simulation_health(result)
        result.mev_radar = scan_mev_vulnerabilities(result)
        result.route = analyze_swap_route(result)
        result.events_report = decode_program_events_and_returns(logs)
        result.shadow_snapshot = create_account_snapshot_delta(
            pre_accounts or [],
            post_accounts,
            account_keys=[k.get("pubkey") if isinstance(k, dict) else str(k) for k in (keys or [])] if keys else None,
        )
        result.stress_test = stress_test_simulation(result)
        return result
