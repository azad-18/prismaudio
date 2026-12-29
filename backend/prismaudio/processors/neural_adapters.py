"""Optional lazy-loaded open-source neural model adapters.

These register into the exact same PrismAudio DAG registry and show clear availability/install
instructions in the UI when heavy PyTorch/ONNX packages are not installed on CPU-only machines.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from ..audio_io import load_audio
from ..config import build_safe_subprocess_env, get_env_int, sanitize_error
from ..models import ParamOption, ParamSpec, PortSpec, ProcessorSpec
from ..registry import BaseProcessor, ProcessContext, package_installed, registry

_DEMUCS_MODELS: frozenset[str] = frozenset({"htdemucs", "htdemucs_ft", "htdemucs_6s"})
_ROFORMER_MODELS: frozenset[str] = frozenset(
    {
        "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "model_mel_band_roformer_ep_3005_sdr_11.4360.ckpt",
        "UVR-MDX-NET-Inst_HQ_3.onnx",
    }
)
_WHISPER_MODELS: frozenset[str] = frozenset({"tiny", "base", "small", "medium"})


class DemucsV4Processor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="neural_demucs",
        label="Demucs v4 (AI 4/6-Stem)",
        category="separate",
        description="Meta Research HTDemucs neural separator for studio-grade Vocals, Drums, Bass, Other (+ Guitar & Piano in 6-stem mode).",
        engine_kind="neural",
        license="MIT",
        requires_package="demucs",
        available=package_installed("demucs"),
        unavailable_reason="Optional neural pack not installed. Core DSP Cascade Peel works immediately on CPU.",
        install_command='pip install -e ".[neural]"',
        color="#7c3aed",
        inputs=[PortSpec(name="audio", label="Mix", type="audio")],
        outputs=[
            PortSpec(name="vocals", label="Vocals", type="audio"),
            PortSpec(name="drums", label="Drums", type="audio"),
            PortSpec(name="bass", label="Bass", type="audio"),
            PortSpec(name="other", label="Other", type="audio"),
            PortSpec(name="stems", label="Stems Bundle", type="stems"),
        ],
        params=[
            ParamSpec(
                name="model",
                label="Model",
                type="select",
                default="htdemucs",
                options=[
                    ParamOption(label="htdemucs (4-Stem Balanced)", value="htdemucs"),
                    ParamOption(label="htdemucs_ft (4-Stem Fine-Tuned)", value="htdemucs_ft"),
                    ParamOption(label="htdemucs_6s (6-Stem + Guitar/Piano)", value="htdemucs_6s"),
                ],
            ),
            ParamSpec(name="shifts", label="TTA Shifts", type="integer", default=1, min=1, max=4, step=1),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        src = Path(inputs["audio"]["file_path"]).resolve()
        out_dir = (ctx.cache_dir / f"demucs_{ctx.cache_key}").resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        model = str(params["model"])
        if model not in _DEMUCS_MODELS:
            raise ValueError("Unsupported Demucs model.")
        shifts = max(1, min(4, int(params["shifts"])))
        cmd = [
            sys.executable,
            "-m",
            "demucs",
            "-n",
            model,
            "--shifts",
            str(shifts),
            "-o",
            str(out_dir),
            str(src),
        ]
        safe_env = build_safe_subprocess_env(
            extra_allowed=("TORCH_HOME", "HF_HOME", "XDG_CACHE_HOME", "CUDA_VISIBLE_DEVICES")
        )
        timeout_sec = get_env_int("PRISMAUDIO_SUBPROCESS_TIMEOUT_SEC", 600, minimum=10, maximum=3600)
        try:
            subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=safe_env,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Demucs timed out after {timeout_sec}s.") from None
        except subprocess.CalledProcessError as exc:
            generic = "Neural separation subprocess failed."
            detail = sanitize_error(
                RuntimeError(exc.stderr.strip() if exc.stderr else f"exit code {exc.returncode}"),
                generic=generic,
                include_type=False,
            )
            raise RuntimeError(generic if detail == generic else f"Demucs failed: {detail}") from None
        stem_folder = (out_dir / model / src.stem).resolve()
        if not stem_folder.is_relative_to(out_dir):
            raise RuntimeError("Invalid Demucs output directory.")
        items: dict[str, dict[str, Any]] = {}
        primary: dict[str, Any] = {}
        for wav in sorted(stem_folder.glob("*.wav")):
            arr, sr = load_audio(wav)
            art = ctx.write_audio(arr, sr, label=wav.stem)
            items[wav.stem] = art.model_dump()
            if wav.stem in ("vocals", "drums", "bass", "other"):
                primary[wav.stem] = art
        return {**primary, "stems": {"kind": "stems", "items": items}}


class RoFormerSeparatorProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="neural_roformer",
        label="BS-RoFormer / UVR (AI Vocal)",
        category="separate",
        description="State-of-the-art open-source BS-RoFormer, Mel-Band RoFormer, and MDX-Net vocal/instrumental separation via python-audio-separator.",
        engine_kind="neural",
        license="MIT",
        requires_package="audio_separator",
        available=package_installed("audio_separator"),
        unavailable_reason="Optional neural pack not installed.",
        install_command='pip install -e ".[neural]"',
        color="#7c3aed",
        inputs=[PortSpec(name="audio", label="Mix", type="audio")],
        outputs=[
            PortSpec(name="vocals", label="Vocals", type="audio"),
            PortSpec(name="instrumental", label="Instrumental", type="audio"),
            PortSpec(name="stems", label="Stems Bundle", type="stems"),
        ],
        params=[
            ParamSpec(
                name="model_filename",
                label="Checkpoint",
                type="select",
                default="model_bs_roformer_ep_317_sdr_12.9755.ckpt",
                options=[
                    ParamOption(label="BS-RoFormer ViperX (SDR 12.97)", value="model_bs_roformer_ep_317_sdr_12.9755.ckpt"),
                    ParamOption(label="Mel-Band RoFormer Vocals", value="model_mel_band_roformer_ep_3005_sdr_11.4360.ckpt"),
                    ParamOption(label="UVR-MDX-NET Inst HQ 3 (Fast)", value="UVR-MDX-NET-Inst_HQ_3.onnx"),
                ],
            ),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        from audio_separator.separator import Separator  # type: ignore

        model_filename = str(params["model_filename"])
        if model_filename not in _ROFORMER_MODELS:
            raise ValueError("Unsupported RoFormer model checkpoint.")
        src = Path(inputs["audio"]["file_path"]).resolve()
        out_dir = (ctx.cache_dir / f"roformer_{ctx.cache_key}").resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        sep = Separator(output_dir=str(out_dir))
        sep.load_model(model_filename=model_filename)
        files = sep.separate(str(src))
        items: dict[str, dict[str, Any]] = {}
        voc_art = inst_art = None
        for f in files:
            p = ((out_dir / f) if not Path(f).is_absolute() else Path(f)).resolve()
            if not p.is_relative_to(out_dir):
                raise RuntimeError("Invalid separator output path.")
            arr, sr = load_audio(p)
            key = "vocals" if "vocal" in p.stem.lower() else "instrumental"
            art = ctx.write_audio(arr, sr, label=key)
            items[key] = art.model_dump()
            if key == "vocals":
                voc_art = art
            else:
                inst_art = art
        return {
            "vocals": voc_art,
            "instrumental": inst_art,
            "stems": {"kind": "stems", "items": items},
        }


class DeepFilterNetProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="neural_deepfilter",
        label="DeepFilterNet 3 (AI Denoise)",
        category="enhance",
        description="Low-complexity full-band 48 kHz neural speech enhancement optimized for fast CPU execution.",
        engine_kind="neural",
        license="MIT / Apache-2.0",
        requires_package="df",
        available=package_installed("df"),
        unavailable_reason="Optional neural denoiser not installed. Adaptive Wiener Denoiser works immediately on CPU.",
        install_command='pip install -e ".[neural]"',
        color="#0d9488",
        inputs=[PortSpec(name="audio", label="Audio", type="audio")],
        outputs=[PortSpec(name="audio", label="Enhanced Voice", type="audio")],
        params=[],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        from df.enhance import enhance, init_df  # type: ignore
        from df.enhance import load_audio as df_load
        from df.enhance import save_audio as df_save

        model, df_state, _ = init_df()
        audio, _ = df_load(inputs["audio"]["file_path"], sr=df_state.sr())
        enhanced = enhance(model, df_state, audio)
        tmp = ctx.cache_dir / f"{ctx.cache_key}_df_tmp.wav"
        try:
            df_save(str(tmp), enhanced, df_state.sr())
            arr, sr = load_audio(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        return {"audio": ctx.write_audio(arr, sr, label="deepfilter")}


class FasterWhisperProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="neural_whisper",
        label="Lyrics / Speech Transcribe",
        category="analyze",
        description="Local CTranslate2 Whisper transcription emitting timestamped lyrics/captions (JSON + LRC-ready segments).",
        engine_kind="neural",
        license="MIT",
        requires_package="faster_whisper",
        available=package_installed("faster_whisper"),
        unavailable_reason="Optional transcription pack not installed.",
        install_command='pip install -e ".[lyrics]"',
        color="#059669",
        inputs=[PortSpec(name="audio", label="Vocals / Speech", type="audio")],
        outputs=[PortSpec(name="report", label="Lyrics Transcript", type="analysis")],
        params=[
            ParamSpec(
                name="model_size",
                label="Model Size",
                type="select",
                default="small",
                options=[
                    ParamOption(label="tiny (Fastest)", value="tiny"),
                    ParamOption(label="base (Balanced)", value="base"),
                    ParamOption(label="small (Recommended)", value="small"),
                    ParamOption(label="medium (High Accuracy)", value="medium"),
                ],
            ),
        ],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        from faster_whisper import WhisperModel  # type: ignore

        model_size = str(params["model_size"])
        if model_size not in _WHISPER_MODELS:
            raise ValueError("Unsupported Whisper model size.")
        model = WhisperModel(model_size, device="auto", compute_type="int8")
        segments, info = model.transcribe(inputs["audio"]["file_path"], word_timestamps=True)
        items = [
            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in segments
        ]
        return {
            "report": {
                "kind": "lyrics",
                "language": info.language,
                "segments": items,
            }
        }


class BasicPitchMIDIProcessor(BaseProcessor):
    spec = ProcessorSpec(
        type_id="neural_basic_pitch",
        label="Audio-to-MIDI (Basic Pitch)",
        category="analyze",
        description="Spotify Basic Pitch polyphonic note & pitch-bend extractor for isolated vocal or instrument stems.",
        engine_kind="neural",
        license="Apache-2.0",
        requires_package="basic_pitch",
        available=package_installed("basic_pitch"),
        unavailable_reason="Optional MIDI pack not installed.",
        install_command='pip install -e ".[midi]"',
        color="#059669",
        inputs=[PortSpec(name="audio", label="Isolated Stem", type="audio")],
        outputs=[PortSpec(name="report", label="MIDI Notes", type="analysis")],
        params=[],
    )

    def run(self, inputs: dict[str, Any], params: dict[str, Any], ctx: ProcessContext) -> dict[str, Any]:
        from basic_pitch.inference import predict  # type: ignore

        _, midi_data, note_events = predict(inputs["audio"]["file_path"])
        out_mid = ctx.cache_dir / f"{ctx.cache_key}.mid"
        midi_data.write(str(out_mid))
        notes = [
            {"start": round(float(n[0]), 3), "end": round(float(n[1]), 3), "pitch": int(n[2]), "amplitude": round(float(n[3]), 3)}
            for n in note_events[:250]
        ]
        return {"report": {"kind": "midi", "midi_filename": out_mid.name, "note_count": len(note_events), "notes": notes}}


def register() -> None:
    registry.register(DemucsV4Processor())
    registry.register(RoFormerSeparatorProcessor())
    registry.register(DeepFilterNetProcessor())
    registry.register(FasterWhisperProcessor())
    registry.register(BasicPitchMIDIProcessor())
