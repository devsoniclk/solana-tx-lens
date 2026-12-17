"""Which program an event belongs to, and which log lines count as events."""

import base64
import struct

from solana_tx_lens.events import compute_anchor_event_discriminator, decode_program_events_and_returns

OUTER = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
INNER = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def _event(name, value=1):
    return base64.b64encode(compute_anchor_event_discriminator(name) + struct.pack("<Q", value)).decode()


def test_event_after_a_cpi_returns_belongs_to_the_caller():
    logs = [
        f"Program {OUTER} invoke [1]",
        f"Program {INNER} invoke [2]",
        f"Program data: {_event('DepositEvent')}",
        f"Program {INNER} success",
        f"Program data: {_event('SwapEvent')}",
        f"Program {OUTER} success",
    ]
    report = decode_program_events_and_returns(logs)
    assert [(e.event_name, e.program_id) for e in report.anchor_events] == [
        ("DepositEvent", INNER),
        ("SwapEvent", OUTER),
    ]


def test_failed_cpi_also_returns_to_the_caller():
    logs = [
        f"Program {OUTER} invoke [1]",
        f"Program {INNER} invoke [2]",
        f"Program {INNER} failed: custom program error: 0x1",
        f"Program data: {_event('SwapEvent')}",
    ]
    report = decode_program_events_and_returns(logs)
    assert report.anchor_events[0].program_id == OUTER


def test_second_top_level_instruction_starts_fresh():
    logs = [
        f"Program {OUTER} invoke [1]",
        f"Program {OUTER} success",
        f"Program {INNER} invoke [1]",
        f"Program data: {_event('SwapEvent')}",
        f"Program {INNER} success",
    ]
    report = decode_program_events_and_returns(logs)
    assert report.anchor_events[0].program_id == INNER


def test_a_program_cannot_log_a_fake_event_or_return_value():
    fake = _event("LiquidateEvent")
    logs = [
        f"Program {OUTER} invoke [1]",
        f"Program log: Program data: {fake}",
        f"Program log: Program return: {OUTER} {base64.b64encode(b'forged').decode()}",
        f"Program log: Program {INNER} invoke [2]",
        f"Program data: {_event('SwapEvent')}",
        f"Program {OUTER} success",
    ]
    report = decode_program_events_and_returns(logs)
    assert [e.event_name for e in report.anchor_events] == ["SwapEvent"]
    assert report.anchor_events[0].program_id == OUTER
    assert report.has_return_data is False
    assert len(report.custom_logs) == 3


def test_multi_slice_data_decodes_the_first_slice():
    extra = base64.b64encode(b"\x01\x02\x03\x04\x05").decode()
    logs = [f"Program {OUTER} invoke [1]", f"Program data: {_event('SwapEvent', 7)} {extra}"]
    event = decode_program_events_and_returns(logs).anchor_events[0]
    assert event.event_name == "SwapEvent"
    assert event.fields["first_u64"] == 7


def test_malformed_base64_is_truncated_not_misread():
    logs = [f"Program {OUTER} invoke [1]", "Program data: not*base64!!"]
    event = decode_program_events_and_returns(logs).anchor_events[0]
    assert event.event_name == "TruncatedEvent"
    assert event.payload_bytes_len == 0
