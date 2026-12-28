"""Source processors: load uploaded media or generate built-in synthetic studio test mixes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..audio_io import file_sha256, load_audio
from ..fixtures import generate_demo_mix
from ..models import ParamOption, ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, registry


class AudioInputProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="audio_input",
        label="Audio Source",
        category="source",
        description="Load an uploaded audio file (WAV, FLAC, OGG, MP3, M4A, or video audio track).",
        engine_kind="dsp",
        license="MIT",
        color="#38bdf8",
        inputs=[],
        outputs=[PortSpec(name="audio", label="Audio", type="audio")],
        params=[
            ParamSpec(
                name="file_id",
                label="Uploaded File ID",
                type="string",
                default="",
                description="Identifier of a file uploaded to PrismAudio.",
            ),
            ParamSpec(
                name="file_hash",
                label="Content Hash",
                type="string",
                default="",
                description="Optional SHA-256 fingerprint for cache invalidation.",
            ),
            ParamSpec(
                name="target_sr",
                label="Sample Rate",
                type="select",
                default=44100,
                options=[
                    ParamOption(label="44.1 kHz (Music)", value=44100),
                    ParamOption(label="48.0 kHz (Video/Voice)", value=48000),
                    ParamOption(label="22.05 kHz (Fast Preview)", value=22050),
                ],
            ),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        file_id = str(params.get("file_id") or "").strip()
        if not file_id:
            raise ValueError("No audio file selected on Audio Source node.")
        # Match safe file id in uploads_dir
        matches = list(ctx.settings.uploads_dir.glob(f"{file_id}.*"))
        if not matches:
            candidate = ctx.settings.uploads_dir / file_id
            if candidate.exists():
                matches = [candidate]
        if not matches:
            raise FileNotFoundError(f"Uploaded file '{file_id}' not found.")
        src_path: Path = matches[0]
        _ = file_sha256(src_path)
        target_sr = int(params.get("target_sr") or 44100)
        audio, sr = load_audio(src_path, target_sr=target_sr)
        return {"audio": ctx.write_audio(audio, sr, label="source")}


class SyntheticDemoProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="synthetic_demo",
        label="Synthetic Studio Mix",
        category="source",
        description="Generate a copyright-free multi-stem test mix (vocals, bass, drums, wide pad) with optional real-world defects.",
        engine_kind="dsp",
        license="MIT",
        color="#38bdf8",
        inputs=[],
        outputs=[
            PortSpec(name="audio", label="Mix", type="audio"),
            PortSpec(name="reference_stems", label="Ground Truth Stems", type="stems"),
        ],
        params=[
            ParamSpec(
                name="preset",
                label="Demo Preset",
                type="select",
                default="degraded_studio",
                options=[
                    ParamOption(label="Degraded Mix (Hum + Noise + Clips + Clicks)", value="degraded_studio"),
                    ParamOption(label="Clean Studio Mix (4 Stems)", value="clean_studio"),
                    ParamOption(label="Noisy Podcast Voice (Hum + Hiss)", value="noisy_podcast"),
                ],
            ),
            ParamSpec(
                name="duration_sec",
                label="Duration",
                type="number",
                default=8.0,
                min=2.0,
                max=20.0,
                step=1.0,
                unit="s",
            ),
            ParamSpec(
                name="sample_rate",
                label="Sample Rate",
                type="select",
                default=44100,
                options=[
                    ParamOption(label="44.1 kHz", value=44100),
                    ParamOption(label="22.05 kHz (Ultra Fast)", value=22050),
                ],
            ),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        preset = str(params["preset"])
        dur = float(params["duration_sec"])
        sr = int(params["sample_rate"])
        mix, stems = generate_demo_mix(preset=preset, duration_sec=dur, sr=sr)
        mix_art = ctx.write_audio(mix, sr, label="demo_mix")
        stem_items = {name: ctx.write_audio(arr, sr, label=f"gt_{name}").model_dump() for name, arr in stems.items()}
        return {
            "audio": mix_art,
            "reference_stems": {"kind": "stems", "items": stem_items},
        }


def register() -> None:
    registry.register(AudioInputProcessor())
    registry.register(SyntheticDemoProcessor())
