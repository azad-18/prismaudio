"""Transform processors: pitch/tempo shift and multi-stem energy-aware mixer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import librosa
import numpy as np

from ..audio_io import ensure_stereo, load_audio, soft_limit
from ..models import ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


class PitchTempoShiftProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="pitch_tempo",
        label="Pitch & Tempo Shifter",
        category="transform",
        description="Shift musical key in semitones and adjust playback speed independently without chipmunk distortion.",
        engine_kind="dsp",
        license="ISC",
        color="#ec4899",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Shifted", type="audio")],
        params=[
            ParamSpec(name="semitones", label="Pitch Shift", type="number", default=0.0, min=-12.0, max=12.0, step=0.5, unit="st"),
            ParamSpec(name="speed_rate", label="Tempo Rate", type="number", default=1.0, min=0.5, max=1.5, step=0.05, unit="x"),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        semitones = float(params["semitones"])
        rate = float(params["speed_rate"])

        outs = []
        for ch in (0, 1):
            y = audio[:, ch].astype(np.float32)
            if abs(semitones) > 0.01:
                y = librosa.effects.pitch_shift(y=y, sr=sr, n_steps=semitones)
            if abs(rate - 1.0) > 0.01:
                y = librosa.effects.time_stretch(y=y, rate=rate)
            outs.append(y)

        min_len = min(len(outs[0]), len(outs[1]))
        out = np.stack([outs[0][:min_len], outs[1][:min_len]], axis=-1).astype(np.float32)
        return {"audio": ctx.write_audio(out, sr, label="shifted")}


class StemMixerProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="stem_mixer",
        label="2-Channel Stem Mixer",
        category="transform",
        description="Blend two audio paths (e.g., enhanced vocals + backing track) with independent dB gain and soft safety limiting.",
        engine_kind="dsp",
        license="MIT",
        color="#ec4899",
        inputs=[
            PortSpec(name="a", label="Track A", type="audio"),
            PortSpec(name="b", label="Track B", type="audio", required=False),
        ],
        outputs=[PortSpec(name="audio", label="Mixed", type="audio")],
        params=[
            ParamSpec(name="gain_a_db", label="Track A Gain", type="number", default=0.0, min=-36.0, max=12.0, step=0.5, unit="dB"),
            ParamSpec(name="gain_b_db", label="Track B Gain", type="number", default=0.0, min=-36.0, max=12.0, step=0.5, unit="dB"),
            ParamSpec(name="invert_b", label="Phase Invert B (Null Diff)", type="boolean", default=False),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        a, sr = load_audio(Path(inputs["a"]["file_path"]))
        ga = float(10.0 ** (float(params["gain_a_db"]) / 20.0))
        out = ensure_stereo(a) * ga

        if "b" in inputs and inputs["b"]:
            b, _ = load_audio(Path(inputs["b"]["file_path"]), target_sr=sr)
            gb = float(10.0 ** (float(params["gain_b_db"]) / 20.0))
            if params["invert_b"]:
                gb = -gb
            n = max(len(out), len(b))
            buf = np.zeros((n, 2), dtype=np.float32)
            buf[: len(out)] += out
            buf[: len(b)] += ensure_stereo(b) * gb
            out = buf

        return {"audio": ctx.write_audio(soft_limit(out, ceiling_db=-0.5), sr, label="mix")}


def register() -> None:
    registry.register(PitchTempoShiftProcessor())
    registry.register(StemMixerProcessor())
