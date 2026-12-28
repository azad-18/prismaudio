"""Analysis & verification processors: Health Scorecard, Bleed X-Ray, and Beat/Key/Camelot detector."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import librosa
import numpy as np

from ..audio_io import ensure_stereo, load_audio
from ..diagnostics import analyze_health, compute_bleed_xray
from ..models import PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry

_PITCH_CLASSES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_CAMELOT_MAJOR = {
    "B": "1B", "F#": "2B", "C#": "3B", "G#": "4B", "D#": "5B", "A#": "6B",
    "F": "7B", "C": "8B", "G": "9B", "D": "10B", "A": "11B", "E": "12B",
}
_CAMELOT_MINOR = {
    "G#": "1A", "D#": "2A", "A#": "3A", "F": "4A", "C": "5A", "G": "6A",
    "D": "7A", "A": "8A", "E": "9A", "B": "10A", "F#": "11A", "C#": "12A",
}


class HealthAnalyzerProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="health_analyze",
        label="Signal Health Scorecard",
        category="analyze",
        description="Measures LUFS, True Peak, Clipping, Hum, Clicks, Phase Correlation, and SNR — and emits one-click Auto-Fix DAG suggestions.",
        engine_kind="dsp",
        license="MIT",
        color="#10b981",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="report", label="Health Report", type="analysis")],
        params=[],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        report = analyze_health(audio, sr, target_node_id=ctx.node_id)
        return {"report": {"kind": "health", **report.model_dump()}}


class BleedXRayProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="bleed_xray",
        label="Bleed X-Ray Verifier",
        category="analyze",
        description="PrismAudio signature tool: verifies energy conservation (mix - sum(stems)) and generates a time-frequency stem bleed/overlap heatmap.",
        engine_kind="dsp",
        license="MIT",
        color="#10b981",
        inputs=[
            PortSpec(name="mix", label="Original Mix", type="audio"),
            PortSpec(name="stems", label="Separated Stems", type="stems"),
        ],
        outputs=[PortSpec(name="report", label="Bleed X-Ray", type="analysis")],
        params=[],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        mix, sr = load_audio(Path(inputs["mix"]["file_path"]))
        stems_bundle = inputs["stems"].get("items", {})
        loaded_stems: dict[str, np.ndarray] = {}
        for name, item in stems_bundle.items():
            s, _ = load_audio(Path(item["file_path"]), target_sr=sr)
            loaded_stems[name] = s
        xray = compute_bleed_xray(mix, loaded_stems, sr)
        return {"report": {"kind": "bleed_xray", **xray}}


class BeatKeyAnalyzerProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="beat_key_analyze",
        label="BPM, Key & Camelot Analyzer",
        category="analyze",
        description="Extracts tempo (BPM), musical key/scale using Krumhansl-Schmuckler chroma correlation, Camelot wheel code, and beat markers.",
        engine_kind="dsp",
        license="ISC",
        color="#10b981",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="report", label="Music Info", type="analysis")],
        params=[],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        audio, sr = load_audio(Path(inputs["audio"]["file_path"]))
        mono = np.mean(ensure_stereo(audio), axis=1).astype(np.float32)

        tempo, beat_frames = librosa.beat.beat_track(y=mono, sr=sr)
        bpm = round(float(np.atleast_1d(tempo)[0]), 1)
        beat_times = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)[:64]]

        chroma = np.mean(librosa.feature.chroma_stft(y=mono, sr=sr), axis=1)
        best_score = -2.0
        best_key = "C"
        best_mode = "major"
        for i in range(12):
            maj_corr = float(np.corrcoef(chroma, np.roll(_MAJOR_PROFILE, i))[0, 1])
            min_corr = float(np.corrcoef(chroma, np.roll(_MINOR_PROFILE, i))[0, 1])
            if maj_corr > best_score:
                best_score = maj_corr
                best_key = _PITCH_CLASSES[i]
                best_mode = "major"
            if min_corr > best_score:
                best_score = min_corr
                best_key = _PITCH_CLASSES[i]
                best_mode = "minor"

        camelot = _CAMELOT_MAJOR[best_key] if best_mode == "major" else _CAMELOT_MINOR[best_key]
        return {
            "report": {
                "kind": "music_info",
                "bpm": bpm,
                "key": f"{best_key} {best_mode}",
                "camelot": camelot,
                "confidence": round(float(np.clip(best_score, 0.0, 1.0)), 3),
                "beat_count": int(len(beat_frames)),
                "beat_times": beat_times,
                "duration_sec": round(float(len(mono) / max(sr, 1)), 3),
            }
        }


def register() -> None:
    registry.register(HealthAnalyzerProcessor())
    registry.register(BleedXRayProcessor())
    registry.register(BeatKeyAnalyzerProcessor())
