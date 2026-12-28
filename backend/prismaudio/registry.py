"""Pluggable processor base class and global registry."""

from __future__ import annotations

import importlib.util
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .audio_io import measure_lufs, measure_peak_db, measure_rms_db, save_audio
from .config import Settings
from .models import AudioArtifact, ProcessorSpec


def package_installed(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


@dataclass
class ProcessContext:
    node_id: str
    cache_dir: Path
    settings: Settings
    cache_key: str

    def write_audio(self, audio: np.ndarray, sr: int, label: str = "audio") -> AudioArtifact:
        safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in label).strip("_") or "audio"
        artifact_id = f"{self.cache_key}_{safe_label}"
        out_path = self.cache_dir / f"{artifact_id}.wav"
        save_audio(out_path, audio, sr, subtype="FLOAT")
        duration = float(len(audio) / max(sr, 1))
        return AudioArtifact(
            artifact_id=artifact_id,
            label=label,
            file_path=str(out_path),
            sample_rate=sr,
            channels=2,
            duration_sec=round(duration, 4),
            lufs=round(measure_lufs(audio, sr), 2),
            peak_db=round(measure_peak_db(audio), 2),
            rms_db=round(measure_rms_db(audio), 2),
        )


class BaseProcessor(ABC):
    spec: ProcessorSpec

    @abstractmethod
    def run(
        self,
        inputs: dict[str, Any],
        params: dict[str, Any],
        ctx: ProcessContext,
    ) -> dict[str, Any]:
        """Execute node logic and return a mapping from output port name -> artifact/data."""

    def resolve_params(self, params: dict[str, Any]) -> dict[str, Any]:
        resolved: dict[str, Any] = {}
        for p in self.spec.params:
            val = params.get(p.name, p.default)
            if p.type == "number" and val is not None:
                val = float(val)
                if p.min is not None:
                    val = max(float(p.min), val)
                if p.max is not None:
                    val = min(float(p.max), val)
            elif p.type == "integer" and val is not None:
                val = int(round(float(val)))
                if p.min is not None:
                    val = max(int(p.min), val)
                if p.max is not None:
                    val = min(int(p.max), val)
            elif p.type == "boolean":
                val = bool(val)
            resolved[p.name] = val
        return resolved


class ProcessorRegistry:
    def __init__(self) -> None:
        self._processors: dict[str, BaseProcessor] = {}

    def register(self, processor: BaseProcessor) -> BaseProcessor:
        self._processors[processor.spec.type_id] = processor
        return processor

    def get(self, type_id: str) -> BaseProcessor:
        if type_id not in self._processors:
            raise KeyError(f"Unknown processor type: {type_id}")
        return self._processors[type_id]

    def list_specs(self) -> list[ProcessorSpec]:
        return [p.spec for p in self._processors.values()]

    def has(self, type_id: str) -> bool:
        return type_id in self._processors


registry = ProcessorRegistry()
