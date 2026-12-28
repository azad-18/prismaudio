"""Quantitative DSP verification tests on synthetic ground-truth audio fixtures."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from scipy import signal

from prismaudio.audio_io import load_audio, measure_lufs, save_audio
from prismaudio.config import get_settings
from prismaudio.fixtures import generate_synthetic_stems
from prismaudio.processors import register_all
from prismaudio.registry import ProcessContext, registry

register_all()


def _ctx(tmp_path: Path, tag: str) -> ProcessContext:
    settings = get_settings()
    return ProcessContext(node_id=tag, cache_dir=tmp_path, settings=settings, cache_key=tag)


def _save_art(tmp_path: Path, name: str, arr: np.ndarray, sr: int) -> dict:
    p = tmp_path / f"{name}.wav"
    save_audio(p, arr, sr)
    return {"kind": "audio", "artifact_id": name, "file_path": str(p), "sample_rate": sr, "channels": 2}


def test_cascade_peel_conserves_energy(tmp_path: Path) -> None:
    sr = 22050
    stems = generate_synthetic_stems(duration_sec=3.0, sr=sr)
    mix = stems["vocals"] + stems["pad"] + stems["bass"] + stems["drums"]
    mix = mix / (np.max(np.abs(mix)) + 1e-8) * 0.75
    art = _save_art(tmp_path, "mix", mix, sr)

    proc = registry.get("cascade_peel")
    out = proc.run(
        {"audio": art},
        proc.resolve_params({"mode": "exact", "residual_reinjection": 1.0}),
        _ctx(tmp_path, "peel"),
    )
    recon = np.zeros_like(mix)
    for key in ("vocals", "drums", "bass", "other"):
        s, _ = load_audio(Path(out[key].file_path))
        recon += s
    rmse = float(np.sqrt(np.mean((mix - recon) ** 2)))
    assert rmse < 1e-4, f"Expected near-exact energy conservation, got RMSE={rmse}"


def test_mid_side_isolates_center_vocal_over_wide_pad(tmp_path: Path) -> None:
    sr = 22050
    stems = generate_synthetic_stems(duration_sec=3.0, sr=sr)
    mix = stems["vocals"] + stems["pad"]
    art = _save_art(tmp_path, "vp", mix, sr)

    proc = registry.get("mid_side_split")
    out = proc.run(
        {"audio": art},
        proc.resolve_params({"focus": 2.4}),
        _ctx(tmp_path, "ms"),
    )
    center, _ = load_audio(Path(out["center"].file_path))
    sides, _ = load_audio(Path(out["sides"].file_path))

    # Measure correlation with ground-truth vocal vs pad
    c_mono = np.mean(center, axis=1)
    v_mono = np.mean(stems["vocals"], axis=1)
    s_side = 0.5 * (sides[:, 0] - sides[:, 1])
    p_side = 0.5 * (stems["pad"][:, 0] - stems["pad"][:, 1])
    corr_vox = float(np.corrcoef(c_mono, v_mono)[0, 1])
    corr_pad = float(np.corrcoef(s_side, p_side)[0, 1])
    assert corr_vox > 0.75, f"Center vocal correlation too low: {corr_vox}"
    assert corr_pad > 0.85, f"Side pad correlation too low: {corr_pad}"


def test_hum_notch_attenuates_60hz_over_20db(tmp_path: Path) -> None:
    sr = 22050
    t = np.arange(sr * 3) / sr
    tone = 0.2 * np.sin(2 * np.pi * 440.0 * t)
    hum = 0.15 * np.sin(2 * np.pi * 60.0 * t) + 0.08 * np.sin(2 * np.pi * 120.0 * t)
    x = np.stack([tone + hum, tone + hum], axis=-1).astype(np.float32)

    proc = registry.get("hum_notch")
    out = proc.run(
        {"audio": _save_art(tmp_path, "hum", x, sr)},
        proc.resolve_params({"base_freq": 60.0, "harmonics": 4, "q": 30.0}),
        _ctx(tmp_path, "hum_out"),
    )
    y, _ = load_audio(Path(out["audio"].file_path))

    def band_db(sig: np.ndarray, freq: float) -> float:
        f, p = signal.welch(sig[:, 0], fs=sr, nperseg=8192)
        idx = int(np.argmin(np.abs(f - freq)))
        return float(10 * np.log10(p[idx] + 1e-18))

    drop_60 = band_db(x, 60.0) - band_db(y, 60.0)
    drop_440 = abs(band_db(x, 440.0) - band_db(y, 440.0))
    assert drop_60 > 20.0, f"Expected >20 dB attenuation at 60 Hz, got {drop_60:.1f} dB"
    assert drop_440 < 1.5, f"440 Hz musical tone should stay intact, delta={drop_440:.2f} dB"


def test_wiener_denoiser_improves_snr(tmp_path: Path) -> None:
    rng = np.random.default_rng(7)
    sr = 22050
    t = np.arange(sr * 4) / sr
    # Speech-like bursty tone with quiet gaps so noise profile is clearly visible
    env = np.where((t % 1.0) > 0.35, 1.0, 0.0)
    clean = (0.35 * env * np.sin(2 * np.pi * 520.0 * t)).astype(np.float32)
    noise = rng.normal(0.0, 0.04, len(t)).astype(np.float32)
    noisy = np.stack([clean + noise, clean + noise], axis=-1)

    proc = registry.get("wiener_denoise")
    out = proc.run(
        {"audio": _save_art(tmp_path, "noisy", noisy, sr)},
        proc.resolve_params({"strength": 0.85, "smoothing": 0.6}),
        _ctx(tmp_path, "den"),
    )
    denoised, _ = load_audio(Path(out["audio"].file_path))
    quiet = env == 0.0
    in_noise_rms = float(np.sqrt(np.mean(noisy[quiet] ** 2)))
    out_noise_rms = float(np.sqrt(np.mean(denoised[quiet] ** 2)))
    gain_db = 20.0 * np.log10((in_noise_rms + 1e-9) / (out_noise_rms + 1e-9))
    assert gain_db > 6.0, f"Expected >6 dB noise floor reduction, got {gain_db:.1f} dB"


def test_declipper_reduces_flat_clips(tmp_path: Path) -> None:
    sr = 22050
    t = np.arange(sr * 2) / sr
    clean = 0.6 * np.sin(2 * np.pi * 220.0 * t)
    clipped = np.clip(clean * 2.2, -0.99, 0.99).astype(np.float32)
    x = np.stack([clipped, clipped], axis=-1)

    proc = registry.get("declipper")
    out = proc.run(
        {"audio": _save_art(tmp_path, "clip", x, sr)},
        proc.resolve_params({"threshold": 0.96, "headroom_db": -1.0}),
        _ctx(tmp_path, "decl"),
    )
    y, _ = load_audio(Path(out["audio"].file_path))
    assert int(np.sum(np.abs(y) >= 0.985)) == 0


def test_loudness_normalizer_hits_target(tmp_path: Path) -> None:
    sr = 44100
    stems = generate_synthetic_stems(duration_sec=3.0, sr=sr)
    quiet = (stems["vocals"] + stems["pad"]) * 0.2
    proc = registry.get("loudness_norm")
    out = proc.run(
        {"audio": _save_art(tmp_path, "quiet", quiet, sr)},
        proc.resolve_params({"target_lufs": -14.0, "ceiling_db": -1.0}),
        _ctx(tmp_path, "norm"),
    )
    y, _ = load_audio(Path(out["audio"].file_path))
    lufs = measure_lufs(y, sr)
    assert abs(lufs - (-14.0)) <= 0.7, f"Expected ~-14 LUFS, got {lufs:.2f}"


def test_spectral_patch_attenuates_target_region(tmp_path: Path) -> None:
    sr = 22050
    t = np.arange(sr * 3) / sr
    # 1000 Hz whistle during [1.0, 2.0]s + 300 Hz bass tone everywhere
    whistle = np.where((t >= 1.0) & (t <= 2.0), 0.35 * np.sin(2 * np.pi * 1000.0 * t), 0.0)
    base = 0.25 * np.sin(2 * np.pi * 300.0 * t)
    x = np.stack([base + whistle, base + whistle], axis=-1).astype(np.float32)

    proc = registry.get("spectral_patch")
    out = proc.run(
        {"audio": _save_art(tmp_path, "whistle", x, sr)},
        proc.resolve_params(
            {
                "patches": [
                    {
                        "id": "p1",
                        "t0": 1.0,
                        "t1": 2.0,
                        "f0": 850.0,
                        "f1": 1150.0,
                        "gain_db": -36.0,
                        "mode": "attenuate",
                        "feather": 0.1,
                    }
                ]
            }
        ),
        _ctx(tmp_path, "patch"),
    )
    y, _ = load_audio(Path(out["audio"].file_path))
    # Compare RMS difference in [1.15, 1.85]s after bandpassing around 1000 Hz
    sos = signal.butter(4, [850.0, 1150.0], btype="bandpass", fs=sr, output="sos")
    seg_in = signal.sosfiltfilt(sos, x[int(1.15 * sr) : int(1.85 * sr), 0])
    seg_out = signal.sosfiltfilt(sos, y[int(1.15 * sr) : int(1.85 * sr), 0])
    drop_db = 20.0 * np.log10((np.sqrt(np.mean(seg_in**2)) + 1e-9) / (np.sqrt(np.mean(seg_out**2)) + 1e-9))
    assert drop_db > 15.0, f"Expected >15 dB patch attenuation, got {drop_db:.1f} dB"
