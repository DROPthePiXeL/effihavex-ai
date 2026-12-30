"""Regression tests for device signatures and transient sensor glitch preservation."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from custom_components.effihavex_ai.ehx_core.signatures import repeated_steps

START = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def test_repeated_steps_detects_cycles_and_counts_gaps():
    samples = []
    t = START
    # Baseline + two 2.0 kW pulses of 4 samples each (10s spacing).
    for _ in range(2):
        for _ in range(2):
            samples.append((t, 0.3))
            t += timedelta(seconds=10)
        for _ in range(4):
            samples.append((t, 2.3))
            t += timedelta(seconds=10)
        samples.append((t, 0.3))
        t += timedelta(seconds=10)
    # Introduce a 90s gap and confirm gap accounting without crashing.
    t += timedelta(seconds=90)
    samples.append((t, 0.3))
    result = repeated_steps(tuple(samples))
    assert result["gaps"] == 1
    assert result["status"] == "ready"
    assert len(result["signatures"]) >= 1
    assert result["signatures"][0]["events"] >= 2


def test_signature_listener_does_not_clear_history_on_transient_glitch():
    source = (
        Path(__file__).resolve().parents[1]
        / "custom_components" / "effihavex_ai" / "signatures.py"
    ).read_text(encoding="utf-8")
    # Locate the _listen method and verify it never wipes self.samples on transient errors.
    listen_body = source.split("def _listen(self):", 1)[1].split("def _save(self):", 1)[0]
    assert "self.samples.clear()" not in listen_body
    assert "self.invalid_events += 1" in listen_body
    assert "self.gap_markers += 1" in listen_body
