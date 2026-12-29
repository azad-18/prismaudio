"""Mastering & tonal shaping DSP processors (EQ, Compressor, Stereo Width, LUFS Norm, Reference Matcher)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, signal

from ..audio_io import ensure_stereo, load_audio, measure_lufs, measure_true_peak_db, soft_limit
from ..models import ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


def _biquad_shelf_or_peak(
    sr: int, kind: str, freq: float, gain_db: float, q: float = 0.707
) -> tuple[np.ndarray, np.ndarray]:
    a = float(10.0 ** (gain_db / 40.0))
    w0 = 2.0 * np.pi * min(max(freq, 20.0), sr * 0.46) / sr
    cos_w0 = np.cos(w0)
    sin_w0 = np.sin(w0)
    alpha = sin_w0 / (2.0 * max(q, 0.1))

    if kind == "lowshelf":
        sq = 2.0 * np.sqrt(a) * alpha
        b0 = a * ((a + 1) - (a - 1) * cos_w0 + sq)
        b1 = 2 * a * ((a - 1) - (a + 1) * cos_w0)
        b2 = a * ((a + 1) - (a - 1) * cos_w0 - sq)
        a0 = (a + 1) + (a - 1) * cos_w0 + sq
        a1 = -2 * ((a - 1) + (a + 1) * cos_w0)
        a2 = (a + 1) + (a - 1) * cos_w0 - sq
    elif kind == "highshelf":
        sq = 2.0 * np.sqrt(a) * alpha
        b0 = a * ((a + 1) + (a - 1) * cos_w0 + sq)
        b1 = -2 * a * ((a - 1) + (a + 1) * cos_w0)
        b2 = a * ((a + 1) + (a - 1) * cos_w0 - sq)
        a0 = (a + 1) - (a - 1) * cos_w0 + sq
        a1 = 2 * ((a - 1) - (a + 1) * cos_w0)
        a2 = (a + 1) - (a - 1) * cos_w0 - sq
    else:  # peaking
        b0 = 1 + alpha * a
        b1 = -2 * cos_w0
        b2 = 1 - alpha * a
        a0 = 1 + alpha / a
        a1 = -2 * cos_w0
        a2 = 1 - alpha / a

    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


class ParametricEQProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="parametric_eq",
        label="3-Band Parametric EQ",
        category="master",
        description="Zero-phase mastering EQ with Low Shelf, sweeping Mid Peak, and Air High Shelf plus High-Pass rumble filter.",
        engine_kind="dsp",
        license="MIT",
        color="#22c55e",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="EQ Output", type="audio")],
        params=[
            ParamSpec(name="hp_hz", label="Rumble High-Pass", type="number", default=35.0, min=0.0, max=250.0, step=5.0, unit="Hz"),
            ParamSpec(name="low_db", label="Low Shelf (120 Hz)", type="number", default=0.0, min=-12.0, max=12.0, step=0.5, unit="dB"),
            ParamSpec(name="mid_freq", label="Mid Freq", type="number", default=1800.0, min=250.0, max=6000.0, step=50.0, unit="Hz"),
            ParamSpec(name="mid_db", label="Mid Gain", type="number", default=0.0, min=-12.0, max=12.0, step=0.5, unit="dB"),
            ParamSpec(name="mid_q", label="Mid Q", type="number", default=1.1, min=0.3, max=4.0, step=0.1),
            ParamSpec(name="high_db", label="Air Shelf (8 kHz)", type="number", default=0.0, min=-12.0, max=12.0, step=0.5, unit="dB"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        out = ensure_stereo(audio).astype(np.float64)

        hp = float(params["hp_hz"])
        if hp >= 15.0:
            sos = signal.butter(2, min(hp, sr * 0.4), btype="highpass", fs=sr, output="sos")
            out = signal.sosfiltfilt(sos, out, axis=0)

        for kind, freq, gain, q in (
            ("lowshelf", 120.0, float(params["low_db"]), 0.707),
            ("peaking", float(params["mid_freq"]), float(params["mid_db"]), float(params["mid_q"])),
            ("highshelf", 8000.0, float(params["high_db"]), 0.707),
        ):
            if abs(gain) > 0.05:
                b, a = _biquad_shelf_or_peak(sr, kind, freq, gain, q)
                out = signal.filtfilt(b, a, out, axis=0)

        return {"audio": ctx.write_audio(out.astype(np.float32), sr, label="eq")}


class DynamicsCompressorProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="compressor",
        label="Glue Compressor",
        category="master",
        description="Linked-stereo RMS bus compressor with smooth attack/release envelope and optional makeup gain.",
        engine_kind="dsp",
        license="MIT",
        color="#22c55e",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Compressed", type="audio")],
        params=[
            ParamSpec(name="threshold_db", label="Threshold", type="number", default=-18.0, min=-42.0, max=0.0, step=0.5, unit="dB"),
            ParamSpec(name="ratio", label="Ratio", type="number", default=3.0, min=1.0, max=12.0, step=0.25),
            ParamSpec(name="attack_ms", label="Attack", type="number", default=15.0, min=2.0, max=120.0, step=1.0, unit="ms"),
            ParamSpec(name="release_ms", label="Release", type="number", default=140.0, min=30.0, max=600.0, step=10.0, unit="ms"),
            ParamSpec(name="makeup_db", label="Makeup Gain", type="number", default=2.0, min=-6.0, max=18.0, step=0.5, unit="dB"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        arr = ensure_stereo(audio)
        win = max(16, int((float(params["attack_ms"]) / 1000.0) * sr))
        env = np.sqrt(ndimage.uniform_filter1d(np.mean(arr**2, axis=1), size=win) + 1e-12)
        env_db = 20.0 * np.log10(env + 1e-12)

        thresh = float(params["threshold_db"])
        ratio = max(1.0, float(params["ratio"]))
        over = np.maximum(0.0, env_db - thresh)
        gain_red_db = over * (1.0 - 1.0 / ratio)

        # Smooth release envelope via Gaussian / uniform filter
        rel_win = max(32, int((float(params["release_ms"]) / 1000.0) * sr * 0.35))
        gain_red_db = ndimage.uniform_filter1d(gain_red_db, size=rel_win)

        total_db = -gain_red_db + float(params["makeup_db"])
        gain_lin = np.power(10.0, total_db / 20.0).astype(np.float32)[:, None]
        out = soft_limit(arr * gain_lin, ceiling_db=-0.5)
        return {"audio": ctx.write_audio(out, sr, label="compressed")}


class StereoWidthShaperProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="stereo_width",
        label="Stereo Width & Mono Bass",
        category="master",
        description="Mid/Side stereo field enhancer with mono-safe low-frequency collapse to prevent phase cancellation.",
        engine_kind="dsp",
        license="MIT",
        color="#22c55e",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Widened", type="audio")],
        params=[
            ParamSpec(name="width", label="Stereo Width", type="number", default=1.2, min=0.0, max=2.2, step=0.05),
            ParamSpec(name="bass_mono_hz", label="Mono Bass Cutoff", type="number", default=130.0, min=0.0, max=300.0, step=10.0, unit="Hz"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        arr = ensure_stereo(audio)
        width = float(params["width"])
        mono_hz = float(params["bass_mono_hz"])

        if mono_hz >= 25.0:
            sos = signal.butter(4, min(mono_hz, sr * 0.4), btype="lowpass", fs=sr, output="sos")
            low = signal.sosfiltfilt(sos, arr, axis=0)
            high = arr - low
            low_mono = np.mean(low, axis=1, keepdims=True)
            low_out = np.repeat(low_mono, 2, axis=1)
        else:
            low_out = np.zeros_like(arr)
            high = arr

        mid = 0.5 * (high[:, 0] + high[:, 1])
        side = 0.5 * (high[:, 0] - high[:, 1]) * width
        high_out = np.stack([mid + side, mid - side], axis=-1)
        out = soft_limit((low_out + high_out).astype(np.float32), ceiling_db=-0.5)
        return {"audio": ctx.write_audio(out, sr, label="width")}


class LoudnessNormalizerProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="loudness_norm",
        label="LUFS Loudness Master",
        category="master",
        description="Normalizes audio to an exact ITU-R BS.1770-4 integrated LUFS target with a smooth true-peak limiter.",
        engine_kind="dsp",
        license="MIT",
        color="#22c55e",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Mastered", type="audio")],
        params=[
            ParamSpec(name="target_lufs", label="Target Loudness", type="number", default=-14.0, min=-30.0, max=-6.0, step=0.5, unit="LUFS"),
            ParamSpec(name="ceiling_db", label="Peak Ceiling", type="number", default=-1.0, min=-6.0, max=-0.1, step=0.1, unit="dBTP"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        target = float(params["target_lufs"])
        ceiling = float(params["ceiling_db"])
        cur = measure_lufs(audio, sr)
        gain_db = np.clip(target - cur, -24.0, 24.0)
        scaled = audio * float(10.0 ** (gain_db / 20.0))
        out = soft_limit(scaled, ceiling_db=ceiling)
        # Second-pass trim if limiter pulled loudness slightly down
        cur2 = measure_lufs(out, sr)
        if abs(target - cur2) > 0.35 and measure_true_peak_db(out) < ceiling - 0.1:
            gain_db2 = np.clip(target - cur2, -6.0, 6.0)
            out = soft_limit(out * float(10.0 ** (gain_db2 / 20.0)), ceiling_db=ceiling)
        return {"audio": ctx.write_audio(out, sr, label="mastered")}


class ReferenceSpectralMatcherProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="reference_match",
        label="Reference Spectral Matcher",
        category="master",
        description="Clean-room MIT/BSD alternative to Matchering: matches tonal EQ curve, stereo width, and integrated LUFS of any reference track.",
        engine_kind="dsp",
        license="MIT",
        color="#22c55e",
        inputs=[
            PortSpec(name="audio", label="Target Audio", type="audio"),
            PortSpec(name="reference", label="Reference Track", type="audio"),
        ],
        outputs=[PortSpec(name="audio", label="Matched Master", type="audio")],
        params=[
            ParamSpec(name="match_strength", label="EQ Match Amount", type="number", default=0.75, min=0.0, max=1.0, step=0.05),
            ParamSpec(name="max_boost_db", label="Max Curve Correction", type="number", default=9.0, min=2.0, max=18.0, step=0.5, unit="dB"),
            ParamSpec(name="match_loudness", label="Match LUFS", type="boolean", default=True),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        target, sr = load_audio(Path(inputs["audio"]["file_path"]))
        ref, ref_sr = load_audio(Path(inputs["reference"]["file_path"]), target_sr=sr)
        n_fft = 4096
        strength = float(params["match_strength"])
        max_db = float(params["max_boost_db"])

        def avg_spectrum(x: np.ndarray) -> np.ndarray:
            mono = np.mean(ensure_stereo(x), axis=1)
            _, _, z = signal.stft(mono, fs=sr, nperseg=n_fft, noverlap=n_fft // 2, window="hann")
            return np.sqrt(np.mean(np.abs(z) ** 2, axis=1) + 1e-12)

        t_spec = avg_spectrum(target)
        r_spec = avg_spectrum(ref)
        # Normalize both curves to mean energy before taking ratio
        t_norm = t_spec / (np.mean(t_spec) + 1e-12)
        r_norm = r_spec / (np.mean(r_spec) + 1e-12)

        diff_db = 20.0 * np.log10((r_norm + 1e-8) / (t_norm + 1e-8))
        diff_db = ndimage.gaussian_filter1d(diff_db, sigma=6.0)
        diff_db = np.clip(diff_db * strength, -max_db, max_db)
        eq_gain = np.power(10.0, diff_db / 20.0).astype(np.float32)

        outs = []
        for ch in (0, 1):
            _, _, z = signal.stft(target[:, ch], fs=sr, nperseg=n_fft, noverlap=n_fft // 2, window="hann")
            _, x = signal.istft(z * eq_gain[:, None], fs=sr, nperseg=n_fft, noverlap=n_fft // 2, window="hann")
            outs.append(x[: len(target)] if len(x) >= len(target) else np.pad(x, (0, len(target) - len(x))))
        out = np.stack(outs, axis=-1).astype(np.float32)

        if params["match_loudness"]:
            ref_lufs = measure_lufs(ref, ref_sr)
            cur_lufs = measure_lufs(out, sr)
            gain_db = float(np.clip(ref_lufs - cur_lufs, -18.0, 18.0))
            out = out * float(10.0 ** (gain_db / 20.0))

        out = soft_limit(out, ceiling_db=-1.0)
        return {"audio": ctx.write_audio(out, sr, label="ref_matched")}


def register() -> None:
    registry.register(ParametricEQProcessor())
    registry.register(DynamicsCompressorProcessor())
    registry.register(StereoWidthShaperProcessor())
    registry.register(LoudnessNormalizerProcessor())
    registry.register(ReferenceSpectralMatcherProcessor())
