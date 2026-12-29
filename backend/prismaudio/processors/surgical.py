"""Surgical time-frequency patch masking & spectral inpainting processor."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, signal

from ..audio_io import load_audio
from ..models import ParamSpec, PatchRegion, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


class TimeFreqPatchMaskProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="spectral_patch",
        label="Surgical Patch Mask",
        category="surgical",
        description="Apply feathered time-frequency edits painted directly on the spectrogram: attenuate bleed/coughs, isolate a riff, or spectrally inpaint pops.",
        engine_kind="dsp",
        license="MIT",
        color="#f59e0b",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Patched Audio", type="audio")],
        params=[
            ParamSpec(
                name="patches",
                label="Time-Freq Patches",
                type="patches",
                default=[],
                description="List of {id, t0, t1, f0, f1, gain_db, mode, feather} regions.",
            ),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        raw_patches = params.get("patches") or []
        if not raw_patches:
            return {"audio": ctx.write_audio(audio, sr, label="patched")}

        patches = [PatchRegion.model_validate(p) for p in raw_patches]
        n_fft, hop = 2048, 512
        outs = []

        isolate_patches = [p for p in patches if p.mode == "isolate"]
        has_isolate = len(isolate_patches) > 0

        for ch in (0, 1):
            freqs, times, z = signal.stft(audio[:, ch], fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            z_mod = np.copy(z)

            if has_isolate:
                iso_mask = np.zeros(z.shape, dtype=np.float32)
                for p in isolate_patches:
                    m = _region_mask(freqs, times, p)
                    iso_mask = np.maximum(iso_mask, m)
                z_mod = z_mod * iso_mask

            for p in patches:
                if p.mode == "isolate":
                    continue
                m = _region_mask(freqs, times, p)
                if p.mode == "attenuate":
                    gain_lin = float(10.0 ** (p.gain_db / 20.0))
                    scale = 1.0 - m * (1.0 - gain_lin)
                    z_mod = z_mod * scale
                elif p.mode == "inpaint":
                    # Per-bin time interpolation from unmasked surrounding context + deterministic phase replacement
                    mag = np.abs(z_mod)
                    phase = np.angle(z_mod)
                    active = m > 0.1
                    if np.any(active):
                        ring = ndimage.binary_dilation(active, iterations=5) & (~active)
                        global_fallback = float(np.median(mag[ring])) if np.any(ring) else 0.0
                        interp_mag = np.copy(mag)
                        n_frames = mag.shape[1]
                        all_t = np.arange(n_frames)
                        for fi in np.where(np.any(active, axis=1))[0]:
                            bad_t = active[fi]
                            good_t = np.where(ring[fi])[0]
                            if good_t.size >= 2:
                                interp_mag[fi, bad_t] = np.interp(all_t[bad_t], good_t, mag[fi, good_t])
                            elif good_t.size == 1:
                                interp_mag[fi, bad_t] = float(mag[fi, good_t[0]])
                            else:
                                unmasked_t = np.where(~bad_t)[0]
                                if unmasked_t.size > 0:
                                    interp_mag[fi, bad_t] = float(np.median(mag[fi, unmasked_t]))
                                else:
                                    interp_mag[fi, bad_t] = global_fallback
                        blended_mag = mag * (1.0 - m) + interp_mag * m
                        rng = np.random.default_rng(42 + ch)
                        rand_phase = rng.uniform(-np.pi, np.pi, size=z_mod.shape)
                        phase_init = np.where(active, rand_phase, phase)
                        z_cur = blended_mag * np.exp(1j * phase_init)
                        # Short constrained Griffin-Lim refinement for smooth boundary phase coherence
                        for _ in range(3):
                            _, x_tmp = signal.istft(
                                z_cur, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann"
                            )
                            x_tmp = (
                                x_tmp[: len(audio)]
                                if len(x_tmp) >= len(audio)
                                else np.pad(x_tmp, (0, len(audio) - len(x_tmp)))
                            )
                            _, _, z_next = signal.stft(
                                x_tmp, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann"
                            )
                            if z_next.shape != z_cur.shape:
                                break
                            z_cur = np.where(active, blended_mag * np.exp(1j * np.angle(z_next)), z_mod)
                        z_mod = z_cur

            _, x = signal.istft(z_mod, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
            outs.append(x[: len(audio)] if len(x) >= len(audio) else np.pad(x, (0, len(audio) - len(x))))

        return {"audio": ctx.write_audio(np.stack(outs, axis=-1).astype(np.float32), sr, label="patched")}


def _region_mask(freqs: np.ndarray, times: np.ndarray, p: PatchRegion) -> np.ndarray:
    t0, t1 = min(p.t0, p.t1), max(p.t0, p.t1)
    f0, f1 = min(p.f0, p.f1), max(p.f0, p.f1)
    tm = ((times >= t0) & (times <= t1)).astype(np.float32)
    fm = ((freqs >= f0) & (freqs <= f1)).astype(np.float32)
    mask = np.outer(fm, tm)
    if p.feather > 0.0 and np.any(mask > 0):
        sigma_f = max(0.5, p.feather * 4.5)
        sigma_t = max(0.5, p.feather * 4.5)
        mask = ndimage.gaussian_filter(mask, sigma=(sigma_f, sigma_t))
        mx = float(np.max(mask))
        if mx > 1e-6:
            mask = np.clip(mask / mx, 0.0, 1.0)
    return mask


def register() -> None:
    registry.register(TimeFreqPatchMaskProcessor())
