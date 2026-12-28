"""FastAPI server for PrismAudio: REST API, SSE DAG runner, audio streaming, spectrograms, and ZIP export."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import uuid
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from . import __version__
from .audio_io import (
    compute_spectrogram_matrix,
    compute_waveform_peaks,
    ensure_stereo,
    file_sha256,
    load_audio,
    measure_lufs,
    save_playback_wav,
)
from .config import detect_hardware, get_settings
from .dag import GraphValidationError, run_graph, validate_and_sort
from .models import GraphRunResult, GraphSpec
from .processors import register_all
from .recipes import get_builtin_recipes
from .registry import registry

register_all()

app = FastAPI(
    title="PrismAudio API",
    version=__version__,
    description="Open-source node-based audio separation, surgical repair, explainable diagnostics & mastering studio.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _find_artifact_wav(artifact_id: str) -> Path:
    settings = get_settings()
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", artifact_id)
    path = settings.cache_dir / f"{safe_id}.wav"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Artifact '{safe_id}' not found")
    return path


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "hardware": detect_hardware(),
        "processor_count": len(registry.list_specs()),
    }


@app.get("/api/processors")
def api_processors() -> list[dict[str, Any]]:
    return [spec.model_dump() for spec in registry.list_specs()]


@app.get("/api/models")
def api_models() -> dict[str, Any]:
    specs = registry.list_specs()
    neural = [
        {
            "type_id": s.type_id,
            "label": s.label,
            "category": s.category,
            "description": s.description,
            "license": s.license,
            "requires_package": s.requires_package,
            "available": s.available,
            "unavailable_reason": s.unavailable_reason,
            "install_command": s.install_command,
        }
        for s in specs
        if s.engine_kind == "neural"
    ]
    return {"hardware": detect_hardware(), "neural_packs": neural}


@app.get("/api/recipes")
def api_list_recipes() -> list[dict[str, Any]]:
    settings = get_settings()
    builtin = [r.model_dump() for r in get_builtin_recipes()]
    custom: list[dict[str, Any]] = []
    for p in sorted(settings.recipes_dir.glob("*.prismaudio.json")):
        try:
            custom.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return builtin + custom


@app.post("/api/recipes")
def api_save_recipe(graph: GraphSpec) -> dict[str, Any]:
    settings = get_settings()
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "-", graph.id).strip("-") or uuid.uuid4().hex[:8]
    graph.id = safe_id
    out = settings.recipes_dir / f"{safe_id}.prismaudio.json"
    out.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return {"saved": True, "id": safe_id, "path": str(out)}


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    settings = get_settings()
    orig_name = file.filename or "audio.wav"
    ext = Path(orig_name).suffix.lower() or ".wav"
    if len(ext) > 8 or not ext.startswith("."):
        ext = ".wav"
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    file_hash = hashlib.sha256(raw).hexdigest()[:16]
    file_id = f"up_{file_hash}"
    dst = settings.uploads_dir / f"{file_id}{ext}"
    dst.write_bytes(raw)
    try:
        arr, sr = load_audio(dst)
        dur = round(len(arr) / max(sr, 1), 3)
        lufs = round(measure_lufs(arr, sr), 2)
    except Exception as exc:
        dst.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not decode audio: {exc}")
    return {
        "file_id": file_id,
        "file_hash": file_sha256(dst)[:16],
        "filename": orig_name,
        "sample_rate": sr,
        "duration_sec": dur,
        "lufs": lufs,
    }


@app.post("/api/graph/validate")
def api_validate_graph(graph: GraphSpec) -> dict[str, Any]:
    try:
        ordered, _ = validate_and_sort(graph)
        return {"valid": True, "execution_order": [n.id for n in ordered]}
    except GraphValidationError as exc:
        return {"valid": False, "error": str(exc)}


@app.post("/api/graph/run", response_model=GraphRunResult)
def api_run_graph(
    graph: GraphSpec,
    bypass_cache: bool = Query(default=False),
) -> GraphRunResult:
    settings = get_settings()
    try:
        return run_graph(graph, settings=settings, bypass_cache=bypass_cache)
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/graph/run-stream")
async def api_run_graph_stream(
    graph: GraphSpec,
    bypass_cache: bool = Query(default=False),
) -> EventSourceResponse:
    settings = get_settings()
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def push_event(evt: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, evt)

    def worker() -> None:
        try:
            result = run_graph(graph, settings=settings, progress_cb=push_event, bypass_cache=bypass_cache)
            push_event({"event": "complete", "result": result.model_dump()})
        except GraphValidationError as exc:
            push_event({"event": "error", "error": str(exc)})
        except Exception as exc:
            push_event({"event": "error", "error": f"{type(exc).__name__}: {exc}"})
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    async def event_gen():
        fut = loop.run_in_executor(None, worker)
        while True:
            item = await queue.get()
            if item is None:
                break
            yield {"event": item.get("event", "message"), "data": json.dumps(item)}
        await fut

    return EventSourceResponse(event_gen())


@app.get("/api/artifacts/{artifact_id}/audio")
def api_get_artifact_audio(
    artifact_id: str,
    download: bool = Query(default=False),
    fmt: str = Query(default="wav"),
) -> Response:
    settings = get_settings()
    wav_path = _find_artifact_wav(artifact_id)
    if fmt == "wav" and not download:
        # Serve cached 16-bit PCM version for crisp cross-browser Web Audio decoding
        pcm_path = settings.cache_dir / f"{artifact_id}.pcm16.wav"
        if not pcm_path.exists():
            arr, sr = load_audio(wav_path)
            save_playback_wav(pcm_path, arr, sr)
        return FileResponse(str(pcm_path), media_type="audio/wav", filename=f"{artifact_id}.wav")

    arr, sr = load_audio(wav_path)
    buf = io.BytesIO()
    if fmt == "flac":
        sf.write(buf, np.clip(ensure_stereo(arr), -1.0, 1.0), sr, format="FLAC")
        media = "audio/flac"
        ext = "flac"
    else:
        sf.write(buf, np.clip(ensure_stereo(arr), -1.0, 1.0), sr, format="WAV", subtype="PCM_24")
        media = "audio/wav"
        ext = "wav"
    headers = {"Content-Disposition": f'attachment; filename="{artifact_id}.{ext}"'} if download else {}
    return Response(content=buf.getvalue(), media_type=media, headers=headers)


@app.get("/api/artifacts/{artifact_id}/spectrogram")
def api_get_artifact_spectrogram(artifact_id: str) -> dict[str, Any]:
    wav_path = _find_artifact_wav(artifact_id)
    arr, sr = load_audio(wav_path)
    return compute_spectrogram_matrix(arr, sr)


@app.get("/api/artifacts/{artifact_id}/waveform")
def api_get_artifact_waveform(artifact_id: str, buckets: int = Query(default=240, ge=32, le=1000)) -> dict[str, Any]:
    wav_path = _find_artifact_wav(artifact_id)
    arr, sr = load_audio(wav_path)
    return {
        "artifact_id": artifact_id,
        "duration_sec": round(len(arr) / max(sr, 1), 4),
        "sample_rate": sr,
        "peaks": compute_waveform_peaks(arr, num_buckets=buckets),
    }


@app.post("/api/artifacts/export-zip")
def api_export_zip(payload: dict[str, Any]) -> StreamingResponse:
    artifact_ids: list[str] = payload.get("artifact_ids") or []
    labels: dict[str, str] = payload.get("labels") or {}
    if not artifact_ids:
        raise HTTPException(status_code=400, detail="No artifacts specified")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for aid in artifact_ids:
            try:
                wav_path = _find_artifact_wav(aid)
            except HTTPException:
                continue
            arr, sr = load_audio(wav_path)
            stem_buf = io.BytesIO()
            sf.write(stem_buf, np.clip(ensure_stereo(arr), -1.0, 1.0), sr, format="WAV", subtype="PCM_24")
            name = re.sub(r"[^a-zA-Z0-9_-]", "_", labels.get(aid, aid))
            zf.writestr(f"{name}.wav", stem_buf.getvalue())
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="prismaudio_stems.zip"'},
    )


@app.delete("/api/cache")
def api_clear_cache() -> dict[str, Any]:
    settings = get_settings()
    removed = 0
    for p in settings.cache_dir.glob("*"):
        if p.is_file():
            p.unlink(missing_ok=True)
            removed += 1
    return {"cleared": True, "removed_files": removed}


# Serve built frontend assets when present
_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(_DIST_DIR), html=True), name="frontend")


def run() -> None:
    uvicorn.run("prismaudio.main:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    run()
