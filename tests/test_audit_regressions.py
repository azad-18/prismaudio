"""Comprehensive regression tests for the 16-bug PrismAudio Audit Matrix (B1-B5, D1-D6, F1-F5)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from scipy import signal

from prismaudio import audio_io
from prismaudio import main as main_mod
from prismaudio.config import Settings
from prismaudio.dag import run_graph
from prismaudio.diagnostics import analyze_health, compute_bleed_xray
from prismaudio.fixtures import generate_demo_mix
from prismaudio.models import GraphNode, GraphSpec
from prismaudio.processors.enhancement_dsp import DeClipperProcessor
from prismaudio.processors.neural_adapters import DemucsV4Processor
from prismaudio.processors.separation_dsp import CascadePeelSeparatorProcessor, _reinjection
from prismaudio.processors.source import AudioInputProcessor, resolve_upload_path
from prismaudio.processors.surgical import TimeFreqPatchMaskProcessor
from prismaudio.registry import ProcessContext

REPO_ROOT = Path(__file__).resolve().parents[1]
ESBUILD_BIN = REPO_ROOT / "frontend" / "node_modules" / ".bin" / "esbuild"


def _make_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    settings = Settings(
        root_dir=tmp_path,
        data_dir=data_dir,
        uploads_dir=data_dir / "uploads",
        cache_dir=data_dir / "cache",
        recipes_dir=data_dir / "recipes",
        exports_dir=data_dir / "exports",
    )
    for d in (
        settings.data_dir,
        settings.uploads_dir,
        settings.cache_dir,
        settings.recipes_dir,
        settings.exports_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)
    return settings


def _write_wav(path: Path, audio: np.ndarray, sr: int = 44100) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), audio.astype(np.float32), sr, subtype="FLOAT")
    return path


def _node_and_esbuild_available() -> bool:
    return shutil.which("node") is not None and ESBUILD_BIN.is_file()


def _bundle_and_run_ts(entry_ts: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    entry = tmp_path / "check_entry.ts"
    out_mjs = tmp_path / "check_bundle.mjs"
    entry.write_text(entry_ts, encoding="utf-8")
    bundle = subprocess.run(
        [
            str(ESBUILD_BIN),
            str(entry),
            "--bundle",
            "--platform=node",
            "--format=esm",
            f"--outfile={out_mjs}",
        ],
        cwd=REPO_ROOT / "frontend",
        capture_output=True,
        text=True,
        check=False,
    )
    assert bundle.returncode == 0, f"esbuild failed: {bundle.stderr}"
    return subprocess.run(
        ["node", str(out_mjs)],
        cwd=REPO_ROOT / "frontend",
        capture_output=True,
        text=True,
        check=False,
    )


# ---------------------------------------------------------------------------
# B1: Path traversal & glob rejection in source.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "../secret",
        "../../.env",
        "/etc/passwd",
        "*",
        "up_*",
        "subdir/file",
        "subdir\\file",
    ],
)
def test_b1_source_rejects_traversal_absolute_and_globs(tmp_path: Path, bad_id: str) -> None:
    settings = _make_settings(tmp_path)
    (tmp_path / "secret.wav").write_bytes(b"RIFF")
    _write_wav(settings.uploads_dir / "up_valid123.wav", np.zeros((16, 2), dtype=np.float32))

    with pytest.raises((ValueError, FileNotFoundError)):
        resolve_upload_path(settings.uploads_dir, bad_id)

    proc = AudioInputProcessor()
    ctx = ProcessContext(
        node_id="src", cache_dir=settings.cache_dir, settings=settings, cache_key="b1_test"
    )
    with pytest.raises((ValueError, FileNotFoundError)):
        proc.run(inputs={}, params={"file_id": bad_id, "target_sr": 44100}, ctx=ctx)


# ---------------------------------------------------------------------------
# B2: audio_io.load_audio ffmpeg hardening & temp cleanup
# ---------------------------------------------------------------------------


def test_b2_load_audio_ffmpeg_flags_unique_tmp_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "clip.m4a"
    src.write_bytes(b"fake-m4a")
    dummy_audio = np.zeros((32, 2), dtype=np.float32)

    recorded: list[dict[str, Any]] = []
    temp_paths: list[Path] = []
    sf_calls = {"n": 0}

    def fake_sf_read(path_str: str, **kwargs: Any):
        sf_calls["n"] += 1
        # Fail every soundfile read on the original source, succeed on decoded tmp wav.
        if Path(path_str) == src:
            raise RuntimeError("unsupported format")
        return dummy_audio, 44100

    def fake_run_ok(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        out_path = Path(cmd[-1])
        temp_paths.append(out_path)
        recorded.append({"cmd": cmd, "kwargs": kwargs})
        assert out_path.exists(), "mkstemp output file should exist while ffmpeg runs"
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(audio_io.sf, "read", fake_sf_read)
    monkeypatch.setattr(audio_io.shutil, "which", lambda _name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(audio_io.subprocess, "run", fake_run_ok)

    audio_io.load_audio(src)
    audio_io.load_audio(src)

    assert len(recorded) == 2
    assert temp_paths[0] != temp_paths[1], "ffmpeg fallback must use unique temp files"
    for call, tmp_wav in zip(recorded, temp_paths, strict=True):
        cmd = call["cmd"]
        kwargs = call["kwargs"]
        assert "-nostdin" in cmd
        assert "-protocol_whitelist" in cmd
        pw_idx = cmd.index("-protocol_whitelist")
        assert cmd[pw_idx + 1] == "file"
        assert "-t" in cmd
        t_idx = cmd.index("-t")
        assert int(cmd[t_idx + 1]) > 0
        assert kwargs.get("timeout") == 60
        assert isinstance(kwargs.get("env"), dict)
        assert not str(tmp_wav).endswith(".decoded.wav")
        assert not tmp_wav.exists(), "decoded temp wav must be deleted after load_audio"

    # Error cleanup path (both CalledProcessError and TimeoutExpired)
    err_paths: list[Path] = []

    def fake_run_fail(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        err_paths.append(Path(cmd[-1]))
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(audio_io.subprocess, "run", fake_run_fail)
    with pytest.raises(subprocess.CalledProcessError):
        audio_io.load_audio(src)
    assert err_paths and not err_paths[-1].exists()

    def fake_run_timeout(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        err_paths.append(Path(cmd[-1]))
        raise subprocess.TimeoutExpired(cmd, timeout=60)

    monkeypatch.setattr(audio_io.subprocess, "run", fake_run_timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        audio_io.load_audio(src)
    assert len(err_paths) == 2 and not err_paths[-1].exists()


# ---------------------------------------------------------------------------
# B3: .gcloudignore keeps frontend/src/ & Dockerfile dynamic PORT/exec
# ---------------------------------------------------------------------------


def test_b3_gcloudignore_and_dockerfile_healthcheck() -> None:
    gcloudignore = (REPO_ROOT / ".gcloudignore").read_text(encoding="utf-8")
    active_lines = [
        line.strip()
        for line in gcloudignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    forbidden = {"frontend", "frontend/", "frontend/src", "frontend/src/"}
    assert not (set(active_lines) & forbidden), (
        f".gcloudignore must not exclude frontend/src/: found {set(active_lines) & forbidden}"
    )

    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    hc_match = re.search(r"HEALTHCHECK[^\n]*\\\n\s*CMD[^\n]*", dockerfile)
    assert hc_match is not None, "Dockerfile must define a HEALTHCHECK command"
    hc_block = hc_match.group(0)
    assert "PORT" in hc_block, "HEALTHCHECK must read PORT dynamically"
    assert "/api/health" in hc_block
    assert "exec uvicorn" in dockerfile
    assert "${PORT:-8000}" in dockerfile


# ---------------------------------------------------------------------------
# B4: api_upload duration pre-check & api_export_zip deduplication
# ---------------------------------------------------------------------------


def test_b4_upload_duration_precheck_and_export_zip_dedup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRISMAUDIO_DATA_DIR", str(tmp_path / "data"))
    client = TestClient(main_mod.app)

    # Oversized probed duration must reject BEFORE load_audio runs
    monkeypatch.setattr(main_mod, "_probe_duration_sec", lambda _p: 9999.0)

    def fail_if_called(*args: Any, **kwargs: Any):
        raise AssertionError("load_audio must not be called when probed duration exceeds limit")

    monkeypatch.setattr(main_mod, "load_audio", fail_if_called)
    resp = client.post(
        "/api/upload",
        files={"file": ("too_long.wav", b"RIFFfakewavbytes", "audio/wav")},
    )
    assert resp.status_code == 400
    assert "duration" in resp.json()["detail"].lower()

    # Restore load_audio for export-zip test
    monkeypatch.setattr(main_mod, "load_audio", audio_io.load_audio)
    cache_dir = tmp_path / "data" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    aid = "art_dedup_01"
    _write_wav(cache_dir / f"{aid}.wav", np.zeros((100, 2), dtype=np.float32), sr=22050)

    zip_resp = client.post(
        "/api/artifacts/export-zip",
        json={"artifact_ids": [aid, aid, aid], "labels": {aid: "vocals"}},
    )
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        assert zf.namelist() == ["vocals.wav"]


# ---------------------------------------------------------------------------
# B5: DAG cache keys use real upload SHA-256 & atomic writes leave no .tmp
# ---------------------------------------------------------------------------


def test_b5_dag_cache_invalidates_on_upload_mutation_and_no_tmp_files(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    sr = 22050
    t = np.linspace(0.0, 0.25, int(0.25 * sr), endpoint=False, dtype=np.float32)
    file_id = "up_b5mutation"
    upload_path = settings.uploads_dir / f"{file_id}.wav"

    sig1 = 0.2 * np.sin(2.0 * np.pi * 440.0 * t)
    _write_wav(upload_path, np.stack([sig1, sig1], axis=-1), sr=sr)

    graph = GraphSpec(
        id="b5-graph",
        name="B5 Test",
        nodes=[
            GraphNode(
                id="src",
                type="audio_input",
                params={"file_id": file_id, "file_hash": "stale_caller_hash", "target_sr": sr},
            )
        ],
        edges=[],
    )

    r1 = run_graph(graph, settings=settings)
    assert r1.status == "completed"
    assert r1.executed_count == 1
    assert r1.cache_hits == 0
    key1 = r1.results["src"].cache_key

    # Unchanged file hits cache
    r2 = run_graph(graph, settings=settings)
    assert r2.status == "completed"
    assert r2.cache_hits == 1
    assert r2.executed_count == 0
    assert r2.results["src"].cache_key == key1

    # Mutate file bytes under identical file_id and stale file_hash -> cache miss
    sig2 = 0.4 * np.sin(2.0 * np.pi * 880.0 * t)
    _write_wav(upload_path, np.stack([sig2, sig2], axis=-1), sr=sr)

    r3 = run_graph(graph, settings=settings)
    assert r3.status == "completed"
    assert r3.executed_count == 1
    assert r3.cache_hits == 0
    assert r3.results["src"].cache_key != key1

    lingering_tmp = list(settings.cache_dir.rglob("*.tmp"))
    assert lingering_tmp == [], f"Lingering temp files in cache_dir: {lingering_tmp}"


# ---------------------------------------------------------------------------
# D1: 4x oversampled true-peak measurement & limiter ceiling on Fs/4 sine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("amp", [1.0, 1.5])
def test_d1_soft_limit_true_peak_on_fs4_sine(amp: float) -> None:
    sr = 44100
    n = sr // 2
    t = np.arange(n, dtype=np.float64)
    # Phase pi/4 produces worst-case inter-sample peak above discrete sample values.
    mono = amp * np.sin(2.0 * np.pi * (sr / 4.0) * t / sr + np.pi / 4.0)
    stereo = np.stack([mono, mono], axis=-1).astype(np.float32)

    limited = audio_io.soft_limit(stereo, ceiling_db=-1.0)
    tp_db = audio_io.measure_true_peak_db(limited)
    assert tp_db <= -1.0 + 0.1, f"Expected <= -0.9 dBTP for amp={amp}, got {tp_db:.3f} dBTP"


def test_d1_measure_true_peak_empty_returns_minus_90() -> None:
    assert audio_io.measure_true_peak_db(np.array([], dtype=np.float32)) == -90.0
    assert audio_io.measure_true_peak_db(np.zeros((0, 2), dtype=np.float32)) == -90.0


# ---------------------------------------------------------------------------
# D2: DeClipperProcessor bit-exact bypass on clean sine & reduces flat clips
# ---------------------------------------------------------------------------


def test_d2_declipper_bit_exact_clean_and_repairs_clipped(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    sr = 44100
    t = np.linspace(0.0, 0.5, int(0.5 * sr), endpoint=False, dtype=np.float32)
    amp_m12 = float(10.0 ** (-12.0 / 20.0))
    clean_m = amp_m12 * np.sin(2.0 * np.pi * 440.0 * t)
    clean = np.stack([clean_m, clean_m], axis=-1).astype(np.float32)
    clean_path = _write_wav(tmp_path / "clean.wav", clean, sr=sr)

    proc = DeClipperProcessor()
    ctx_clean = ProcessContext(
        node_id="dc1", cache_dir=settings.cache_dir, settings=settings, cache_key="d2_clean"
    )
    out_clean_art = proc.run(
        inputs={"audio": {"file_path": str(clean_path)}},
        params={"threshold": 0.96, "headroom_db": -1.0},
        ctx=ctx_clean,
    )["audio"]
    out_clean, _ = audio_io.load_audio(Path(out_clean_art.file_path))
    assert np.max(np.abs(out_clean - clean)) == 0.0

    # Hard-clipped signal with flat plateaus
    clipped_m = np.clip(2.0 * np.sin(2.0 * np.pi * 220.0 * t), -0.98, 0.98).astype(np.float32)
    clipped = np.stack([clipped_m, clipped_m], axis=-1)
    clipped_path = _write_wav(tmp_path / "clipped.wav", clipped, sr=sr)

    def _count_flat_runs(x: np.ndarray) -> int:
        total = 0
        for ch in (0, 1):
            same = (np.abs(np.diff(x[:, ch])) < 1e-5) & (np.abs(x[:-1, ch]) > 0.45)
            total += int(np.sum(same[:-1] & same[1:]))
        return total

    before_flats = _count_flat_runs(clipped)
    assert before_flats > 0

    ctx_clip = ProcessContext(
        node_id="dc2", cache_dir=settings.cache_dir, settings=settings, cache_key="d2_clip"
    )
    out_clip_art = proc.run(
        inputs={"audio": {"file_path": str(clipped_path)}},
        params={"threshold": 0.96, "headroom_db": -1.0},
        ctx=ctx_clip,
    )["audio"]
    out_clip, _ = audio_io.load_audio(Path(out_clip_art.file_path))
    after_flats = _count_flat_runs(out_clip)
    assert after_flats < before_flats


# ---------------------------------------------------------------------------
# D3: _reinjection on silent stems & cascade_peel exact mode respects alpha=0
# ---------------------------------------------------------------------------


def test_d3_reinjection_silent_stems_and_cascade_peel_alpha_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mix = np.random.default_rng(7).normal(0.0, 0.1, size=(1024, 2)).astype(np.float32)
    zeros = np.zeros_like(mix)
    reinjected = _reinjection(mix, {"a": zeros.copy(), "b": zeros.copy()}, alpha=1.0)
    rebuilt = reinjected["a"] + reinjected["b"]
    assert float(np.max(np.abs(rebuilt - mix))) < 1e-6

    # Ensure cascade_peel source does not force max(alpha, 1.0) and passes alpha=0.0 cleanly
    sep_src = (REPO_ROOT / "backend" / "prismaudio" / "processors" / "separation_dsp.py").read_text(
        encoding="utf-8"
    )
    assert "max(alpha, 1.0)" not in sep_src

    seen_alphas: list[float] = []
    orig_reinject = _reinjection

    def spy_reinject(m: np.ndarray, st: dict[str, np.ndarray], alpha: float) -> dict[str, np.ndarray]:
        seen_alphas.append(alpha)
        return orig_reinject(m, st, alpha)

    monkeypatch.setattr("prismaudio.processors.separation_dsp._reinjection", spy_reinject)

    settings = _make_settings(tmp_path)
    demo_mix, _ = generate_demo_mix("clean_studio", duration_sec=2.0, sr=22050)
    mix_path = _write_wav(tmp_path / "mix.wav", demo_mix, sr=22050)

    proc = CascadePeelSeparatorProcessor()
    ctx = ProcessContext(
        node_id="peel", cache_dir=settings.cache_dir, settings=settings, cache_key="d3_peel"
    )
    proc.run(
        inputs={"audio": {"file_path": str(mix_path)}},
        params={
            "drum_sharpness": 2.2,
            "vocal_focus": 2.0,
            "bass_cutoff_hz": 235.0,
            "mode": "exact",
            "residual_reinjection": 0.0,
        },
        ctx=ctx,
    )
    assert seen_alphas == [0.0]


# ---------------------------------------------------------------------------
# D4: compute_bleed_xray handles mismatched stem lengths
# ---------------------------------------------------------------------------


def test_d4_bleed_xray_handles_shorter_and_longer_stems() -> None:
    sr = 22050
    mix = np.random.default_rng(1).normal(0.0, 0.1, size=(sr, 2)).astype(np.float32)
    short_stem = mix[: sr // 2].copy()
    long_stem = np.concatenate([mix, mix[: sr // 2]], axis=0)

    report = compute_bleed_xray(
        mix, {"short": short_stem, "long": long_stem}, sr=sr
    )
    assert "bleed_score" in report
    assert "residual_energy_pct" in report
    assert len(report["matrix"]) == report["freq_bins"]


# ---------------------------------------------------------------------------
# D5: analyze_health clean vs degraded & pure 60 Hz bass sine
# ---------------------------------------------------------------------------


def test_d5_analyze_health_clean_degraded_and_pure_60hz_sine() -> None:
    sr = 44100
    clean_mix, _ = generate_demo_mix("clean_studio", duration_sec=4.0, sr=sr)
    clean_rep = analyze_health(clean_mix, sr)
    assert clean_rep.health_score >= 85
    assert clean_rep.hum_detected_hz is None
    assert clean_rep.clipping_samples == 0

    t = np.linspace(0.0, 4.0, 4 * sr, endpoint=False, dtype=np.float32)
    bass_60 = (0.3 * np.sin(2.0 * np.pi * 60.0 * t)).astype(np.float32)
    bass_rep = analyze_health(np.stack([bass_60, bass_60], axis=-1), sr)
    assert bass_rep.hum_detected_hz is None

    degraded_mix, _ = generate_demo_mix("degraded_studio", duration_sec=4.0, sr=sr)
    deg_rep = analyze_health(degraded_mix, sr)
    assert deg_rep.clipping_samples > 0
    assert deg_rep.hum_detected_hz == 60.0


# ---------------------------------------------------------------------------
# D6: Demucs subprocess hardening + SpectralPatch deterministic inpaint
# ---------------------------------------------------------------------------


def test_d6_demucs_executable_env_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRISMAUDIO_ADMIN_TOKEN", "secret-token-d6")
    settings = _make_settings(tmp_path)
    src_wav = _write_wav(tmp_path / "mix.wav", np.zeros((2048, 2), dtype=np.float32), sr=44100)

    captured: list[dict[str, Any]] = []

    def fake_run_ok(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.append({"cmd": cmd, "kwargs": kwargs})
        out_dir = Path(cmd[cmd.index("-o") + 1])
        model = cmd[cmd.index("-n") + 1]
        stem_dir = out_dir / model / src_wav.stem
        stem_dir.mkdir(parents=True, exist_ok=True)
        _write_wav(stem_dir / "vocals.wav", np.zeros((2048, 2), dtype=np.float32), sr=44100)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("prismaudio.processors.neural_adapters.subprocess.run", fake_run_ok)
    proc = DemucsV4Processor()
    ctx = ProcessContext(
        node_id="dem", cache_dir=settings.cache_dir, settings=settings, cache_key="d6_ok"
    )
    out = proc.run(
        inputs={"audio": {"file_path": str(src_wav)}},
        params={"model": "htdemucs", "shifts": 1},
        ctx=ctx,
    )
    assert "vocals" in out
    assert len(captured) == 1
    assert captured[0]["cmd"][0] == sys.executable
    env = captured[0]["kwargs"].get("env")
    assert isinstance(env, dict)
    assert "PRISMAUDIO_ADMIN_TOKEN" not in env
    timeout = captured[0]["kwargs"].get("timeout")
    assert isinstance(timeout, int) and timeout >= 10

    def fake_run_timeout(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd, timeout=kwargs.get("timeout", 10))

    monkeypatch.setattr("prismaudio.processors.neural_adapters.subprocess.run", fake_run_timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        proc.run(
            inputs={"audio": {"file_path": str(src_wav)}},
            params={"model": "htdemucs", "shifts": 1},
            ctx=ctx,
        )


def test_d6_spectral_patch_inpaint_deterministic_phase_and_preserves_outside(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    sr = 22050
    dur = 1.0
    t = np.linspace(0.0, dur, int(dur * sr), endpoint=False, dtype=np.float32)
    base = 0.2 * np.sin(2.0 * np.pi * 440.0 * t)
    burst = np.zeros_like(t)
    burst_mask_t = (t >= 0.4) & (t <= 0.6)
    burst[burst_mask_t] = 0.35 * np.sin(2.0 * np.pi * 2000.0 * t[burst_mask_t])
    sig = base + burst
    stereo = np.stack([sig, sig], axis=-1).astype(np.float32)
    src_path = _write_wav(tmp_path / "burst.wav", stereo, sr=sr)

    patches = [
        {
            "id": "p1",
            "t0": 0.4,
            "t1": 0.6,
            "f0": 1500.0,
            "f1": 2500.0,
            "gain_db": -28.0,
            "mode": "inpaint",
            "feather": 0.0,
        }
    ]
    proc = TimeFreqPatchMaskProcessor()
    ctx1 = ProcessContext(
        node_id="sp1", cache_dir=settings.cache_dir, settings=settings, cache_key="d6_inpaint_1"
    )
    ctx2 = ProcessContext(
        node_id="sp2", cache_dir=settings.cache_dir, settings=settings, cache_key="d6_inpaint_2"
    )
    art1 = proc.run(inputs={"audio": {"file_path": str(src_path)}}, params={"patches": patches}, ctx=ctx1)["audio"]
    art2 = proc.run(inputs={"audio": {"file_path": str(src_path)}}, params={"patches": patches}, ctx=ctx2)["audio"]
    out1, _ = audio_io.load_audio(Path(art1.file_path))
    out2, _ = audio_io.load_audio(Path(art2.file_path))

    # Deterministic output across runs
    assert np.array_equal(out1, out2)

    # Phase inside masked region changes meaningfully
    n_fft, hop = 2048, 512
    freqs, times, z_in = signal.stft(stereo[:, 0], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    _, _, z_out = signal.stft(out1[:, 0], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    f_sel = (freqs >= 1500.0) & (freqs <= 2500.0)
    t_sel = (times >= 0.42) & (times <= 0.58)
    region = np.outer(f_sel, t_sel)
    phase_diff = np.abs(np.angle(np.exp(1j * (np.angle(z_out[region]) - np.angle(z_in[region])))))
    assert float(np.mean(phase_diff)) > 0.1

    # Outside patch region is closely preserved
    outside = (t < 0.2) | (t > 0.8)
    corr = float(np.corrcoef(stereo[outside, 0], out1[outside, 0])[0, 1])
    assert corr > 0.999


# ---------------------------------------------------------------------------
# F1: engine.ts NULL mode sets gA = 0.5, gB = -0.5 regardless of lufsMatch
# ---------------------------------------------------------------------------


def test_f1_engine_null_mode_gains(tmp_path: Path) -> None:
    engine_src = (REPO_ROOT / "frontend" / "src" / "audio" / "engine.ts").read_text(encoding="utf-8")
    null_match = re.search(r"else\s+if\s*\(\s*mode\s*===\s*'NULL'\s*\)\s*\{([^}]*)\}", engine_src)
    assert null_match is not None, "engine.ts must handle NULL monitor mode"
    null_body = null_match.group(1)
    assert re.search(r"\bgA\s*=\s*0\.5\s*;", null_body)
    assert re.search(r"\bgB\s*=\s*-0\.5\s*;", null_body)
    assert "matchA" not in null_body and "matchB" not in null_body

    if _node_and_esbuild_available():
        engine_mod = (REPO_ROOT / "frontend" / "src" / "audio" / "engine").as_posix()
        entry_ts = f"""
import assert from 'node:assert/strict';
import {{ PrismAudioEngine }} from {json.dumps(engine_mod)};

const engine = new PrismAudioEngine() as any;
const setCalls: Record<string, number> = {{}};
engine.ctx = {{ currentTime: 1.0 }};
engine.abGainA = {{ gain: {{ setTargetAtTime: (v: number) => {{ setCalls.gA = v; }} }} }};
engine.abGainB = {{ gain: {{ setTargetAtTime: (v: number) => {{ setCalls.gB = v; }} }} }};

engine.updateAB('NULL', 0.25, true, -6.0, -20.0);
assert.equal(setCalls.gA, 0.5);
assert.equal(setCalls.gB, -0.5);

engine.updateAB('NULL', 0.85, false, -14.0, -14.0);
assert.equal(setCalls.gA, 0.5);
assert.equal(setCalls.gB, -0.5);
console.log('F1_OK');
"""
        proc = _bundle_and_run_ts(entry_ts, tmp_path)
        assert proc.returncode == 0, f"Node F1 check failed: {proc.stdout}\n{proc.stderr}"
        assert "F1_OK" in proc.stdout


# ---------------------------------------------------------------------------
# F2: App.tsx handleApplyAutoFix respects insert_after_node_id & reroutes edges
# ---------------------------------------------------------------------------


def test_f2_app_autofix_insert_after_and_reroutes_outgoing_audio_edges() -> None:
    app_src = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    start = app_src.index("const handleApplyAutoFix")
    end = app_src.index("const handleUpload", start)
    block = app_src[start:end]

    assert "suggestion.insert_after_node_id" in block
    assert "suggestedHasAudioOut" in block or "outputs.some((o) => o.type === 'audio')" in block
    assert "e.source === upstreamId" in block
    assert "(e.sourceHandle || 'audio') === srcHandle" in block
    assert "source: fixId" in block
    assert "sourceHandle: fixOutHandle" in block
    assert "target: fixId" in block


# ---------------------------------------------------------------------------
# F3: SpectrogramEditor.tsx log-frequency Y-axis ticks
# ---------------------------------------------------------------------------


def test_f3_spectrogram_editor_log_frequency_y_axis() -> None:
    spec_src = (REPO_ROOT / "frontend" / "src" / "components" / "SpectrogramEditor.tsx").read_text(
        encoding="utf-8"
    )
    assert "const logMin = Math.log(spectrogram.f_min);" in spec_src
    assert "const logMax = Math.log(spectrogram.f_max);" in spec_src
    assert re.search(r"logMax\s*-\s*Math\.log\(f\)", spec_src)
    assert re.search(r"logMax\s*-\s*logMin", spec_src)

    # Ensure the Y-axis tick container does not use linear flex-col justify-between
    axis_start = spec_src.index("[16000, 8000, 4000, 1000, 400, 100]")
    axis_context = spec_src[max(0, axis_start - 200) : axis_start + 50]
    assert "flex-col" not in axis_context
    assert "justify-between" not in axis_context
    assert "top: `${topPct}%`" in spec_src[axis_start : axis_start + 800]


# ---------------------------------------------------------------------------
# F4: client.ts runGraphStream error handling, fallback, and JSON.parse isolation
# ---------------------------------------------------------------------------


def test_f4_client_run_graph_stream_error_and_fallback_contract(tmp_path: Path) -> None:
    client_src = (REPO_ROOT / "frontend" / "src" / "api" / "client.ts").read_text(encoding="utf-8")
    start = client_src.index("export async function runGraphStream")
    end = client_src.index("export async function fetchSpectrogram", start)
    block = client_src[start:end]

    # Must check !res.ok and throw before checking !res.body fallback
    not_ok_pos = block.index("if (!res.ok)")
    not_body_pos = block.index("if (!res.body)")
    assert not_ok_pos < not_body_pos
    assert "return runGraph(graph, bypassCache);" in block[not_body_pos : not_body_pos + 80]

    # JSON.parse must be isolated in its own try/catch so thrown server errors aren't swallowed
    parse_pos = block.index("JSON.parse(jsonStr)")
    evt_err_pos = block.index("throw new Error(evt.error")
    parse_catch = block.index("catch", parse_pos)
    assert parse_pos < parse_catch < evt_err_pos

    if _node_and_esbuild_available():
        client_mod = (REPO_ROOT / "frontend" / "src" / "api" / "client").as_posix()
        entry_ts = f"""
import assert from 'node:assert/strict';
import {{ runGraphStream }} from {json.dumps(client_mod)};

const dummyGraph: any = {{ id: 'g', name: 'g', description: '', nodes: [], edges: [] }};
const origFetch = globalThis.fetch;

try {{
  // Case 1: !res.ok must throw immediately without calling /api/graph/run
  const calls1: string[] = [];
  globalThis.fetch = (async (url: string) => {{
    calls1.push(url);
    return {{
      ok: false,
      status: 500,
      body: null,
      json: async () => ({{ detail: 'Server failed parsing JSON upstream' }}),
    }} as any;
  }}) as any;
  await assert.rejects(
    () => runGraphStream(dummyGraph, () => {{}}),
    /Server failed parsing JSON upstream/
  );
  assert.equal(calls1.length, 1);
  assert.ok(calls1[0].includes('/api/graph/run-stream'));

  // Case 2: res.ok && !res.body must fall back to /api/graph/run
  const calls2: string[] = [];
  globalThis.fetch = (async (url: string) => {{
    calls2.push(url);
    if (url.includes('/run-stream')) {{
      return {{ ok: true, status: 200, body: null }} as any;
    }}
    return {{
      ok: true,
      status: 200,
      json: async () => ({{ status: 'completed', results: {{}}, executed_count: 0, cache_hits: 0, total_elapsed_ms: 1 }}),
    }} as any;
  }}) as any;
  const fallbackRes = await runGraphStream(dummyGraph, () => {{}});
  assert.equal(fallbackRes.status, 'completed');
  assert.equal(calls2.length, 2);
  assert.ok(calls2[1].includes('/api/graph/run?'));

  // Case 3: SSE error event mentioning "JSON" must not be swallowed
  const enc = new TextEncoder();
  const payload = 'event: error\\ndata: ' + JSON.stringify({{ event: 'error', error: 'Invalid JSON in node output' }}) + '\\n\\n';
  globalThis.fetch = (async () => ({{
    ok: true,
    status: 200,
    body: new ReadableStream({{
      start(controller) {{
        controller.enqueue(enc.encode(payload));
        controller.close();
      }},
    }}),
  }})) as any;
  await assert.rejects(
    () => runGraphStream(dummyGraph, () => {{}}),
    /Invalid JSON in node output/
  );
  console.log('F4_OK');
}} finally {{
  globalThis.fetch = origFetch;
}}
"""
        proc = _bundle_and_run_ts(entry_ts, tmp_path)
        assert proc.returncode == 0, f"Node F4 check failed: {proc.stdout}\n{proc.stderr}"
        assert "F4_OK" in proc.stdout


# ---------------------------------------------------------------------------
# F5: App.tsx handleUpload empty-canvas params & frontend/package.json engines
# ---------------------------------------------------------------------------


def test_f5_upload_empty_canvas_params_and_node_engine() -> None:
    app_src = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    start = app_src.index("const handleUpload = async")
    end = app_src.index("const handleExportRecipe", start)
    upload_block = app_src[start:end]

    else_start = upload_block.index("} else {")
    else_block = upload_block[else_start:]
    assert "handleAddNode(srcSpec" in else_block
    assert "file_id: uploaded.file_id" in else_block
    assert "file_hash: uploaded.file_hash" in else_block
    assert "target_sr: 44100" in else_block

    pkg = json.loads((REPO_ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert pkg.get("engines", {}).get("node") == ">=20"
