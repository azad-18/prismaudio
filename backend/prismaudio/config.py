"""Runtime configuration and hardware detection for PrismAudio."""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    data_dir: Path
    uploads_dir: Path
    cache_dir: Path
    recipes_dir: Path
    exports_dir: Path
    default_sample_rate: int = 44100


def get_settings() -> Settings:
    root_dir = Path(os.environ.get("PRISMAUDIO_ROOT", Path(__file__).resolve().parents[2]))
    data_dir = Path(os.environ.get("PRISMAUDIO_DATA_DIR", root_dir / ".prismaudio"))
    settings = Settings(
        root_dir=root_dir,
        data_dir=data_dir,
        uploads_dir=data_dir / "uploads",
        cache_dir=data_dir / "cache",
        recipes_dir=data_dir / "recipes",
        exports_dir=data_dir / "exports",
    )
    for folder in (
        settings.data_dir,
        settings.uploads_dir,
        settings.cache_dir,
        settings.recipes_dir,
        settings.exports_dir,
    ):
        folder.mkdir(parents=True, exist_ok=True)
    return settings


def detect_hardware() -> dict:
    """Detect available CPU/GPU acceleration and optional system tools."""
    has_cuda = False
    cuda_name = None
    has_mps = False
    try:
        import torch  # type: ignore

        has_cuda = bool(torch.cuda.is_available())
        if has_cuda:
            cuda_name = torch.cuda.get_device_name(0)
        has_mps = bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())
    except Exception:
        pass

    return {
        "cpu_count": os.cpu_count() or 1,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "cuda_available": has_cuda,
        "cuda_device": cuda_name,
        "mps_available": has_mps,
        "recommended_profile": "gpu" if (has_cuda or has_mps) else "cpu-fast",
    }
