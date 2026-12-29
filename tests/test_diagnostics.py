"""Tests for Signal Health Scorecard, Auto-Fix Rule Engine, and Bleed X-Ray Analyzer."""

from __future__ import annotations

from prismaudio.diagnostics import analyze_health, compute_bleed_xray
from prismaudio.fixtures import generate_demo_mix


def test_diagnostics_detects_degraded_issues_and_emits_autofix() -> None:
    mix, _ = generate_demo_mix(preset="degraded_studio", duration_sec=4.0, sr=22050)
    report = analyze_health(mix, 22050, target_node_id="src")
    rec_types = {s.recommended_node_type for s in report.suggestions}
    assert report.hum_detected_hz == 60.0
    assert report.click_events >= 2
    assert "hum_notch" in rec_types
    assert "declicker" in rec_types
    assert report.health_score < 85


def test_bleed_xray_verifies_energy_conservation() -> None:
    _mix, stems = generate_demo_mix(preset="clean_studio", duration_sec=2.0, sr=22050)
    exact_sum = sum(stems.values())
    xray = compute_bleed_xray(exact_sum, stems, 22050)
    assert xray["energy_conserved"] is True
    assert xray["residual_energy_pct"] < 0.05
    assert len(xray["matrix"]) == xray["freq_bins"]
    assert len(xray["matrix"][0]) == xray["time_bins"]
