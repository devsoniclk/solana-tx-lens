from solana_tx_lens.simulator import SolanaSimulator


def test_simulate_encoded_transaction_rejects_non_base64_before_rpc(monkeypatch):
    import pytest

    def no_network(*args, **kwargs):
        raise AssertionError("contacted the RPC endpoint")

    monkeypatch.setattr("urllib.request.urlopen", no_network)
    sim = SolanaSimulator(rpc_url="http://127.0.0.1:1")
    for bad in ("simulation_dump.json", "not base64!", "", "AQID"):  # "AQID" decodes to 3 bytes
        with pytest.raises(ValueError):
            sim.simulate_encoded_transaction(bad)
