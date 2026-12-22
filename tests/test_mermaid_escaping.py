import re

from solana_tx_lens.cpi_parser import parse_cpi_tree
from solana_tx_lens.route_analyzer import SwapHop, render_route_mermaid
from solana_tx_lens.visualizer import (
    render_cpi_mermaid_flowchart,
    render_cpi_mermaid_sequence,
)

PROGRAM = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"

# A program chooses what it logs, so its instruction name and failure text can
# hold characters that end a Mermaid label (") or statement (; and #).
LOGS = [
    f"Program {PROGRAM} invoke [1]",
    'Program log: Instruction: Swap "exact in"; v2 #1',
    f"Program {PROGRAM} consumed 5000 of 200000 compute units",
    f'Program {PROGRAM} failed: bad "quote"; see #2',
]

ENTITY_RE = re.compile(r"#\d+;")


def _without_entities(line: str) -> str:
    return ENTITY_RE.sub("", line)


def test_flowchart_labels_stay_inside_their_quotes():
    chart = render_cpi_mermaid_flowchart(parse_cpi_tree(LOGS))
    node_lines = [line for line in chart.splitlines() if line.strip().startswith("node_")]
    assert node_lines
    for line in node_lines:
        assert re.fullmatch(r'    node_\d+\["[^"]*"\]:::(okNode|failNode)', line), line
    assert "Swap #34;exact in#34;#59; v2 #35;1" in chart


def test_sequence_messages_do_not_end_early():
    seq = render_cpi_mermaid_sequence(parse_cpi_tree(LOGS))
    for line in seq.splitlines():
        cleaned = _without_entities(line)
        assert ";" not in cleaned and "#" not in cleaned, line
    assert "(Swap #34;exact in#34;#59; v2 #35;1)" in seq
    assert "[FAIL] bad #34;quote#34;#59; see #35;2" in seq


def test_sequence_truncation_does_not_split_an_entity():
    logs = [
        f"Program {PROGRAM} invoke [1]",
        f"Program {PROGRAM} failed: {'x' * 34}; tail of a long message",
    ]
    seq = render_cpi_mermaid_sequence(parse_cpi_tree(logs))
    fail_line = next(line for line in seq.splitlines() if "[FAIL]" in line)
    assert ";" not in _without_entities(fail_line)
    assert fail_line.endswith("x" * 34 + "#59; t...")


def test_route_flowchart_escapes_dex_and_symbol_quotes():
    hop = SwapHop(
        hop_index=1,
        dex_program=PROGRAM,
        dex_name='My "DEX"',
        token_in_mint="So11111111111111111111111111111111111111112",
        token_in_symbol='W"SOL',
        amount_in=1.0,
        token_out_mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        token_out_symbol="USDC",
        amount_out=150.0,
        effective_rate=150.0,
        cus_consumed=12_000,
    )
    chart = render_route_mermaid([hop])
    edge = chart.splitlines()[1]
    assert re.fullmatch(r'    node_0_in\["[^"]*"\] -->\|"[^"]*"\| node_0_out\["[^"]*"\]', edge), edge
    assert "My #34;DEX#34;" in edge
    assert "W#34;SOL" in edge
