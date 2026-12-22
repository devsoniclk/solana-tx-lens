from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Optional
from .access_list import analyze_access_list
from .bundle import BundleSimulator
from .compression import audit_compression_tree
from .contention import audit_account_contention
from .error_decoder import decode_solana_error
from .events import b58decode, decode_program_events_and_returns
from .fee_guide import generate_fee_guide
from .flamegraph import (
    build_flamegraph_from_logs,
    render_ascii_flamegraph,
    render_svg_flamegraph,
)
from .html_report import render_bundle_html_report, render_html_report
from .idl_decoder import AnchorIDLRegistry, get_default_idl_registry
from .mcp_server import SolanaLensMCPServer
from .mev_radar import scan_mev_vulnerabilities
from .optimizer import optimize_compute_budget
from .policy import verify_simulation_policy
from .route_analyzer import analyze_swap_route
from .simulator import SolanaSimulator
from .snapshot import create_account_snapshot_delta
from .stress_tester import stress_test_simulation
from .token_extensions import inspect_token_extensions
from .visualizer import render_cpi_mermaid_flowchart, render_cpi_mermaid_sequence, render_simulation_report
from .zero_copy import audit_zero_copy_layout


def _json_file_or_address(target: str, what: str) -> Optional[Any]:
    """Returns the parsed JSON file at ``target``, or None if ``target`` is an address.

    Exits with an error for a file that is not valid JSON and for a target
    that is neither a file nor a base58 address, such as a mistyped path,
    instead of auditing the file name as if it were an account.
    """
    if os.path.isfile(target):
        try:
            with open(target, "r") as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            sys.exit(f"sol-lens: cannot read {what} file {target}: {e}")
    try:
        if len(b58decode(target)) == 32:
            return None
    except ValueError:
        pass
    sys.exit(f"sol-lens: {target!r} is neither a readable {what} file nor a base58 address")


def _json_file_or_inline(value: str, what: str) -> Any:
    """Returns the JSON in the file at ``value``, or ``value`` parsed as JSON.

    Raises ValueError naming the file and the real decode error for a file
    that is not valid JSON, and for a value that is neither a file nor
    JSON, such as a mistyped path, instead of parsing the path string.
    """
    if os.path.isfile(value):
        try:
            with open(value, "r") as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            raise ValueError(f"cannot read {what} file {value}: {e}") from None
    try:
        return json.loads(value)
    except ValueError:
        raise ValueError(f"{value!r} is neither a readable {what} file nor inline JSON") from None


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sol-lens",
        description="Headless Solana transaction simulation inspector, CPI visualizer, pre-flight MEV guard, fee optimizer, atomic bundle simulator, and MCP server.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # simulate command
    p_sim = subparsers.add_parser(
        "simulate",
        help="Simulate a base64 encoded transaction or analyze a JSON simulation / log file.",
    )
    p_sim.add_argument(
        "target",
        help="Base64 transaction string, or path to JSON simulation output / log file.",
    )
    p_sim.add_argument(
        "--rpc",
        default="https://api.mainnet-beta.solana.com",
        help="Solana RPC endpoint.",
    )
    p_sim.add_argument(
        "--json",
        action="store_true",
        help="Output full structured JSON diagnostic report.",
    )
    p_sim.add_argument(
        "--mermaid",
        action="store_true",
        help="Output GitHub-renderable Mermaid sequence diagram.",
    )
    p_sim.add_argument(
        "--flowchart",
        action="store_true",
        help="Output GitHub-renderable Mermaid flowchart diagram.",
    )
    p_sim.add_argument(
        "--html",
        metavar="FILE",
        default=None,
        help="Generate and save a standalone, dark-themed HTML diagnostic dossier.",
    )

    # bundle command
    p_bnd = subparsers.add_parser(
        "bundle",
        help="Simulate and analyze an atomic multi-transaction bundle (e.g. Jito MEV bundle).",
    )
    p_bnd.add_argument(
        "target",
        help="Path to JSON file containing array of transaction simulation objects in sequential execution order.",
    )
    p_bnd.add_argument(
        "--rpc",
        default="https://api.mainnet-beta.solana.com",
        help="Solana RPC endpoint.",
    )
    p_bnd.add_argument(
        "--json",
        action="store_true",
        help="Output full bundle simulation result as JSON.",
    )
    p_bnd.add_argument(
        "--html",
        metavar="FILE",
        default=None,
        help="Generate and save a standalone, dark-themed HTML diagnostic dossier for the bundle.",
    )

    # mcp command
    p_mcp = subparsers.add_parser(
        "mcp",
        help="Run the standard Model Context Protocol (MCP) JSON-RPC stdio server for AI agents.",
    )
    p_mcp.add_argument(
        "--rpc",
        default="https://api.mainnet-beta.solana.com",
        help="Solana RPC endpoint.",
    )

    # optimize command
    p_opt = subparsers.add_parser(
        "optimize",
        help="Compute optimal SetComputeUnitLimit and priority fee tiers.",
    )
    p_opt.add_argument(
        "target",
        help="Integer compute units consumed, or path to simulation JSON / log file.",
    )
    p_opt.add_argument(
        "--buffer",
        type=float,
        default=0.15,
        help="Safety buffer percentage (default: 0.15 for 15%).",
    )
    p_opt.add_argument(
        "--json",
        action="store_true",
        help="Output optimization recommendation as JSON.",
    )

    # contention command
    p_cnt = subparsers.add_parser(
        "contention",
        help="Audit account write-lock contention and parallel execution bottlenecks.",
    )
    p_cnt.add_argument(
        "target",
        help="Path to JSON file containing simulation or account keys list.",
    )
    p_cnt.add_argument(
        "--json",
        action="store_true",
        help="Output contention audit as JSON.",
    )

    # decode-error command
    p_dec = subparsers.add_parser(
        "decode-error",
        help="Decode a numeric or hex Solana/Anchor error code.",
    )
    p_dec.add_argument("code", help="Error code (e.g. 6001, 0x1771, Custom(6001)).")
    p_dec.add_argument("--program", default=None, help="Optional target program ID.")

    # mev-radar command
    p_mev = subparsers.add_parser(
        "mev-radar",
        help="Scan a transaction simulation for sandwich attacks, excessive slippage, and MEV exposure.",
    )
    p_mev.add_argument("target", help="Base64 transaction string, or path to JSON simulation / log file.")
    p_mev.add_argument("--slippage", type=int, default=None, help="Configured slippage tolerance in basis points (e.g. 50 = 0.50%).")
    p_mev.add_argument("--private", action="store_true", help="Mark as private broadcast (not public validator gossip).")
    p_mev.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="Solana RPC endpoint.")
    p_mev.add_argument("--json", action="store_true", help="Output MEV report as JSON.")

    # route command
    p_rt = subparsers.add_parser(
        "route",
        help="Analyze multi-hop DEX swap routing, token price ratios, and cyclic arbitrage loops.",
    )
    p_rt.add_argument("target", help="Base64 transaction string, or path to JSON simulation / log file.")
    p_rt.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="Solana RPC endpoint.")
    p_rt.add_argument("--mermaid", action="store_true", help="Output route as Mermaid flowchart.")
    p_rt.add_argument("--json", action="store_true", help="Output route report as JSON.")

    # fee-guide command
    p_fg = subparsers.add_parser(
        "fee-guide",
        help="Generate dynamic multi-tier priority fee and Jito MEV tip recommendations.",
    )
    p_fg.add_argument("--cus", type=int, default=200_000, help="Estimated compute units consumed (default: 200,000).")
    p_fg.add_argument("--type", default="dex_swap", choices=["transfer", "dex_swap", "arbitrage", "nft_mint", "generic"], help="Transaction archetype.")
    p_fg.add_argument("--bundle", action="store_true", help="Calculate fees for Jito MEV bundle.")
    p_fg.add_argument("--signatures", type=int, default=1, help="Signatures on the transaction; each adds the 5,000 lamport base fee (default: 1).")
    p_fg.add_argument("--json", action="store_true", help="Output fee guide as JSON.")

    # decode-events command
    p_ev = subparsers.add_parser(
        "decode-events",
        help="Decode Anchor event logs (Program data:) and return data (Program return:) from simulation logs.",
    )
    p_ev.add_argument("target", help="Log file path or JSON simulation file.")
    p_ev.add_argument("--json", action="store_true", help="Output events as JSON.")

    # stress-test command
    p_st = subparsers.add_parser(
        "stress-test",
        help="Stress-test transaction resilience against slippage cliffs, CU truncation, and fee surges.",
    )
    p_st.add_argument("target", help="Base64 transaction or simulation JSON file.")
    p_st.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="Solana RPC endpoint.")
    p_st.add_argument("--slippage", type=int, default=50, help="Target slippage tolerance in basis points (default: 50).")
    p_st.add_argument("--cu-limit", type=int, default=None, help="Configured CU limit to stress-test.")
    p_st.add_argument("--json", action="store_true", help="Output stress test report as JSON.")

    # shadow-diff command
    p_sd = subparsers.add_parser(
        "shadow-diff",
        help="Compute granular account snapshot byte deltas and verify rent-exemption.",
    )
    p_sd.add_argument("target", help="Simulation JSON file containing accounts.")
    p_sd.add_argument("--json", action="store_true", help="Output account snapshot deltas as JSON.")

    # token-extensions command
    p_te = subparsers.add_parser(
        "token-extensions",
        help="Audit Token-2022 extensions, transfer fees, transfer hooks, and permanent delegates.",
    )
    p_te.add_argument("target", help="Token mint pubkey or JSON file containing mint extensions.")
    p_te.add_argument("--program", default="TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", help="Token program ID.")
    p_te.add_argument("--amount", type=float, default=0.0, help="Simulated transfer amount.")
    p_te.add_argument("--decimals", type=int, default=6, help="Token decimals (default: 6).")
    p_te.add_argument("--json", action="store_true", help="Output audit report as JSON.")

    # access-list command
    p_al = subparsers.add_parser(
        "access-list",
        help="Analyze transaction account read/write locks, Sealevel concurrency, and ALT compression.",
    )
    p_al.add_argument("target", help="JSON file containing account keys and lock configuration.")
    p_al.add_argument("--json", action="store_true", help="Output access list report as JSON.")

    # verify-policy command
    p_vp = subparsers.add_parser(
        "verify-policy",
        help="Verify declarative safety policy rules against transaction simulation.",
    )
    p_vp.add_argument("target", help="Base64 transaction or simulation JSON file.")
    p_vp.add_argument("--rules", required=True, help="Path to rules JSON file or inline JSON string.")
    p_vp.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="Solana RPC endpoint.")
    p_vp.add_argument("--json", action="store_true", help="Output policy report as JSON.")

    # zero-copy command
    p_zc = subparsers.add_parser(
        "zero-copy",
        help="Audit account memory layout against Anchor zero_copy and #[repr(C)] alignment constraints.",
    )
    p_zc.add_argument("target", help="JSON file containing struct definition or inline JSON ({struct_name, fields}).")
    p_zc.add_argument("--json", action="store_true", help="Output zero-copy audit report as JSON.")

    # idl command
    p_idl = subparsers.add_parser(
        "idl",
        help="Decode raw instruction data against an Anchor IDL.",
    )
    p_idl.add_argument("program", help="Solana program public key.")
    p_idl.add_argument("--data", required=True, help="Hex-encoded instruction data.")
    p_idl.add_argument("--idl", default=None, help="Path to Anchor IDL JSON file.")
    p_idl.add_argument("--json", action="store_true", help="Output decoded instruction as JSON.")

    # flamegraph command
    p_fg = subparsers.add_parser(
        "flamegraph",
        help="Generate hierarchical Compute Unit execution tree and flamegraph from simulation logs.",
    )
    p_fg.add_argument("target", help="Path to JSON simulation output or raw log file.")
    p_fg.add_argument("--ascii", action="store_true", help="Render formatted ASCII tree with percentage bars.")
    p_fg.add_argument("--svg", default=None, help="Save standalone dark-mode SVG flamegraph to file.")
    p_fg.add_argument("--json", action="store_true", help="Output structured flamegraph report as JSON.")

    # compression command
    p_cm = subparsers.add_parser(
        "compression",
        help="Audit SPL Concurrent Merkle Tree configuration, capacity, account size, and MTU footprint.",
    )
    p_cm.add_argument("--depth", type=int, required=True, help="Merkle tree max depth (e.g. 14, 20, 26, 30).")
    p_cm.add_argument("--buffer", type=int, required=True, help="Concurrent buffer size (e.g. 64, 256, 1024, 2048).")
    p_cm.add_argument("--canopy", type=int, default=0, help="Cached canopy depth levels (default: 0).")
    p_cm.add_argument("--json", action="store_true", help="Output compression audit as JSON.")

    # Multisig Consensus
    p_ms = subparsers.add_parser("multisig", help="Verify multisig threshold or BFT consensus approvals for a transaction.")
    p_ms.add_argument("--signers", default="", help="Comma-separated list of present signer pubkeys.")
    p_ms.add_argument("--threshold", type=int, default=2, help="Required signature threshold.")
    p_ms.add_argument("--total", type=int, default=3, help="Total committee size.")
    p_ms.add_argument("--cert", default=None, help="Path to BFT consensus certificate JSON.")
    p_ms.add_argument("--slashed", default="", help="Comma-separated list of slashed pubkeys.")
    p_ms.add_argument(
        "--validators",
        default=None,
        help="JSON file pinning the BFT validator set: {agent_id: pubkey_hex} or "
        "{agent_id: {\"public_key\": pubkey_hex, \"weight\": n}}. With it, every "
        "precommit signature in --cert is checked.",
    )
    p_ms.add_argument("--json", action="store_true", help="Output as JSON.")

    # Dynamic Priority Fee
    p_pf = subparsers.add_parser("priority-fee", help="Predict dynamic compute unit priority fees across latency percentiles.")
    p_pf.add_argument("--accounts", default="", help="Comma-separated list of writable account pubkeys.")
    p_pf.add_argument("--cu", type=int, default=200000, help="Target compute units (default: 200,000).")
    p_pf.add_argument("--congestion", type=float, default=1.0, help="Cluster congestion multiplier.")
    p_pf.add_argument("--json", action="store_true", help="Output as JSON.")

    args = parser.parse_args()

    if args.command == "mcp":
        server = SolanaLensMCPServer(rpc_url=args.rpc)
        server.run_stdio()

    elif args.command == "bundle":
        with open(args.target, "r") as f:
            data = json.load(f)

        txs = data if isinstance(data, list) else data.get("transactions", [])
        bsim = BundleSimulator(rpc_url=args.rpc)
        res = bsim.simulate_bundle(txs)

        if args.html:
            html_content = res.to_html(title="Solana Atomic Bundle Simulation Dossier")
            with open(args.html, "w", encoding="utf-8") as f:
                f.write(html_content)
            print(f"Bundle diagnostic HTML dossier written to: {args.html}")
        elif args.json:
            print(res.to_json(indent=2))
        else:
            print("==================================================")
            print(" ATOMIC MULTI-TRANSACTION BUNDLE SIMULATION")
            print("==================================================")
            status_str = "PASSED (ATOMIC)" if res.success else f"REVERTED at Tx #{res.reverted_at_index}"
            print(f"Status:             {status_str}")
            print(f"Transactions:       {res.transaction_count}")
            print(f"Cumulative CUs:     {res.total_compute_units:,}")
            if res.jito_tip.is_valid_jito_tip:
                print(f"Jito Tip Detected:  {res.jito_tip.tip_sol:.4f} SOL ({res.jito_tip.tip_lamports:,} lamports) [{res.jito_tip.tip_tier.upper()}]")
                print(f"Tip Account:        {res.jito_tip.tip_account}")
            else:
                print("Jito Tip Detected:  None")

            if res.bundle_contention_warnings:
                print("\nCross-Tx Contention Warnings:")
                for w in res.bundle_contention_warnings:
                    print(f"  ⚠️ {w}")

            print("\nTransaction Execution Timeline:")
            for idx, tx in enumerate(res.transactions):
                tx_st = "SUCCESS" if tx.success else "FAILED"
                err = f" ({tx.error.description})" if tx.error else ""
                print(f"  [{idx}] {tx_st:<7} | {tx.total_compute_units:,} CUs | CPIs: {len(tx.cpi_roots)} | Accounts: {len(tx.account_diffs)}{err}")

            if res.cumulative_account_diffs:
                print("\nCumulative Net Account Diffs:")
                for diff in res.cumulative_account_diffs:
                    print(f"  - {diff.pubkey[:8]}...{diff.pubkey[-4:]}: {diff.lamports_delta:+,} lamports ({diff.lamports_delta / 1e9:+.4f} SOL)")

            if res.cumulative_token_diffs:
                print("\nCumulative Net Token Transfers:")
                for t_diff in res.cumulative_token_diffs:
                    sym = f" ({t_diff.symbol})" if t_diff.symbol else ""
                    print(f"  - {t_diff.mint[:8]}...{t_diff.mint[-4:]}{sym}: {t_diff.delta:+.4f}")
            print("==================================================")

    elif args.command == "decode-error":
        err_info = decode_solana_error(args.code, args.program)
        print(f"Error Type:   {err_info.error_type}")
        print(
            f"Error Code:   {err_info.code} (0x{err_info.code:x})"
            if err_info.code >= 0
            else "Error Code:   N/A"
        )
        print(f"Name:         {err_info.name}")
        print(f"Description:  {err_info.description}")

    elif args.command == "optimize":
        sim_cus = 0
        try:
            sim_cus = int(args.target)
        except ValueError:
            with open(args.target, "r") as f:
                content = f.read().strip()
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                data = {"logs": content.splitlines()}
            if not isinstance(data, dict):
                parser.error(f"{args.target} does not hold a simulation object")
            if "total_compute_units" in data and "unitsConsumed" not in data:
                # Output of `sol-lens simulate --json`
                sim_cus = int(data["total_compute_units"] or 0)
            else:
                # Saved RPC responses and raw logs read the same way as in
                # `simulate`: the inner CPIs' "consumed" lines are not totals.
                sim_cus = SolanaSimulator.parse_raw_simulation(data).total_compute_units

        opt = optimize_compute_budget(sim_cus, safety_buffer_pct=args.buffer)
        if args.json:
            print(json.dumps(opt.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" COMPUTE BUDGET & PRIORITY FEE OPTIMIZER")
            print("==================================================")
            print(f"Simulated CUs:      {opt.simulated_cus:,}")
            print(f"Recommended Limit:  {opt.recommended_limit:,} CUs (+{int(opt.safety_buffer_pct*100)}% buffer)")
            print(f"Baseline Limit:     {opt.default_limit:,} CUs")
            print(f"Savings:            {opt.cu_savings:,} CUs ({opt.cu_savings_pct}%)")
            print(f"\n{opt.recommendation_summary}\n")
            print("Estimated Transaction Fees by Priority Tier:")
            for tier, sol_fee in opt.estimated_tx_fees_sol.items():
                ul = opt.priority_fee_micro_lamports.get(tier, 0)
                print(f"  - {tier.capitalize():<7}: {sol_fee:.6f} SOL ({ul:,} µ-lamports/CU)")
            print("==================================================")

    elif args.command == "contention":
        with open(args.target, "r") as f:
            data = json.load(f)

        keys = data if isinstance(data, list) else (data.get("accountKeys") or data.get("accounts") or [])
        formatted_keys = []
        for k in keys:
            if isinstance(k, dict):
                formatted_keys.append(k)
            elif isinstance(k, str):
                formatted_keys.append({"pubkey": k, "signer": False, "writable": True})

        logs = data.get("logs", []) if isinstance(data, dict) else []
        cnt = audit_account_contention(formatted_keys, raw_logs=logs)
        if args.json:
            print(json.dumps(cnt.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" ACCOUNT WRITE-LOCK CONTENTION & PARALLELISM AUDIT")
            print("==================================================")
            print(f"Concurrency Verdict:     {cnt.concurrency_verdict}")
            print(f"Parallelizability Score: {cnt.parallelizability_score:.2f} ({int(cnt.parallelizability_score*100)}%)")
            print(f"Accounts:                {cnt.writable_count} Writable / {cnt.readonly_count} Read-Only (Total: {cnt.total_accounts})")
            print(f"Hotspot Locks:           {cnt.hotspot_count}")
            if cnt.warnings:
                print("\nWarnings:")
                for w in cnt.warnings:
                    print(f"  ⚠️ {w}")
            print("==================================================")

    elif args.command == "mev-radar":
        sim_val = None
        try:
            with open(args.target, "r") as f:
                content = f.read().strip()
                try:
                    sim_val = json.loads(content)
                except json.JSONDecodeError:
                    sim_val = {"logs": content.splitlines()}
        except (FileNotFoundError, OSError):
            pass

        sim = SolanaSimulator(rpc_url=args.rpc)
        if sim_val is not None:
            res = sim.parse_raw_simulation(sim_val)
        else:
            res = sim.simulate_encoded_transaction(args.target)

        radar = scan_mev_vulnerabilities(res, slippage_tolerance_bps=args.slippage, is_public_mempool=not args.private)
        if args.json:
            print(json.dumps(radar.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" PRE-FLIGHT MEV RADAR & SANDWICH RISK AUDIT")
            print("==================================================")
            print(f"Risk Rating:         {radar.risk_level}")
            print(f"Sandwich Exposure:   {'YES (Vulnerable)' if radar.is_sandwich_vulnerable else 'NO (Protected)'}")
            print(f"DEX Interaction:     {'Detected' if radar.is_dex_swap else 'None'}")
            if radar.detected_slippage_bps is not None:
                print(f"Slippage Configured: {radar.detected_slippage_bps} bps ({radar.detected_slippage_bps/100:.2f}%)")
            print(f"Max Recommended:     {radar.max_recommended_slippage_bps} bps ({radar.max_recommended_slippage_bps/100:.2f}%)")
            print(f"\nSummary:\n  {radar.summary}")
            if radar.attack_vectors:
                print("\nIdentified Attack Vectors:")
                for vec in radar.attack_vectors:
                    print(f"  ⚠️ [{vec.severity}] {vec.vector_type}: {vec.description}")
                    print(f"     Impact: {vec.impact}")
                    print(f"     Fix:    {vec.remediation}")
            if radar.mitigations:
                print("\nActionable Mitigations:")
                for m in radar.mitigations:
                    print(f"  ✓ {m}")
            print("==================================================")

    elif args.command == "route":
        sim_val = None
        try:
            with open(args.target, "r") as f:
                content = f.read().strip()
                try:
                    sim_val = json.loads(content)
                except json.JSONDecodeError:
                    sim_val = {"logs": content.splitlines()}
        except (FileNotFoundError, OSError):
            pass

        sim = SolanaSimulator(rpc_url=args.rpc)
        if sim_val is not None:
            res = sim.parse_raw_simulation(sim_val)
        else:
            res = sim.simulate_encoded_transaction(args.target)

        route_rep = analyze_swap_route(res)
        if args.json:
            print(json.dumps(route_rep.to_dict(), indent=2))
        elif args.mermaid:
            print(route_rep.mermaid_flowchart)
        else:
            print("==================================================")
            print(" MULTI-DEX SWAP ROUTE & FLOW GRAPH AUDIT")
            print("==================================================")
            print(f"Swap Detected:    {'Yes' if route_rep.is_swap else 'No'}")
            print(f"Total Hops:       {route_rep.total_hops}")
            print(f"DEXs Involved:    {', '.join(route_rep.dexes_involved) or 'None'}")
            if route_rep.is_cyclic_arbitrage:
                print(f"Cyclic Arbitrage: YES (PnL: {route_rep.arbitrage_profit:+} {route_rep.input_token})")
            print(f"\nRoute Flow Diagram:\n  {route_rep.ascii_diagram}")
            print(f"\nSummary:\n  {route_rep.summary}")
            if route_rep.hops:
                print("\nHop Execution Breakdown:")
                for hop in route_rep.hops:
                    rate_str = f" @ rate 1:{hop.effective_rate:.4f}" if hop.effective_rate > 0 else ""
                    print(f"  [{hop.hop_index}] {hop.dex_name}: {hop.amount_in:,.4f} {hop.token_in_symbol} -> {hop.amount_out:,.4f} {hop.token_out_symbol}{rate_str} ({hop.cus_consumed:,} CUs)")
            print("==================================================")

    elif args.command == "fee-guide":
        if args.signatures < 1:
            parser.error("--signatures must be at least 1")
        guide = generate_fee_guide(
            estimated_cus=args.cus, tx_type=args.type, is_bundle=args.bundle, num_signatures=args.signatures
        )
        if args.json:
            print(json.dumps(guide.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" DYNAMIC PRIORITY FEE & JITO TIP ADVISORY")
            print("==================================================")
            print(f"Transaction Type:    {guide.tx_type.upper()}")
            print(f"Estimated CUs:       {guide.estimated_cus:,} CUs")
            print(f"Recommended Limit:   {guide.recommended_cu_limit:,} CUs")
            print(f"\nRecommendation:\n  {guide.recommendation}")
            print("\nPriority Fee Tiers (SetComputeUnitPrice):")
            print(f"  {'Tier':<8} | {'Percentile':<10} | {'µ-lamports/CU':<14} | {'Total Fee (SOL)'}")
            print("  " + "-" * 55)
            for pt in guide.priority_fee_tiers:
                print(f"  {pt.tier:<8} | {pt.percentile}th       | {pt.micro_lamports_per_cu:<14,d} | {pt.total_fee_sol:.9f} SOL")

            print("\nJito MEV Tip Tiers (Private Leader Submission):")
            print(f"  {'Tier':<18} | {'Tip (SOL)':<12} | {'Landing Prob':<12} | {'Tip Lamports'}")
            print("  " + "-" * 60)
            for jt in guide.jito_tip_tiers:
                print(f"  {jt.tier:<18} | {jt.tip_sol:.6f} SOL | {jt.target_block_landing_prob:<12} | {jt.tip_lamports:,}")

            print("\nSDK / CLI Implementation Snippet:")
            for line in guide.cli_instructions.splitlines():
                print(f"  {line}")
            print("==================================================")

    elif args.command == "decode-events":
        logs = []
        try:
            with open(args.target, "r") as f:
                c = f.read().strip()
                try:
                    data = json.loads(c)
                    logs = data.get("logs", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
                except json.JSONDecodeError:
                    logs = c.splitlines()
        except Exception:
            logs = [args.target]

        rep = decode_program_events_and_returns(logs)
        if args.json:
            print(rep.to_json(indent=2))
        else:
            print("==================================================")
            print(" PROGRAM RETURN DATA & ANCHOR EVENT LOGS")
            print("==================================================")
            print(f"Total Anchor Events Decoded: {rep.total_events_count}")
            print(f"Has Program Return Data:     {rep.has_return_data}")
            if rep.return_data:
                rd = rep.return_data
                print(f"\nReturn Data:")
                print(f"  Program ID:  {rd.program_id}")
                print(f"  Type:        {rd.interpreted_type}")
                print(f"  Hex:         0x{rd.hex_data}")
                if rd.as_utf8:
                    print(f"  String:      \"{rd.as_utf8}\"")
                if rd.as_u64_le is not None:
                    print(f"  u64 (LE):    {rd.as_u64_le:,}")
                if rd.as_u128_le is not None:
                    print(f"  u128 (LE):   {rd.as_u128_le:,}")

            if rep.anchor_events:
                print(f"\nDecoded Anchor Events:")
                for idx, ev in enumerate(rep.anchor_events, 1):
                    disc_status = "[Catalog Match]" if ev.matched_catalog else "[Unknown Disc]"
                    print(f"  {idx}. {ev.protocol} :: {ev.event_name} {disc_status}")
                    print(f"     Discriminator: 0x{ev.discriminator_hex}")
                    print(f"     Payload Size:  {ev.payload_bytes_len} bytes")
                    if ev.fields:
                        print(f"     Fields:        {ev.fields}")
            else:
                print("\nNo Anchor (Program data:) events detected.")
            print("==================================================")

    elif args.command == "stress-test":
        sim_val = None
        try:
            with open(args.target, "r") as f:
                c = f.read().strip()
                try:
                    sim_val = json.loads(c)
                except json.JSONDecodeError:
                    sim_val = {"logs": c.splitlines()}
        except Exception:
            pass

        sim = SolanaSimulator(rpc_url=args.rpc)
        res = sim.parse_raw_simulation(sim_val) if sim_val is not None else sim.simulate_encoded_transaction(args.target)
        stress_rep = stress_test_simulation(res, configured_cu_limit=args.cu_limit, observed_slippage_bps=args.slippage)

        if args.json:
            print(stress_rep.to_json(indent=2))
        else:
            print("==================================================")
            print(" TRANSACTION EXECUTION RESILIENCE & STRESS TEST")
            print("==================================================")
            print(f"Robustness Score:    {stress_rep.robustness_score}/100 [{stress_rep.risk_tier}]")
            cu = stress_rep.cu_sensitivity
            if cu:
                print(f"Compute Units:       {cu.simulated_cus:,} consumed / {cu.configured_limit:,} limit (+{cu.buffer_percentage:.1f}% margin)")
                print(f"CU Evaluation:       {cu.evaluation}")
                print(f"CU Advisory:         {cu.recommendation}")

            print("\nSlippage Sensitivity Matrix:")
            print(f"  {'Tolerance':<10} | {'Status':<18} | {'Revert Prob':<12} | Note")
            print("  " + "-" * 65)
            for sm in stress_rep.slippage_matrix:
                print(f"  {sm.tested_slippage_bps:<3} bps     | {sm.status:<18} | {sm.revert_probability_pct:.1f}%        | {sm.explanation}")

            print("\nPriority Fee Volatility Impact:")
            for sc in stress_rep.fee_volatility_scenarios:
                print(f"  {sc.surge_tier:<35} | {sc.implied_fee_sol:.6f} SOL | Drop Risk: {sc.drop_risk_pct:.1f}%")

            if stress_rep.critical_vulnerabilities:
                print("\nCritical Vulnerabilities:")
                for v in stress_rep.critical_vulnerabilities:
                    print(f"  [!] {v}")

            print("\nRecommendations:")
            for r in stress_rep.actionable_recommendations:
                print(f"  - {r}")
            print("==================================================")

    elif args.command == "shadow-diff":
        with open(args.target, "r") as f:
            data = json.load(f)

        pre_accs = data.get("preAccounts", data.get("pre_accounts", []))
        post_accs = data.get("postAccounts", data.get("accounts", data.get("post_accounts", [])))
        keys = data.get("accountKeys", data.get("account_keys"))

        summary = create_account_snapshot_delta(pre_accs, post_accs, account_keys=keys)
        if args.json:
            print(summary.to_json(indent=2))
        else:
            print("==================================================")
            print(" ACCOUNT SHADOW SNAPSHOT & RENT EXEMPTION AUDIT")
            print("==================================================")
            print(f"Accounts Touched:    {summary.total_accounts_touched}")
            print(f"Accounts Created:    {summary.accounts_created}")
            print(f"Accounts Closed:     {summary.accounts_closed}")
            print(f"Net SOL Delta:       {summary.total_sol_delta:+.6f} SOL ({summary.total_lamports_delta:+,} lamports)")
            print(f"Net Data Delta:      {summary.total_bytes_delta:+,} bytes")

            if summary.rent_exempt_violations:
                print("\nRent-Exempt Violations:")
                for vi in summary.rent_exempt_violations:
                    print(f"  [X] {vi}")
            else:
                print("\nRent-Exempt Check:   ALL ACCOUNTS COMPLIANT")

            print("\nAccount Deltas:")
            for d in summary.account_deltas:
                status = f"Δ {d.sol_delta:+.6f} SOL, Δ {d.data_len_delta:+} B"
                if d.owner_changed:
                    status += f" (Owner -> {d.post_owner[:8]}...)"
                print(f"  {d.pubkey[:16]}...: {status}")
            print("==================================================")

    elif args.command == "token-extensions":
        mint = args.target
        ext_data = []
        logs = []
        d = _json_file_or_address(args.target, "mint extensions")
        if d is not None:
            if not isinstance(d, dict):
                sys.exit(f"sol-lens: {args.target} must hold a JSON object")
            mint = d.get("mint", args.target)
            ext_data = d.get("extensions", d.get("account_data_extensions", []))
            logs = d.get("logs", [])

        t22_rep = inspect_token_extensions(
            mint=mint,
            program_id=args.program,
            account_data_extensions=ext_data,
            simulation_logs=logs,
            transfer_amount=args.amount,
            decimals=args.decimals,
        )
        if args.json:
            print(json.dumps(t22_rep.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" TOKEN-2022 EXTENSIONS & TRANSFER HOOK AUDIT")
            print("==================================================")
            print(f"Mint:             {t22_rep.mint}")
            print(f"Is Token-2022:    {'Yes' if t22_rep.is_token_2022 else 'No'}")
            print(f"Risk Rating:      {t22_rep.risk_rating} ({t22_rep.risk_score}/100)")
            if t22_rep.transfer_fee:
                tf = t22_rep.transfer_fee
                print(f"\nTransfer Fee Config:")
                print(f"  Basis Points:   {tf.fee_basis_points} bps ({tf.fee_basis_points/100:.2f}%)")
                print(f"  Max Fee Cap:    {tf.maximum_fee:,} raw units")
                if t22_rep.gross_transfer_amount > 0:
                    print(f"  Transfer Gross: {t22_rep.gross_transfer_amount:,.4f}")
                    print(f"  Fee Deducted:   {t22_rep.fee_deducted:,.4f}")
                    print(f"  Net Received:   {t22_rep.net_transfer_amount:,.4f}")

            if t22_rep.transfer_hook:
                th = t22_rep.transfer_hook
                print(f"\nTransfer Hook:")
                print(f"  Hook Program:   {th.hook_program_id}")
                print(f"  Invoked:        {'Yes' if th.invoked else 'No'}")
                print(f"  Status:         {'SUCCESS' if th.success else 'FAILED'}")

            if t22_rep.detected_extensions:
                print(f"\nDetected Extensions ({len(t22_rep.detected_extensions)}):")
                for ext in t22_rep.detected_extensions:
                    print(f"  [{ext.risk_level}] {ext.extension_type}: {ext.description}")
                    if ext.warning:
                        print(f"       Warning: {ext.warning}")

            print("\nRecommendations:")
            for rec in t22_rep.recommendations:
                print(f"  - {rec}")
            print("==================================================")

    elif args.command == "access-list":
        d = _json_file_or_address(args.target, "access list")
        if d is None:
            d = {"account_keys": [args.target]}
        elif not isinstance(d, dict):
            sys.exit(f"sol-lens: {args.target} must hold a JSON object")

        keys = d.get("account_keys", d.get("accountKeys", []))
        w_idxs = d.get("writable_indices", d.get("writableIndices"))
        s_idxs = d.get("signer_indices", d.get("signerIndices"))

        al_rep = analyze_access_list(keys, writable_indices=w_idxs, signer_indices=s_idxs)
        if args.json:
            print(json.dumps(al_rep.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" SEALEVEL STATE ACCESS LIST & CONCURRENCY AUDIT")
            print("==================================================")
            print(f"Total Accounts:      {al_rep.total_accounts}")
            print(f"Write Locks:         {len(al_rep.write_locks)}")
            print(f"Read Locks:          {len(al_rep.read_locks)}")
            print(f"Signers:             {len(al_rep.signers)}")
            print(f"Concurrency Score:   {al_rep.concurrency_score}/100")

            if al_rep.serialization:
                s = al_rep.serialization
                print(f"\nSerialization Stats:")
                print(f"  Estimated Size:    {s.estimated_serialized_bytes} / {s.mtu_limit_bytes} bytes ({s.utilization_pct}%)")
                print(f"  Within MTU Limit:  {'Yes' if s.within_mtu_limit else 'NO - EXCEEDS MTU'}")

            if al_rep.lut_recommendation:
                lut = al_rep.lut_recommendation
                print(f"\nAddress Lookup Table (ALT) Compression:")
                print(f"  Compressible Keys: {len(lut.candidate_pubkeys)}")
                print(f"  Estimated Savings: {lut.bytes_saved} bytes saved (ratio: {lut.compression_ratio:.1%})")

            if al_rep.lock_anti_patterns:
                print("\nLock Contention Anti-Patterns:")
                for ap in al_rep.lock_anti_patterns:
                    print(f"  [!] {ap}")

            print("\nActionable Improvements:")
            for imp in al_rep.actionable_improvements:
                print(f"  - {imp}")
            print("==================================================")

    elif args.command == "verify-policy":
        sim_val = None
        try:
            with open(args.target, "r") as f:
                content = f.read().strip()
                try:
                    sim_val = json.loads(content)
                except json.JSONDecodeError:
                    sim_val = {"logs": content.splitlines()}
        except (FileNotFoundError, OSError):
            pass

        sim = SolanaSimulator(rpc_url=args.rpc)
        if sim_val is not None:
            res = sim.parse_raw_simulation(sim_val)
        else:
            res = sim.simulate_encoded_transaction(args.target)

        try:
            rules_data = _json_file_or_inline(args.rules, "policy rules")
        except ValueError as e:
            parser.error(str(e))

        pol_rep = verify_simulation_policy(res, rules=rules_data)
        if args.json:
            print(json.dumps(pol_rep.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" PRE-FLIGHT SAFETY POLICY & INVARIANT AUDIT")
            print("==================================================")
            print(f"Policy Status:       {'PASSED' if pol_rep.passed else 'FAILED'}")
            print(f"Rules Evaluated:     {pol_rep.total_rules_evaluated}")
            print(f"Violations Detected: {pol_rep.violations_count}")
            print(f"Summary:             {pol_rep.summary}")

            if pol_rep.violations:
                print("\nViolations List:")
                for v in pol_rep.violations:
                    print(f"  [{v.severity}] {v.rule_id} ({v.rule_type}):")
                    print(f"       Message:  {v.message}")
                    if v.actual_value is not None:
                        print(f"       Actual:   {v.actual_value}")
                    if v.expected_value is not None:
                        print(f"       Expected: {v.expected_value}")
            print("==================================================")
        if not pol_rep.passed:
            # Lets scripts and CI gate a broadcast on the verdict.
            sys.exit(1)

    elif args.command == "zero-copy":
        try:
            data = _json_file_or_inline(args.target, "struct layout")
        except ValueError as e:
            parser.error(str(e))
        if not isinstance(data, dict):
            parser.error(f"{args.target} must hold a JSON object with struct_name and fields")

        sname = data.get("struct_name", "AccountStruct")
        raw_fields = data.get("fields", [])
        fields = [(str(f[0]), str(f[1])) for f in raw_fields]
        disc = data.get("has_discriminator", True)

        rep = audit_zero_copy_layout(sname, fields, has_discriminator=disc)
        if args.json:
            print(json.dumps(rep.to_dict(), indent=2))
        else:
            print("==================================================")
            print(f" ZERO-COPY MEMORY LAYOUT AUDIT: {sname}")
            print("==================================================")
            print(f"Total Struct Size:   {rep.total_size} bytes")
            print(f"Usable Field Size:   {rep.usable_size} bytes")
            print(f"Total Padding:       {rep.total_padding_bytes} bytes ({rep.padding_ratio*100:.1f}%)")
            print(f"8-Byte Aligned:      {rep.is_8byte_aligned}")
            print(f"BPF Memory Safe:     {rep.is_bpf_safe}")
            print(f"Estimated CU Delta:  Borsh: ~{rep.borsh_estimated_cus:,} CUs vs Zero-Copy: ~{rep.zero_copy_estimated_cus} CUs ({rep.cu_savings_percent:.1f}% savings)")

            print("\nField Layout:")
            for fl in rep.fields:
                pad_str = f" [+{fl.padding_before}B pad]" if fl.padding_before > 0 else ""
                print(f"  - @{fl.offset:>4}B: {fl.name:<18} {fl.type_name:<12} ({fl.size:>3}B, align {fl.alignment}){pad_str}")

            if rep.recommendations:
                print("\nRecommendations:")
                for r in rep.recommendations:
                    print(f"  💡 {r}")
            print("==================================================")

    elif args.command == "idl":
        registry = get_default_idl_registry()
        if args.idl:
            with open(args.idl, "r") as f:
                idl_dict = json.load(f)
            registry.register_idl(args.program, idl_dict)

        raw_bytes = bytes.fromhex(args.data.replace("0x", ""))
        decoded = registry.decode_instruction(args.program, raw_bytes)
        if args.json:
            print(json.dumps(decoded.to_dict() if decoded else {"error": "Failed to decode"}, indent=2))
        else:
            print("==================================================")
            print(" ANCHOR IDL INSTRUCTION DECODER")
            print("==================================================")
            if decoded:
                print(f"Program ID:         {decoded.program_id}")
                print(f"Instruction Name:   {decoded.instruction_name}")
                print(f"Discriminator:      0x{decoded.discriminator_hex}")
                print("\nDecoded Arguments:")
                for k, v in decoded.args.items():
                    print(f"  - {k}: {v}")
                if decoded.accounts:
                    print("\nExpected Accounts:")
                    for acc in decoded.accounts:
                        mut_s = "writable" if acc.is_writable else "readonly"
                        sig_s = ", signer" if acc.is_signer else ""
                        print(f"  - {acc.name:<18} [{mut_s}{sig_s}]")
            else:
                print("Failed to decode instruction with registered IDLs.")
            print("==================================================")

    elif args.command == "flamegraph":
        try:
            with open(args.target, "r") as f:
                content = f.read().strip()
                try:
                    data = json.loads(content)
                    logs = data.get("logs", [])
                except json.JSONDecodeError:
                    logs = content.splitlines()
        except Exception:
            logs = [args.target]

        rep = build_flamegraph_from_logs(logs)

        if args.svg:
            svg_content = render_svg_flamegraph(rep)
            with open(args.svg, "w", encoding="utf-8") as f:
                f.write(svg_content)
            print(f"Standalone SVG flamegraph saved to: {args.svg}")

        if args.json:
            print(json.dumps(rep.to_dict(), indent=2))
        elif args.ascii or not args.svg:
            print(render_ascii_flamegraph(rep))

    elif args.command == "compression":
        rep = audit_compression_tree(args.depth, args.buffer, canopy_depth=args.canopy)
        if args.json:
            print(json.dumps(rep.to_dict(), indent=2))
        else:
            print("==================================================")
            print(" SPL CONCURRENT MERKLE TREE AUDIT")
            print("==================================================")
            print(f"Max Depth:           {rep.max_depth} (Capacity: {rep.max_capacity_nodes:,} leaves)")
            print(f"Max Buffer Size:     {rep.max_buffer_size} ({rep.concurrency_throughput_tier})")
            print(f"Canopy Depth:        {rep.canopy_depth} ({rep.canopy_node_count:,} cached nodes)")
            print(f"Account Byte Size:   {rep.tree_account_size_bytes:,} bytes")
            print(f"Rent-Exempt Reserve: {rep.rent_exempt_sol:.4f} SOL ({rep.rent_exempt_lamports:,} lamports)")
            print(f"Client Proof Length: {rep.required_proof_len} nodes ({rep.proof_bytes_in_tx} bytes in tx)")
            print(f"MTU Safe:            {rep.is_mtu_safe}")

            if rep.recommendations:
                print("\nRecommendations:")
                for r in rep.recommendations:
                    print(f"  💡 {r}")
            print("==================================================")

    elif args.command == "multisig":
        from .multisig import MultisigConsensusVerifier, MultisigVerificationError
        slashed_list = [s.strip() for s in args.slashed.split(",") if s.strip()]
        validators, weights = {}, {}
        if args.validators:
            with open(args.validators, "r") as f:
                for agent_id, entry in json.load(f).items():
                    if isinstance(entry, dict):
                        validators[agent_id] = entry["public_key"]
                        weights[agent_id] = int(entry.get("weight", 1))
                    else:
                        validators[agent_id] = entry
        try:
            verifier = MultisigConsensusVerifier(
                threshold=args.threshold,
                total_members=args.total,
                slashed_members=slashed_list,
                validators=validators,
                validator_weights=weights,
            )
        except ValueError as e:
            print(f"Multisig Verification Failed: {e}")
            sys.exit(1)
        if args.cert:
            with open(args.cert, "r") as f:
                cert_data = json.load(f)
            try:
                res = verifier.verify_bft_certificate(cert_data)
                if args.json:
                    print(json.dumps(res, indent=2))
                else:
                    print(f"BFT Certificate Verified: Quorum achieved ({res['committed_weight']}/{res['quorum_threshold']})")
                    if not res["signatures_verified"]:
                        print(f"Warning: {res['warning']}")
            except MultisigVerificationError as e:
                print(f"Multisig Verification Failed: {e}")
                sys.exit(1)
        else:
            present = [s.strip() for s in args.signers.split(",") if s.strip()]
            try:
                res = verifier.verify_signers(present)
                if args.json:
                    print(json.dumps(res, indent=2))
                else:
                    print(f"Multisig Verification Succeeded: {res['valid_signatures']}/{res['threshold']} signatures valid.")
            except MultisigVerificationError as e:
                print(f"Multisig Verification Failed: {e}")
                sys.exit(1)

    elif args.command == "priority-fee":
        from .priority_fee import DynamicFeeOptimizer
        acc_list = [a.strip() for a in args.accounts.split(",") if a.strip()]
        optimizer = DynamicFeeOptimizer()
        res = optimizer.predict_priority_fee(acc_list, target_compute_units=args.cu, congestion_multiplier=args.congestion)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print("==================================================")
            print(" DYNAMIC COMPUTE UNIT PRIORITY FEE RECOMMENDATIONS")
            print("==================================================")
            print(f"Target CUs:          {res['target_compute_units']:,}")
            print(f"Contention Index:    {res['contention_index']}x")
            print(f"P50 (Standard):      {res['recommendations']['p50_standard']['micro_lamports_per_cu']} micro-lamports/CU (+{res['recommendations']['p50_standard']['estimated_additional_sol']:.6f} SOL)")
            print(f"P75 (Fast):          {res['recommendations']['p75_fast']['micro_lamports_per_cu']} micro-lamports/CU (+{res['recommendations']['p75_fast']['estimated_additional_sol']:.6f} SOL)")
            print(f"P90 (Turbo):         {res['recommendations']['p90_turbo']['micro_lamports_per_cu']} micro-lamports/CU (+{res['recommendations']['p90_turbo']['estimated_additional_sol']:.6f} SOL)")
            print(f"P99 (Ultra):         {res['recommendations']['p99_ultra']['micro_lamports_per_cu']} micro-lamports/CU (+{res['recommendations']['p99_ultra']['estimated_additional_sol']:.6f} SOL)")
            print(f"Instruction:         {res['suggested_instruction']}")
            print("==================================================")

    elif args.command == "simulate":
        sim_val = None
        try:
            with open(args.target, "r") as f:
                content = f.read().strip()
                try:
                    sim_val = json.loads(content)
                except json.JSONDecodeError:
                    sim_val = {"logs": content.splitlines()}
        except (FileNotFoundError, OSError):
            pass

        sim = SolanaSimulator(rpc_url=args.rpc)
        if sim_val is not None:
            res = sim.parse_raw_simulation(sim_val)
        else:
            res = sim.simulate_encoded_transaction(args.target)

        if args.html:
            html_content = res.to_html(title="Solana Transaction Simulation Dossier")
            with open(args.html, "w", encoding="utf-8") as f:
                f.write(html_content)
            print(f"Diagnostic HTML dossier written to: {args.html}")
        elif args.json:
            print(res.to_json(indent=2))
        elif args.mermaid:
            print(res.to_mermaid(diagram_type="sequence"))
        elif args.flowchart:
            print(res.to_mermaid(diagram_type="flowchart"))
        else:
            print(render_simulation_report(res))


if __name__ == "__main__":
    main()
