"""Built-in synthetic multi-stem studio mix generator for instant demos and quantitative testing."""

from __future__ import annotations

import numpy as np
from scipy import signal


def _formant_vocal_note(t: np.ndarray, freq: float, vibrato_hz: float = 5.2) -> np.ndarray:
    """Synthesize a rich vocal-like harmonic tone filtered through vowel formants."""
    vib = 1.0 + 0.008 * np.sin(2.0 * np.pi * vibrato_hz * t)
    phase = 2.0 * np.pi * np.cumsum(freq * vib) / max(len(t) / max(t[-1] - t[0], 1e-6), 1.0)
    raw = np.zeros_like(t, dtype=np.float64)
    for k in range(1, 9):
        raw += (1.0 / (k**0.85)) * np.sin(k * phase)
    # Soft vowel-ish resonant emphasis around ~650 Hz and ~1150 Hz
    return raw / (np.max(np.abs(raw)) + 1e-8)


def generate_synthetic_stems(
    duration_sec: float = 8.0,
    sr: int = 44100,
    bpm: float = 120.0,
    seed: int = 42,
) -> dict[str, np.ndarray]:
    """Generate clean stereo ground-truth stems: vocals, drums, bass, pad."""
    rng = np.random.default_rng(seed)
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float64) / sr
    beat_sec = 60.0 / bpm

    # 1. Center-panned harmonic vocal melody (A minor pentatonic phrase)
    vocal_mono = np.zeros(n, dtype=np.float64)
    melody = [
        (0.0, 0.9, 440.0),
        (1.0, 0.85, 523.25),
        (2.0, 0.8, 587.33),
        (3.0, 0.95, 659.25),
        (4.0, 0.85, 587.33),
        (5.0, 0.8, 523.25),
        (6.0, 0.9, 493.88),
        (7.0, 0.95, 440.0),
    ]
    for start_b, dur_b, freq in melody:
        i0 = int(start_b * beat_sec * 2.0 * sr)
        i1 = min(n, int((start_b * 2.0 + dur_b * 1.8) * beat_sec * sr))
        if i0 >= n or i1 <= i0:
            continue
        seg_t = t[i0:i1] - t[i0]
        env = np.sin(np.pi * np.linspace(0, 1, i1 - i0)) ** 0.35
        note = _formant_vocal_note(seg_t, freq)
        vocal_mono[i0:i1] += 0.38 * env * note

    # Bandpass vocal to natural singing region for realism
    sos_vox = signal.butter(4, [260.0, 3600.0], btype="bandpass", fs=sr, output="sos")
    vocal_mono = signal.sosfiltfilt(sos_vox, vocal_mono)
    vocals = np.stack([vocal_mono, vocal_mono], axis=-1).astype(np.float32)

    # 2. Wide stereo chord pad / guitar texture (harder panned left/right)
    pad_l = np.zeros(n, dtype=np.float64)
    pad_r = np.zeros(n, dtype=np.float64)
    chords = [
        (220.0, 261.63, 329.63),  # Am
        (174.61, 220.0, 261.63),  # F
        (196.0, 246.94, 293.66),  # G
        (220.0, 261.63, 329.63),  # Am
    ]
    chord_len = max(1, n // len(chords))
    for ci, triad in enumerate(chords):
        i0 = ci * chord_len
        i1 = n if ci == len(chords) - 1 else min(n, (ci + 1) * chord_len)
        seg = t[i0:i1] - t[i0]
        env = np.minimum(1.0, seg / 0.08) * np.minimum(1.0, (seg[-1] - seg) / 0.12)
        for fi, f in enumerate(triad):
            detune = 1.004 if fi % 2 == 0 else 0.996
            wave_l = 0.10 * np.sin(2.0 * np.pi * f * seg) + 0.05 * np.sin(2.0 * np.pi * 2.0 * f * seg)
            wave_r = -0.10 * np.sin(2.0 * np.pi * f * detune * seg + 0.8) + 0.05 * np.cos(2.0 * np.pi * 2.0 * f * detune * seg)
            pad_l[i0:i1] += env * wave_l
            pad_r[i0:i1] += env * wave_r
    pad = np.stack([pad_l, pad_r], axis=-1).astype(np.float32)

    # 3. Bass groove (center sub/low-mid)
    bass_mono = np.zeros(n, dtype=np.float64)
    bass_notes = [110.0, 110.0, 87.31, 87.31, 98.0, 98.0, 110.0, 110.0]
    step = int(beat_sec * 2.0 * sr)
    for bi, f in enumerate(bass_notes):
        i0 = bi * step
        i1 = min(n, i0 + int(step * 0.9))
        if i0 >= n or i1 <= i0:
            break
        seg = t[i0:i1] - t[i0]
        env = np.exp(-2.8 * seg) * np.minimum(1.0, seg / 0.01)
        bass_mono[i0:i1] += 0.28 * env * (np.sin(2.0 * np.pi * f * seg) + 0.25 * np.sin(4.0 * np.pi * f * seg))
    sos_bass = signal.butter(4, 240.0, btype="lowpass", fs=sr, output="sos")
    bass_mono = signal.sosfiltfilt(sos_bass, bass_mono)
    bass = np.stack([bass_mono, bass_mono], axis=-1).astype(np.float32)

    # 4. Percussive drums (kick, snare, hi-hat with slight stereo width on hats)
    drums_l = np.zeros(n, dtype=np.float64)
    drums_r = np.zeros(n, dtype=np.float64)
    total_beats = int(duration_sec / beat_sec)
    for b in range(total_beats):
        pos = int(b * beat_sec * sr)
        # Kick on even beats
        if b % 2 == 0 and pos < n:
            kl = min(int(0.18 * sr), n - pos)
            kt = np.arange(kl, dtype=np.float64) / sr
            freq_env = 140.0 * np.exp(-26.0 * kt) + 52.0
            kick = 0.42 * np.exp(-16.0 * kt) * np.sin(2.0 * np.pi * np.cumsum(freq_env) / sr)
            drums_l[pos : pos + kl] += kick
            drums_r[pos : pos + kl] += kick
        # Snare on odd beats
        if b % 2 == 1 and pos < n:
            sl = min(int(0.14 * sr), n - pos)
            st = np.arange(sl, dtype=np.float64) / sr
            noise = rng.normal(0, 1, sl)
            sos_sn = signal.butter(2, [900.0, 5500.0], btype="bandpass", fs=sr, output="sos")
            sn = 0.26 * np.exp(-22.0 * st) * signal.sosfilt(sos_sn, noise)
            drums_l[pos : pos + sl] += sn * 0.95
            drums_r[pos : pos + sl] += sn * 1.05
        # Hi-hat eighths
        for half in (0.0, 0.5):
            hp = int((b + half) * beat_sec * sr)
            if hp < n:
                hl = min(int(0.045 * sr), n - hp)
                ht = np.arange(hl, dtype=np.float64) / sr
                hat = 0.14 * np.exp(-65.0 * ht) * rng.normal(0, 1, hl)
                sos_hh = signal.butter(2, 6200.0, btype="highpass", fs=sr, output="sos")
                hat_f = signal.sosfilt(sos_hh, hat)
                drums_l[hp : hp + hl] += hat_f * (1.2 if half else 0.7)
                drums_r[hp : hp + hl] += hat_f * (0.7 if half else 1.2)
    drums = np.stack([drums_l, drums_r], axis=-1).astype(np.float32)

    return {"vocals": vocals, "pad": pad, "bass": bass, "drums": drums}


def generate_demo_mix(
    preset: str = "degraded_studio",
    duration_sec: float = 8.0,
    sr: int = 44100,
    seed: int = 42,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Create a realistic stereo mix; 'degraded_studio' adds hum, hiss, clicks, mild clipping & quiet level."""
    rng = np.random.default_rng(seed)
    stems = generate_synthetic_stems(duration_sec=duration_sec, sr=sr, seed=seed)
    mix = stems["vocals"] + stems["pad"] + stems["bass"] + stems["drums"]
    # Normalize clean base comfortably
    peak = float(np.max(np.abs(mix))) + 1e-8
    mix = (mix / peak * 0.68).astype(np.float32)

    if preset == "clean_studio":
        return mix, stems

    n = len(mix)
    t = np.arange(n, dtype=np.float64) / sr

    if preset in ("degraded_studio", "noisy_podcast"):
        # Add 60 Hz mains hum + 120 Hz & 180 Hz harmonics
        hum = (
            0.032 * np.sin(2.0 * np.pi * 60.0 * t)
            + 0.014 * np.sin(2.0 * np.pi * 120.0 * t)
            + 0.008 * np.sin(2.0 * np.pi * 180.0 * t)
        ).astype(np.float32)
        mix = mix + hum[:, None]

        # Add broadband hiss
        hiss = rng.normal(0.0, 0.016, mix.shape).astype(np.float32)
        mix = mix + hiss

        # Add a few vinyl-style impulse clicks
        for click_pos in np.linspace(int(0.6 * sr), int(max(1.2, duration_sec - 0.5) * sr), 6, dtype=int):
            mix[click_pos] += 0.65
            if click_pos + 1 < n:
                mix[click_pos + 1] -= 0.45

        if preset == "degraded_studio":
            # Mild intentional digital clipping on loud transients + lower overall level
            mix = np.clip(mix * 1.42, -0.99, 0.99) * 0.52
        else:
            # Quiet vocal-heavy podcast style
            mix = stems["vocals"] * 0.42 + hum[:, None] * 1.2 + hiss * 1.3

    return mix.astype(np.float32), stems
