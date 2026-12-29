"""Audio enhancement & restoration DSP processors (denoise, de-hum, de-clip, de-click, de-reverb, de-ess)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, signal

from ..audio_io import ensure_stereo, load_audio
from ..models import ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


class WienerDenoiserProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="wiener_denoise",
        label="Adaptive Wiener Denoiser",
        category="enhance",
        description="Estimates the quiet-frame noise profile per frequency bin and applies smoothed Wiener suppression without harsh musical-noise artifacts.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Denoised", type="audio")],
        params=[
            ParamSpec(name="strength", label="Reduction Strength", type="number", default=0.72, min=0.1, max=1.0, step=0.02),
            ParamSpec(name="smoothing", label="Artifact Smoothing", type="number", default=0.6, min=0.0, max=1.0, step=0.05),
            ParamSpec(name="floor_db", label="Residual Floor", type="number", default=-24.0, min=-42.0, max=-6.0, step=1.0, unit="dB"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512
        strength = float(params["strength"])
        smooth = float(params["smoothing"])
        min_gain = float(10.0 ** (float(params["floor_db"]) / 20.0))

        out_channels = []
        for ch in (0, 1):
            _, _, z = signal.stft(audio[:, ch], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            mag = np.abs(z)
            power = mag**2

            # Select quietest 20% of STFT frames by broadband energy to avoid underestimating
            # exponential/chi-squared variance of Gaussian noise bins.
            frame_energy = np.mean(power, axis=0)
            cutoff = np.percentile(frame_energy, 20)
            quiet_frames = frame_energy <= max(cutoff, float(np.min(frame_energy)))
            if np.any(quiet_frames):
                noise_psd = np.mean(power[:, quiet_frames], axis=1, keepdims=True)
            else:
                noise_psd = np.percentile(power, 20, axis=1, keepdims=True) * 2.5

            oversub = 1.0 + strength * 2.8
            wiener_gain = np.maximum(min_gain**2, 1.0 - (oversub * noise_psd) / (power + 1e-12))
            wiener_gain = np.sqrt(np.clip(wiener_gain, min_gain**2, 1.0))

            if smooth > 0.0:
                sigma_f = 0.6 + smooth * 1.2
                sigma_t = 0.8 + smooth * 1.4
                wiener_gain = ndimage.gaussian_filter(wiener_gain, sigma=(sigma_f, sigma_t))

            _, x = signal.istft(z * wiener_gain, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            out_channels.append(x[: len(audio)] if len(x) >= len(audio) else np.pad(x, (0, len(audio) - len(x))))

        out = np.stack(out_channels, axis=-1).astype(np.float32)
        return {"audio": ctx.write_audio(out, sr, label="denoised")}


class HumNotchCombProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="hum_notch",
        label="Hum Notch Comb (50/60 Hz)",
        category="enhance",
        description="Zero-phase high-Q notch comb filter targeting power-line hum and its integer harmonics.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="De-Hummed", type="audio")],
        params=[
            ParamSpec(name="base_freq", label="Base Frequency", type="number", default=60.0, min=40.0, max=100.0, step=1.0, unit="Hz"),
            ParamSpec(name="harmonics", label="Harmonics", type="integer", default=5, min=1, max=10, step=1),
            ParamSpec(name="q", label="Notch Q Factor", type="number", default=30.0, min=5.0, max=80.0, step=1.0),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        base = float(params["base_freq"])
        harmonics = int(params["harmonics"])
        q = float(params["q"])
        out = ensure_stereo(audio).astype(np.float64)

        for k in range(1, harmonics + 1):
            f0 = base * k
            if f0 >= sr * 0.48:
                break
            b, a = signal.iirnotch(f0, q, fs=sr)
            out = signal.filtfilt(b, a, out, axis=0)

        return {"audio": ctx.write_audio(out.astype(np.float32), sr, label="dehummed")}


class DeClipperProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="declipper",
        label="Peak De-Clipper",
        category="enhance",
        description="Detects hard-clipped flat-top plateaus and smoothly reconstructs lost transient peaks with cubic interpolation.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="De-Clipped", type="audio")],
        params=[
            ParamSpec(name="threshold", label="Clip Threshold", type="number", default=0.96, min=0.4, max=0.999, step=0.01),
            ParamSpec(name="headroom_db", label="Output Headroom", type="number", default=-1.0, min=-6.0, max=0.0, step=0.5, unit="dB"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        from scipy.interpolate import CubicSpline

        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        thresh = float(params["threshold"])
        headroom = float(10.0 ** (float(params["headroom_db"]) / 20.0))
        out = np.copy(audio).astype(np.float64)

        for ch in (0, 1):
            x = out[:, ch]
            orig_x = np.copy(x)
            peak = float(np.max(np.abs(orig_x))) + 1e-8
            # Mark only samples reaching the user clip threshold or genuinely flat plateaus (>=3 samples above 0.45)
            flat = np.zeros(len(orig_x), dtype=bool)
            if len(orig_x) >= 3:
                same = (np.abs(np.diff(orig_x)) < 1e-5) & (np.abs(orig_x[:-1]) > 0.45)
                hits = same[:-1] & same[1:]
                idx = np.where(hits)[0]
                for i in idx:
                    flat[i : i + 3] = True
            bad = (np.abs(orig_x) >= thresh) | flat
            if np.any(bad):
                # Dilate mask by 1 sample for smoother spline tangents
                bad = ndimage.binary_dilation(bad, iterations=1)
                labeled, n_runs = ndimage.label(bad)
                clamp_lim = max(peak * 1.5, thresh * 1.5)
                for lbl in range(1, n_runs + 1):
                    run_idx = np.where(labeled == lbl)[0]
                    lo = max(0, int(run_idx[0]) - 16)
                    hi = min(len(orig_x), int(run_idx[-1]) + 17)
                    win_good_rel = np.where(~bad[lo:hi])[0]
                    good_idx = lo + win_good_rel
                    if len(good_idx) >= 4:
                        cs = CubicSpline(good_idx, orig_x[good_idx], bc_type="natural")
                        reconstructed = cs(run_idx)
                        x[run_idx] = np.clip(reconstructed, -clamp_lim, clamp_lim)
                    elif len(good_idx) >= 2:
                        x[run_idx] = np.interp(run_idx, good_idx, orig_x[good_idx])
            out[:, ch] = x

        max_val = float(np.max(np.abs(out))) + 1e-8
        if max_val > headroom:
            out = out * (headroom / max_val)
        return {"audio": ctx.write_audio(out.astype(np.float32), sr, label="declipped")}


class DeClickerProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="declicker",
        label="Impulse De-Clicker",
        category="enhance",
        description="Detects sharp vinyl pops and digital clicks via high-pass outlier detection and interpolates them seamlessly.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="De-Clicked", type="audio")],
        params=[
            ParamSpec(name="sensitivity", label="Sensitivity", type="number", default=0.65, min=0.1, max=1.0, step=0.05),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        sens = float(params["sensitivity"])
        out = np.copy(audio).astype(np.float64)
        sos = signal.butter(2, min(2500.0, sr * 0.4), btype="highpass", fs=sr, output="sos")

        # Higher sensitivity -> lower outlier multiplier
        mult = 22.0 - sens * 14.0
        for ch in (0, 1):
            x = out[:, ch]
            hp = signal.sosfilt(sos, x)
            med = float(np.median(np.abs(hp))) + 1e-6
            bad = np.abs(hp) > max(0.12, mult * med)
            if np.any(bad):
                bad = ndimage.binary_dilation(bad, iterations=2)
                good_idx = np.where(~bad)[0]
                bad_idx = np.where(bad)[0]
                if len(good_idx) >= 2:
                    x[bad_idx] = np.interp(bad_idx, good_idx, x[good_idx])
            out[:, ch] = x

        return {"audio": ctx.write_audio(out.astype(np.float32), sr, label="declicked")}


class DeReverbDSPProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="dereverb_dsp",
        label="Spectral De-Reverb",
        category="enhance",
        description="Suppresses diffuse late-reflection room tails in the STFT domain while keeping direct vocal/instrument attacks crisp.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Dry Audio", type="audio")],
        params=[
            ParamSpec(name="amount", label="Suppression", type="number", default=0.55, min=0.0, max=1.0, step=0.05),
            ParamSpec(name="decay_ms", label="Tail Window", type="number", default=140.0, min=40.0, max=400.0, step=10.0, unit="ms"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        n_fft, hop = 2048, 512
        amount = float(params["amount"])
        tail_frames = max(3, int((float(params["decay_ms"]) / 1000.0) * sr / hop))
        alpha = float(np.exp(-1.0 / tail_frames))

        outs = []
        for ch in (0, 1):
            _, _, z = signal.stft(audio[:, ch], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            mag = np.abs(z)
            # Track decaying late reverb envelope per bin
            env = np.zeros_like(mag)
            for t in range(1, mag.shape[1]):
                env[:, t] = np.maximum(mag[:, t - 1], alpha * env[:, t - 1])
            late_est = env * 0.45 * amount
            gain = np.clip((mag - late_est) / (mag + 1e-8), 0.15, 1.0)
            gain = ndimage.gaussian_filter(gain, sigma=(0.8, 0.8))
            _, x = signal.istft(z * gain, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            outs.append(x[: len(audio)] if len(x) >= len(audio) else np.pad(x, (0, len(audio) - len(x))))

        return {"audio": ctx.write_audio(np.stack(outs, axis=-1).astype(np.float32), sr, label="dereverbed")}


class DeEsserProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="deesser",
        label="Vocal De-Esser",
        category="enhance",
        description="Dynamically tames harsh sibilance ('s', 'sh', 't') in the 4.5–10 kHz band without dulling the rest of the mix.",
        engine_kind="dsp",
        license="MIT",
        color="#14b8a6",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="De-Essed", type="audio")],
        params=[
            ParamSpec(name="freq_hz", label="Target Freq", type="number", default=6500.0, min=3500.0, max=11000.0, step=100.0, unit="Hz"),
            ParamSpec(name="threshold_db", label="Threshold", type="number", default=-24.0, min=-48.0, max=-6.0, step=1.0, unit="dB"),
            ParamSpec(name="max_reduction_db", label="Max Reduction", type="number", default=8.0, min=1.0, max=18.0, step=0.5, unit="dB"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        fc = min(float(params["freq_hz"]), sr * 0.44)
        lo, hi = max(1500.0, fc * 0.72), min(sr * 0.48, fc * 1.45)
        sos_bp = signal.butter(3, [lo, hi], btype="bandpass", fs=sr, output="sos")
        sib = signal.sosfiltfilt(sos_bp, audio, axis=0)

        env = np.sqrt(ndimage.uniform_filter1d(np.mean(sib**2, axis=1), size=max(16, int(0.008 * sr))) + 1e-12)
        env_db = 20.0 * np.log10(env + 1e-12)
        thresh_db = float(params["threshold_db"])
        max_red = float(params["max_reduction_db"])

        over = np.maximum(0.0, env_db - thresh_db)
        red_db = np.minimum(max_red, over * 0.75)
        gain = np.power(10.0, -red_db / 20.0).astype(np.float32)[:, None]

        # Subtract only excess sibilance
        out = (audio - sib * (1.0 - gain)).astype(np.float32)
        return {"audio": ctx.write_audio(out, sr, label="deessed")}


def register() -> None:
    registry.register(WienerDenoiserProcessor())
    registry.register(HumNotchCombProcessor())
    registry.register(DeClipperProcessor())
    registry.register(DeClickerProcessor())
    registry.register(DeReverbDSPProcessor())
    registry.register(DeEsserProcessor())
