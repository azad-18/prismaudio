"""Physics-based & energy-conserving hybrid separation processors (zero-download CPU core)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, signal

from ..audio_io import ensure_stereo, load_audio
from ..models import ParamOption, ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


def _stft_stereo(audio: np.ndarray, sr: int, n_fft: int = 2048, hop: int = 512):
    arr = ensure_stereo(audio)
    _, _, zl = signal.stft(arr[:, 0], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    _, _, zr = signal.stft(arr[:, 1], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    return zl, zr, freqs


def _istft_stereo(zl: np.ndarray, zr: np.ndarray, sr: int, n_fft: int, hop: int, target_len: int) -> np.ndarray:
    _, xl = signal.istft(zl, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    _, xr = signal.istft(zr, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    out = np.stack([xl, xr], axis=-1).astype(np.float32)
    if len(out) >= target_len:
        return out[:target_len]
    pad = np.zeros((target_len - len(out), 2), dtype=np.float32)
    return np.concatenate([out, pad], axis=0)


def _reinjection(mix: np.ndarray, stems: dict[str, np.ndarray], alpha: float) -> dict[str, np.ndarray]:
    """Phase-coherent energy-conserving residual re-injection so stems sum closer to original mix."""
    alpha = float(np.clip(alpha, 0.0, 1.0))
    if alpha <= 0.0 or not stems:
        return stems
    total = np.zeros_like(mix, dtype=np.float32)
    energies: dict[str, np.ndarray] = {}
    energy_sum = np.zeros(mix.shape, dtype=np.float32)
    for k, s in stems.items():
        total += s
        e = np.square(s)
        energies[k] = e
        energy_sum += e
    residual = (mix - total) * alpha
    silent = energy_sum <= 1e-9
    uniform = np.float32(1.0 / max(1, len(stems)))
    denom = np.where(silent, 1.0, energy_sum)
    return {
        k: (s + residual * np.where(silent, uniform, energies[k] / denom)).astype(np.float32)
        for k, s in stems.items()
    }


class MidSideSplitterProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="mid_side_split",
        label="Mid/Side Vocal Focus",
        category="separate",
        description="Isolates center-panned energy (lead vocals, mono core) from stereo side instruments (pads, guitars, reverb) with optional bass keep-in-music.",
        engine_kind="dsp",
        license="MIT",
        color="#a78bfa",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[
            PortSpec(name="center", label="Center / Vocal Focus", type="audio"),
            PortSpec(name="sides", label="Sides / Backing", type="audio"),
            PortSpec(name="stems", label="Stems Bundle", type="stems"),
        ],
        params=[
            ParamSpec(name="focus", label="Center Focus", type="number", default=1.6, min=0.5, max=4.0, step=0.1),
            ParamSpec(name="vocal_low_hz", label="Low Cutoff", type="number", default=180.0, min=40.0, max=600.0, step=10.0, unit="Hz"),
            ParamSpec(name="vocal_high_hz", label="High Cutoff", type="number", default=10000.0, min=2000.0, max=18000.0, step=250.0, unit="Hz"),
            ParamSpec(name="residual_reinjection", label="Residual Re-Injection", type="number", default=0.0, min=0.0, max=1.0, step=0.05),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512
        zl, zr, freqs = _stft_stereo(audio, sr, n_fft, hop)

        mid = 0.5 * (zl + zr)
        side = 0.5 * (zl - zr)
        mag_m = np.abs(mid)
        mag_s = np.abs(side)
        focus = float(params["focus"])

        # Smooth soft mask favoring dead-center coherent energy
        ratio = np.power(mag_m, focus) / (np.power(mag_m, focus) + np.power(mag_s * 1.4, focus) + 1e-10)
        # Optional vocal band weighting so sub-bass stays in backing track if desired
        lo = float(params["vocal_low_hz"])
        hi = float(params["vocal_high_hz"])
        band_w = np.ones_like(freqs, dtype=np.float32)
        below = freqs < lo
        if np.any(below):
            band_w[below] = np.clip((freqs[below] / max(lo, 1.0)) ** 2, 0.0, 1.0)
        above = freqs > hi
        if np.any(above):
            span = max(sr / 2.0 - hi, 500.0)
            band_w[above] = np.clip(1.0 - (freqs[above] - hi) / span, 0.0, 1.0)

        mask_c = (ratio * band_w[:, None]).astype(np.float32)
        # Energy-conserving complementary mask so center + sides == original exactly at alpha=0
        center = _istft_stereo(zl * mask_c, zr * mask_c, sr, n_fft, hop, len(audio))
        sides = audio - center

        stems = _reinjection(audio, {"vocals": center, "instrumental": sides}, float(params["residual_reinjection"]))
        c_art = ctx.write_audio(stems["vocals"], sr, label="center_vocal")
        s_art = ctx.write_audio(stems["instrumental"], sr, label="sides_backing")
        return {
            "center": c_art,
            "sides": s_art,
            "stems": {"kind": "stems", "items": {"vocals": c_art.model_dump(), "instrumental": s_art.model_dump()}},
        }


class SpectralPanSplitterProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="spectral_pan_split",
        label="Azimuth Pan Extractor",
        category="separate",
        description="Extracts audio panned to a specific stereo angle (left, center, or right) and returns its exact complement.",
        engine_kind="dsp",
        license="MIT",
        color="#a78bfa",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[
            PortSpec(name="target", label="Extracted Pan", type="audio"),
            PortSpec(name="complement", label="Residual Mix", type="audio"),
        ],
        params=[
            ParamSpec(name="pan_target", label="Target Pan", type="number", default=0.0, min=-1.0, max=1.0, step=0.05, description="-1 Left, 0 Center, +1 Right"),
            ParamSpec(name="pan_width", label="Angular Width", type="number", default=0.35, min=0.08, max=1.0, step=0.02),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512
        zl, zr, _ = _stft_stereo(audio, sr, n_fft, hop)
        ml, mr = np.abs(zl), np.abs(zr)
        # Pan estimate in [-1, 1]
        pan = (mr - ml) / (mr + ml + 1e-8)
        target = float(params["pan_target"])
        width = max(0.05, float(params["pan_width"]))
        mask = np.exp(-0.5 * ((pan - target) / width) ** 2).astype(np.float32)

        ext = _istft_stereo(zl * mask, zr * mask, sr, n_fft, hop, len(audio))
        comp = audio - ext
        return {
            "target": ctx.write_audio(ext, sr, label="pan_target"),
            "complement": ctx.write_audio(comp, sr, label="pan_residual"),
        }


class HPSSSplitterProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="hpss_split",
        label="Harmonic / Drum Split (HPSS)",
        category="separate",
        description="Separates sustained tonal instruments/vocals (Harmonic) from drums/transients (Percussive) and diffuse texture (Residual).",
        engine_kind="dsp",
        license="MIT",
        color="#a78bfa",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[
            PortSpec(name="harmonic", label="Harmonic / Tonal", type="audio"),
            PortSpec(name="percussive", label="Percussive / Drums", type="audio"),
            PortSpec(name="residual", label="Residual / Texture", type="audio"),
            PortSpec(name="stems", label="Stems Bundle", type="stems"),
        ],
        params=[
            ParamSpec(name="kernel_time", label="Harmonic Kernel", type="integer", default=21, min=7, max=51, step=2),
            ParamSpec(name="kernel_freq", label="Percussive Kernel", type="integer", default=21, min=7, max=51, step=2),
            ParamSpec(name="power", label="Mask Sharpness", type="number", default=2.0, min=1.0, max=4.0, step=0.2),
            ParamSpec(name="margin", label="Residual Margin", type="number", default=1.4, min=1.0, max=4.0, step=0.1),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512
        zl, zr, _ = _stft_stereo(audio, sr, n_fft, hop)
        mag = 0.5 * (np.abs(zl) + np.abs(zr))
        kt = int(params["kernel_time"]) | 1
        kf = int(params["kernel_freq"]) | 1
        power = float(params["power"])
        margin = float(params["margin"])

        h_filt = ndimage.median_filter(mag, size=(1, kt))
        p_filt = ndimage.median_filter(mag, size=(kf, 1))

        hp = np.power(h_filt, power)
        pp = np.power(p_filt, power)
        # Soft margin masks for harmonic, percussive, and leftover residual texture
        h_mask = hp / (hp + np.power(p_filt * margin, power) + 1e-10)
        p_mask = pp / (pp + np.power(h_filt * margin, power) + 1e-10)
        sum_mask = h_mask + p_mask
        over = sum_mask > 1.0
        if np.any(over):
            h_mask[over] /= sum_mask[over]
            p_mask[over] /= sum_mask[over]
        r_mask = np.clip(1.0 - h_mask - p_mask, 0.0, 1.0)

        harmonic = _istft_stereo(zl * h_mask, zr * h_mask, sr, n_fft, hop, len(audio))
        percussive = _istft_stereo(zl * p_mask, zr * p_mask, sr, n_fft, hop, len(audio))
        residual = _istft_stereo(zl * r_mask, zr * r_mask, sr, n_fft, hop, len(audio))

        h_art = ctx.write_audio(harmonic, sr, label="harmonic")
        p_art = ctx.write_audio(percussive, sr, label="percussive")
        r_art = ctx.write_audio(residual, sr, label="texture")
        return {
            "harmonic": h_art,
            "percussive": p_art,
            "residual": r_art,
            "stems": {
                "kind": "stems",
                "items": {
                    "harmonic": h_art.model_dump(),
                    "percussive": p_art.model_dump(),
                    "texture": r_art.model_dump(),
                },
            },
        }


class BandCrossoverProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="band_crossover",
        label="4-Band Crossover Split",
        category="separate",
        description="Zero-phase frequency crossover splitting audio into Sub/Bass, Low-Mid, Presence (Vocals), and Air bands with exact sum conservation.",
        engine_kind="dsp",
        license="MIT",
        color="#a78bfa",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[
            PortSpec(name="bass", label="Sub / Bass", type="audio"),
            PortSpec(name="low_mid", label="Low-Mid", type="audio"),
            PortSpec(name="presence", label="Vocal Presence", type="audio"),
            PortSpec(name="air", label="Air / Highs", type="audio"),
            PortSpec(name="stems", label="Stems Bundle", type="stems"),
        ],
        params=[
            ParamSpec(name="f_bass", label="Bass Split", type="number", default=220.0, min=80.0, max=400.0, step=10.0, unit="Hz"),
            ParamSpec(name="f_mid", label="Low-Mid Split", type="number", default=1200.0, min=500.0, max=2500.0, step=50.0, unit="Hz"),
            ParamSpec(name="f_high", label="Presence Split", type="number", default=5000.0, min=2800.0, max=10000.0, step=100.0, unit="Hz"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        nyq = sr / 2.0
        fb = min(float(params["f_bass"]), nyq * 0.8)
        fm = min(max(float(params["f_mid"]), fb + 50.0), nyq * 0.85)
        fh = min(max(float(params["f_high"]), fm + 100.0), nyq * 0.92)

        def lp(x: np.ndarray, freq: float) -> np.ndarray:
            sos = signal.butter(4, freq, btype="lowpass", fs=sr, output="sos")
            return signal.sosfiltfilt(sos, x, axis=0).astype(np.float32)

        low_b = lp(audio, fb)
        low_m = lp(audio, fm)
        low_h = lp(audio, fh)

        bass = low_b
        low_mid = low_m - low_b
        presence = low_h - low_m
        air = audio - low_h  # guarantees exact sample-accurate sum!

        b_art = ctx.write_audio(bass, sr, label="bass")
        lm_art = ctx.write_audio(low_mid, sr, label="low_mid")
        pr_art = ctx.write_audio(presence, sr, label="presence")
        ar_art = ctx.write_audio(air, sr, label="air")
        return {
            "bass": b_art,
            "low_mid": lm_art,
            "presence": pr_art,
            "air": ar_art,
            "stems": {
                "kind": "stems",
                "items": {
                    "bass": b_art.model_dump(),
                    "low_mid": lm_art.model_dump(),
                    "presence": pr_art.model_dump(),
                    "air": ar_art.model_dump(),
                },
            },
        }


class CascadePeelSeparatorProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="cascade_peel",
        label="Cascade Peel 4-Stem Engine",
        category="separate",
        description="PrismAudio's flagship physics-based cascade separator: peels Percussive Drums -> Bass -> Center Vocals -> Wide Instruments with energy-conserving residual verification.",
        engine_kind="dsp",
        license="MIT",
        color="#8b5cf6",
        inputs=[PortSpec(name="audio", label="Mix", type="audio")],
        outputs=[
            PortSpec(name="vocals", label="Vocals", type="audio"),
            PortSpec(name="drums", label="Drums", type="audio"),
            PortSpec(name="bass", label="Bass", type="audio"),
            PortSpec(name="other", label="Music / Other", type="audio"),
            PortSpec(name="residual", label="Residual", type="audio"),
            PortSpec(name="stems", label="4-Stem Bundle", type="stems"),
        ],
        params=[
            ParamSpec(name="drum_sharpness", label="Drum Isolation", type="number", default=2.2, min=1.0, max=4.0, step=0.1),
            ParamSpec(name="vocal_focus", label="Vocal Center Focus", type="number", default=2.0, min=0.8, max=4.5, step=0.1),
            ParamSpec(name="bass_cutoff_hz", label="Bass Crossover", type="number", default=235.0, min=100.0, max=350.0, step=5.0, unit="Hz"),
            ParamSpec(
                name="mode",
                label="Energy Mode",
                type="select",
                default="exact",
                options=[
                    ParamOption(label="Exact Conservation (Zero Loss)", value="exact"),
                    ParamOption(label="Strict Isolation (Allow Residual)", value="strict"),
                ],
            ),
            ParamSpec(name="residual_reinjection", label="Residual Re-Injection", type="number", default=0.0, min=0.0, max=1.0, step=0.05),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512

        # Stage 1: Peel percussive drums via HPSS
        zl, zr, _freqs = _stft_stereo(audio, sr, n_fft, hop)
        mag = 0.5 * (np.abs(zl) + np.abs(zr))
        power = float(params["drum_sharpness"])
        h_filt = ndimage.median_filter(mag, size=(1, 21))
        p_filt = ndimage.median_filter(mag, size=(19, 1))
        margin = 1.0 if params["mode"] == "exact" else 1.5
        p_mask = np.power(p_filt, power) / (np.power(p_filt, power) + np.power(h_filt * margin, power) + 1e-10)
        # Keep kick sub-lows modestly controlled while preserving hats & snares
        drums = _istft_stereo(zl * p_mask, zr * p_mask, sr, n_fft, hop, len(audio))
        rem1 = audio - drums

        # Stage 2: Peel bass below crossover from tonal remainder
        fb = min(float(params["bass_cutoff_hz"]), sr * 0.4)
        sos_lp = signal.butter(4, fb, btype="lowpass", fs=sr, output="sos")
        bass = signal.sosfiltfilt(sos_lp, rem1, axis=0).astype(np.float32)
        rem2 = rem1 - bass

        # Stage 3: Peel center-focused vocal melody from stereo upper remainder
        zl2, zr2, f2 = _stft_stereo(rem2, sr, n_fft, hop)
        mid2 = 0.5 * (zl2 + zr2)
        side2 = 0.5 * (zl2 - zr2)
        mm, ms = np.abs(mid2), np.abs(side2)
        focus = float(params["vocal_focus"])
        v_ratio = np.power(mm, focus) / (np.power(mm, focus) + np.power(ms * 1.6, focus) + 1e-10)
        # Natural singing formant emphasis (240 Hz -> 5.5 kHz)
        bw = np.ones_like(f2, dtype=np.float32)
        bw[f2 < 240.0] = np.clip((f2[f2 < 240.0] / 240.0) ** 2, 0.0, 1.0)
        bw[f2 > 5500.0] = np.clip(1.0 - (f2[f2 > 5500.0] - 5500.0) / 5500.0, 0.15, 1.0)
        v_mask = (v_ratio * bw[:, None]).astype(np.float32)
        if params["mode"] == "strict":
            v_mask = np.clip((v_mask - 0.18) / 0.82, 0.0, 1.0)
        vocals = _istft_stereo(zl2 * v_mask, zr2 * v_mask, sr, n_fft, hop, len(audio))
        other = rem2 - vocals

        stems = {"vocals": vocals, "drums": drums, "bass": bass, "other": other}
        alpha = float(params["residual_reinjection"])
        stems = _reinjection(audio, stems, alpha)

        residual = audio - (stems["vocals"] + stems["drums"] + stems["bass"] + stems["other"])

        v_art = ctx.write_audio(stems["vocals"], sr, label="vocals")
        d_art = ctx.write_audio(stems["drums"], sr, label="drums")
        b_art = ctx.write_audio(stems["bass"], sr, label="bass")
        o_art = ctx.write_audio(stems["other"], sr, label="other")
        r_art = ctx.write_audio(residual, sr, label="residual")
        return {
            "vocals": v_art,
            "drums": d_art,
            "bass": b_art,
            "other": o_art,
            "residual": r_art,
            "stems": {
                "kind": "stems",
                "items": {
                    "vocals": v_art.model_dump(),
                    "drums": d_art.model_dump(),
                    "bass": b_art.model_dump(),
                    "other": o_art.model_dump(),
                },
            },
        }


def register() -> None:
    registry.register(MidSideSplitterProcessor())
    registry.register(SpectralPanSplitterProcessor())
    registry.register(HPSSSplitterProcessor())
    registry.register(BandCrossoverProcessor())
    registry.register(CascadePeelSeparatorProcessor())
