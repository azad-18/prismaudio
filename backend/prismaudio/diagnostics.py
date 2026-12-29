"""Explainable Signal Health Scorecard, Auto-Fix Planner, and Bleed X-Ray Analyzer."""

from __future__ import annotations

import numpy as np
from scipy import signal

from .audio_io import ensure_stereo, measure_lufs, measure_rms_db, measure_true_peak_db
from .models import FixSuggestion, HealthReport


def _detect_mains_hum(mono: np.ndarray, sr: int) -> tuple[float | None, float | None]:
    """Check 50 Hz and 60 Hz narrowband peaks and harmonics relative to adjacent noise floor."""
    if len(mono) < sr // 2:
        return None, None
    freqs, psd = signal.welch(mono, fs=sr, nperseg=min(len(mono), 16384))
    psd_db = 10.0 * np.log10(psd + 1e-18)

    def _band_prom(target_f: float) -> tuple[float, float]:
        if target_f >= sr * 0.45:
            return 0.0, -120.0
        idx = int(np.argmin(np.abs(freqs - target_f)))
        band = (freqs >= target_f - 14.0) & (freqs <= target_f + 14.0) & (np.abs(freqs - target_f) > 3.5)
        if not np.any(band):
            return 0.0, -120.0
        local_floor = float(np.median(psd_db[band]))
        peak_db = float(np.max(psd_db[max(0, idx - 1) : min(len(psd_db), idx + 2)]))
        return peak_db - local_floor, peak_db

    best_hz: float | None = None
    best_prominence = 0.0
    best_peak_db: float | None = None

    for target_hz in (50.0, 60.0):
        h1_prom, h1_peak_db = _band_prom(target_hz)
        h2_prom, _ = _band_prom(target_hz * 2.0)
        h3_prom, _ = _band_prom(target_hz * 3.0)
        # Require both fundamental and 2nd or 3rd harmonic prominence to avoid flagging pure bass notes
        if h1_prom > 8.0 and (h2_prom > 4.0 or h3_prom > 4.0) and h1_prom > best_prominence:
            best_prominence = h1_prom
            best_hz = target_hz
            best_peak_db = round(h1_peak_db, 1)

    return best_hz, best_peak_db


def _count_click_events(mono: np.ndarray, sr: int) -> int:
    """Detect short, isolated impulse spikes using high-pass second derivative."""
    if len(mono) < 64:
        return 0
    sos = signal.butter(2, min(2500.0, sr * 0.4), btype="highpass", fs=sr, output="sos")
    hp = signal.sosfilt(sos, mono)
    med = float(np.median(np.abs(hp))) + 1e-6
    thresh = max(0.18, 16.0 * med)
    spikes = np.where(np.abs(hp) > thresh)[0]
    if spikes.size == 0:
        return 0
    # Cluster adjacent spike samples within 15 ms into distinct click events
    gap = int(0.015 * sr)
    events = 1 + int(np.sum(np.diff(spikes) > gap))
    return events


def analyze_health(
    audio: np.ndarray,
    sr: int,
    target_node_id: str | None = None,
) -> HealthReport:
    """Compute objective audio quality metrics and generate one-click Auto-Fix suggestions."""
    stereo = ensure_stereo(audio)
    mono = np.mean(stereo, axis=1)
    n_samples = len(stereo)
    duration = float(n_samples / max(sr, 1))

    lufs = measure_lufs(stereo, sr)
    peak_db = measure_true_peak_db(stereo)
    rms_db = measure_rms_db(stereo)
    crest_db = max(0.0, peak_db - rms_db)

    # Clipping detection: full-scale hits, flat-top plateaus (>=2 identical samples > 0.45),
    # and scaled hard-clipped peaks pinned sharply at exact +/-max_abs
    abs_audio = np.abs(stereo)
    max_abs = float(np.max(abs_audio)) if abs_audio.size else 0.0
    near_full = int(np.sum(abs_audio >= 0.985))
    flat_clips = 0
    sharp_pinned = 0
    pinned_both = False
    if max_abs > 0.45:
        pinned_both = bool(
            np.any(np.abs(stereo - max_abs) < 1e-5) and np.any(np.abs(stereo + max_abs) < 1e-5)
        )
    for ch in (0, 1):
        x = stereo[:, ch]
        if len(x) >= 2:
            same = (np.abs(np.diff(x)) < 1e-6) & (np.abs(x[:-1]) > 0.45)
            flat_clips += int(np.sum(same))
        if max_abs > 0.45 and pinned_both:
            hits = np.where(np.abs(np.abs(x) - max_abs) < 1e-5)[0]
            for i in hits:
                dl = abs(float(x[i]) - float(x[i - 1])) if i > 0 else 0.0
                dr = abs(float(x[i]) - float(x[i + 1])) if i + 1 < len(x) else 0.0
                if max(dl, dr) > 0.25 * max_abs:
                    sharp_pinned += 1
    clipping_samples = int(max(near_full, flat_clips, sharp_pinned))
    clipping_ratio_pct = float((clipping_samples / max(stereo.size, 1)) * 100.0)

    # Stereo phase correlation
    l, r = stereo[:, 0], stereo[:, 1]
    denom = float(np.sqrt(np.sum(l**2) * np.sum(r**2)) + 1e-12)
    phase_corr = float(np.clip(np.sum(l * r) / denom, -1.0, 1.0)) if max_abs > 1e-6 else 1.0

    # Short-frame RMS distribution -> noise floor & SNR estimate
    frame_len = max(256, int(0.05 * sr))
    n_frames = len(mono) // frame_len
    if n_frames >= 4:
        frames = mono[: n_frames * frame_len].reshape(n_frames, frame_len)
        frame_rms = np.sqrt(np.mean(frames**2, axis=1) + 1e-12)
        frame_db = 20.0 * np.log10(frame_rms + 1e-12)
        noise_floor_db = float(np.percentile(frame_db, 10))
        signal_level_db = float(np.percentile(frame_db, 90))
        peak_frame_db = float(np.percentile(frame_db, 95))
        has_quiet_gaps = (peak_frame_db - noise_floor_db) >= 18.0
        estimated_snr_db = float(max(0.0, signal_level_db - noise_floor_db))
    else:
        noise_floor_db = -72.0
        estimated_snr_db = 40.0
        has_quiet_gaps = True

    # Spectral flatness (1.0 = white noise, 0.0 = pure tonal)
    _, _, zxx = signal.stft(mono, fs=sr, nperseg=min(2048, max(256, len(mono))))
    power = np.abs(zxx) ** 2 + 1e-12
    geom_mean = np.exp(np.mean(np.log(power), axis=0))
    arith_mean = np.mean(power, axis=0)
    flatness = float(np.mean(geom_mean / arith_mean))

    hum_hz, hum_peak_db = _detect_mains_hum(mono, sr)
    click_events = _count_click_events(mono, sr)

    # Build explainable Auto-Fix suggestions
    suggestions: list[FixSuggestion] = []
    score = 100

    if clipping_samples > 0:
        sev = "critical" if clipping_samples > 25 else "warn"
        score -= 22 if sev == "critical" else 10
        suggestions.append(
            FixSuggestion(
                id="fix-declip",
                severity=sev,
                title="Reconstruct clipped peaks",
                reason=f"Detected {clipping_samples} clipped/flat-top samples ({clipping_ratio_pct:.3f}%). Insert cubic de-clipping before EQ or compression.",
                metric_name="Clipping",
                metric_value=f"{clipping_samples} samples",
                recommended_node_type="declipper",
                recommended_params={"threshold": 0.96},
                insert_after_node_id=target_node_id,
            )
        )

    if hum_hz is not None:
        score -= 14
        suggestions.append(
            FixSuggestion(
                id="fix-hum",
                severity="warn",
                title=f"Remove {int(hum_hz)} Hz mains hum",
                reason=f"Strong narrowband tone detected at {int(hum_hz)} Hz ({hum_peak_db} dB) indicating power-line hum.",
                metric_name="Mains Hum",
                metric_value=f"{int(hum_hz)} Hz",
                recommended_node_type="hum_notch",
                recommended_params={"base_freq": hum_hz, "harmonics": 5, "q": 30.0},
                insert_after_node_id=target_node_id,
            )
        )

    if click_events >= 2:
        score -= min(14, 3 * click_events)
        suggestions.append(
            FixSuggestion(
                id="fix-declick",
                severity="warn" if click_events < 10 else "critical",
                title="Repair impulse clicks & pops",
                reason=f"Detected {click_events} sharp transient spikes above the local spectral envelope.",
                metric_name="Clicks",
                metric_value=f"{click_events} events",
                recommended_node_type="declicker",
                recommended_params={"sensitivity": 0.65},
                insert_after_node_id=target_node_id,
            )
        )

    noisy_gaps = has_quiet_gaps and (estimated_snr_db < 24.0 or noise_floor_db > -48.0)
    noisy_broadband = flatness > 0.04
    if noisy_gaps or noisy_broadband:
        sev = "critical" if (has_quiet_gaps and estimated_snr_db < 14.0) or flatness > 0.05 else "warn"
        score -= 16 if sev == "critical" else 10
        reason = (
            f"Noise floor sits around {noise_floor_db:.1f} dBFS (estimated SNR {estimated_snr_db:.1f} dB). Apply adaptive Wiener denoising."
            if noisy_gaps
            else f"Elevated broadband spectral flatness ({flatness:.3f}) indicates constant background hiss. Apply adaptive Wiener denoising."
        )
        suggestions.append(
            FixSuggestion(
                id="fix-denoise",
                severity=sev,
                title="Suppress broadband background noise",
                reason=reason,
                metric_name="SNR",
                metric_value=f"{estimated_snr_db:.1f} dB",
                recommended_node_type="wiener_denoise",
                recommended_params={"strength": 0.72, "smoothing": 0.6},
                insert_after_node_id=target_node_id,
            )
        )

    if phase_corr < 0.0:
        score -= 15
        suggestions.append(
            FixSuggestion(
                id="fix-phase",
                severity="warn",
                title="Improve mono phase compatibility",
                reason=f"Negative stereo correlation ({phase_corr:.2f}) causes comb filtering when summed to mono.",
                metric_name="Phase Corr",
                metric_value=f"{phase_corr:.2f}",
                recommended_node_type="stereo_width",
                recommended_params={"width": 0.65, "bass_mono_hz": 140.0},
                insert_after_node_id=target_node_id,
            )
        )

    if lufs < -19.0 or lufs > -9.5 or peak_db > -0.3:
        score -= 10
        suggestions.append(
            FixSuggestion(
                id="fix-loudness",
                severity="info",
                title="Normalize loudness to -14 LUFS",
                reason=f"Integrated loudness is {lufs:.1f} LUFS (peak {peak_db:.1f} dBFS). Streaming-ready mastering targets -14 LUFS / -1.0 dBTP.",
                metric_name="Loudness",
                metric_value=f"{lufs:.1f} LUFS",
                recommended_node_type="loudness_norm",
                recommended_params={"target_lufs": -14.0, "ceiling_db": -1.0},
                insert_after_node_id=target_node_id,
            )
        )

    score = int(np.clip(score, 0, 100))
    grade = "A" if score >= 90 else "B" if score >= 78 else "C" if score >= 62 else "D" if score >= 45 else "F"

    return HealthReport(
        duration_sec=round(duration, 3),
        sample_rate=sr,
        channels=2,
        integrated_lufs=round(lufs, 2),
        true_peak_db=round(peak_db, 2),
        rms_db=round(rms_db, 2),
        crest_factor_db=round(crest_db, 2),
        clipping_samples=clipping_samples,
        clipping_ratio_pct=round(clipping_ratio_pct, 4),
        phase_correlation=round(phase_corr, 3),
        noise_floor_db=round(noise_floor_db, 1),
        estimated_snr_db=round(estimated_snr_db, 1),
        spectral_flatness=round(flatness, 4),
        hum_detected_hz=hum_hz,
        hum_peak_db=hum_peak_db,
        click_events=click_events,
        health_score=score,
        grade=grade,
        suggestions=suggestions,
    )


def compute_bleed_xray(
    mix: np.ndarray,
    stems: dict[str, np.ndarray],
    sr: int,
    n_fft: int = 1024,
    hop_length: int = 512,
    max_time_bins: int = 180,
    max_freq_bins: int = 72,
) -> dict:
    """Compute energy-conservation residual ratio and time-frequency stem overlap (bleed) heatmap."""
    mix_s = ensure_stereo(mix)
    stem_names = list(stems.keys())
    if not stem_names:
        return {"error": "No stems supplied", "residual_energy_pct": 0.0, "bleed_score": 0.0}

    sum_stems = np.zeros_like(mix_s, dtype=np.float32)
    stem_mags: dict[str, np.ndarray] = {}
    freqs_ref = None
    target_len = len(mix_s)
    for name, arr in stems.items():
        s = ensure_stereo(arr)
        if len(s) < target_len:
            s = np.pad(s, ((0, target_len - len(s)), (0, 0)), mode="constant")
        elif len(s) > target_len:
            s = s[:target_len]
        sum_stems += s
        mono_s = np.mean(s, axis=1)
        f, _, z = signal.stft(mono_s, fs=sr, nperseg=n_fft, noverlap=n_fft - hop_length)
        freqs_ref = f
        stem_mags[name] = np.abs(z).astype(np.float32)

    residual = mix_s - sum_stems
    mix_energy = float(np.sum(np.square(mix_s, dtype=np.float64)) + 1e-12)
    res_energy = float(np.sum(np.square(residual, dtype=np.float64)))
    residual_pct = round(float(np.clip((res_energy / mix_energy) * 100.0, 0.0, 100.0)), 4)

    # Time-frequency overlap index: normalized geometric overlap of active stems
    # Higher value -> multiple stems share the same time-frequency bin (potential bleed/masking)
    mag_stack = np.stack(list(stem_mags.values()), axis=0)  # (K, F, T)
    total_mag = np.sum(mag_stack, axis=0) + 1e-8
    max_mag = np.max(mag_stack, axis=0)
    # 0 when a single stem dominates bin; approaches 1 when energy splits evenly across stems
    k = max(2, mag_stack.shape[0])
    overlap = np.clip((1.0 - (max_mag / total_mag)) * (k / (k - 1)), 0.0, 1.0)
    # Weight by audibility so silence doesn't light up
    global_max = float(np.max(total_mag)) + 1e-8
    weight = np.clip(np.sqrt(total_mag / global_max) * 1.4, 0.0, 1.0)
    bleed_tf = overlap * weight

    bleed_score = round(float(np.sum(overlap * total_mag) / (np.sum(total_mag) + 1e-8) * 100.0), 1)

    # Pairwise spectral correlation matrix
    pairwise: dict[str, dict[str, float]] = {}
    for a in stem_names:
        pairwise[a] = {}
        va = stem_mags[a].ravel()
        na = float(np.linalg.norm(va) + 1e-12)
        for b in stem_names:
            vb = stem_mags[b].ravel()
            nb = float(np.linalg.norm(vb) + 1e-12)
            pairwise[a][b] = round(float(np.dot(va, vb) / (na * nb)), 3)

    # Log-frequency downsample for browser overlay
    f_min, f_max = 40.0, float(sr / 2.0)
    log_edges = np.geomspace(f_min, f_max, max_freq_bins)
    freq_idx = np.clip(np.searchsorted(freqs_ref, log_edges), 0, len(freqs_ref) - 1)
    log_bleed = bleed_tf[freq_idx, :]
    t_bins = log_bleed.shape[1]
    if t_bins > max_time_bins:
        edges = np.linspace(0, t_bins, max_time_bins + 1, dtype=int)
        ds = np.zeros((max_freq_bins, max_time_bins), dtype=np.float32)
        for i in range(max_time_bins):
            s0, s1 = edges[i], max(edges[i] + 1, edges[i + 1])
            ds[:, i] = np.max(log_bleed[:, s0:s1], axis=1)
        log_bleed = ds

    # Energy share per stem
    energy_share = {}
    for name, arr in stems.items():
        e = float(np.sum(np.square(ensure_stereo(arr), dtype=np.float64)))
        energy_share[name] = round(float((e / mix_energy) * 100.0), 2)

    return {
        "stem_names": stem_names,
        "residual_energy_pct": residual_pct,
        "energy_conserved": residual_pct < 0.05,
        "bleed_score": bleed_score,
        "energy_share_pct": energy_share,
        "pairwise_similarity": pairwise,
        "duration_sec": round(float(len(mix_s) / max(sr, 1)), 4),
        "f_min": f_min,
        "f_max": f_max,
        "freq_bins": int(log_bleed.shape[0]),
        "time_bins": int(log_bleed.shape[1]),
        "matrix": np.round(log_bleed, 3).tolist(),
    }
