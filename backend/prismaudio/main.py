"""FastAPI server for PrismAudio: REST API, SSE DAG runner, audio streaming, spectrograms, and ZIP export."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Annotated, Any

import anyio
import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from . import __version__
from .audio_io import (
    compute_spectrogram_matrix,
    compute_waveform_peaks,
    ensure_stereo,
    load_audio,
    measure_lufs,
    save_playback_wav,
)
from .config import (
    build_safe_subprocess_env,
    detect_hardware,
    get_admin_token,
    get_env_float,
    get_env_int,
    get_env_list,
    get_settings,
    is_public_mode,
    redact_secrets,
    sanitize_error,
)
from .dag import GraphValidationError, run_graph, validate_and_sort
from .models import GraphRunResult, GraphSpec
from .processors import register_all
from .recipes import get_builtin_recipes
from .registry import registry

register_all()

_ALLOWED_UPLOAD_EXTS = {
    ".wav", ".flac", ".ogg", ".opus", ".mp3", ".m4a", ".aac", ".webm", ".mp4", ".mov", ".mkv", ".aif", ".aiff",
}
_MAX_UPLOAD_MB = get_env_int("PRISMAUDIO_MAX_UPLOAD_MB", 50, minimum=1, maximum=500)
_MAX_UPLOAD_BYTES = _MAX_UPLOAD_MB * 1024 * 1024
_MAX_DURATION_SEC = get_env_float("PRISMAUDIO_MAX_DURATION_SEC", 600.0, minimum=1.0, maximum=7200.0)
_MAX_GRAPH_NODES = get_env_int("PRISMAUDIO_MAX_GRAPH_NODES", 40, minimum=1, maximum=500)
_MAX_GRAPH_EDGES = get_env_int("PRISMAUDIO_MAX_GRAPH_EDGES", 80, minimum=1, maximum=1000)
_MAX_EXPORT_ARTIFACTS = get_env_int("PRISMAUDIO_MAX_EXPORT_ARTIFACTS", 12, minimum=1, maximum=100)
_CORS_ORIGINS = get_env_list("PRISMAUDIO_CORS_ORIGINS", ["*"])

app = FastAPI(
    title="PrismAudio API",
    version=__version__,
    description="Open-source node-based audio separation, surgical repair, explainable diagnostics & mastering studio.",
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials="*" not in _CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "Authorization", "Origin", "X-Admin-Token", "X-Requested-With"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.middleware("http")
async def add_security_and_cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    # Security headers for safe public hosting
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    # Immutable long-term caching on Vite content-hashed assets
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
def robots_txt() -> str:
    return "User-agent: *\nAllow: /\nDisallow: /api/\n"


def _enforce_graph_limits(graph: GraphSpec) -> None:
    if len(graph.nodes) > _MAX_GRAPH_NODES:
        raise HTTPException(
            status_code=400,
            detail=f"Graph has too many nodes ({len(graph.nodes)} > {_MAX_GRAPH_NODES}).",
        )
    if len(graph.edges) > _MAX_GRAPH_EDGES:
        raise HTTPException(
            status_code=400,
            detail=f"Graph has too many edges ({len(graph.edges)} > {_MAX_GRAPH_EDGES}).",
        )


def _find_artifact_wav(artifact_id: str) -> Path:
    settings = get_settings()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", artifact_id):
        raise HTTPException(status_code=400, detail="Invalid artifact identifier")
    cache_root = settings.cache_dir.resolve()
    raw_path = cache_root / f"{artifact_id}.wav"
    if raw_path.is_symlink():
        raise HTTPException(status_code=404, detail="Artifact not found")
    path = raw_path.resolve()
    if cache_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact '{artifact_id}' not found")
    return path


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "hardware": detect_hardware(),
        "processor_count": len(registry.list_specs()),
        "limits": {
            "max_upload_mb": _MAX_UPLOAD_BYTES // (1024 * 1024),
            "max_duration_sec": int(_MAX_DURATION_SEC),
            "max_graph_nodes": _MAX_GRAPH_NODES,
        },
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
    recipes_root = settings.recipes_dir.resolve()
    for p in sorted(recipes_root.glob("*.prismaudio.json")):
        if p.is_symlink():
            continue
        try:
            resolved = p.resolve()
            if recipes_root not in resolved.parents or not resolved.is_file():
                continue
            custom.append(json.loads(resolved.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
    return builtin + custom


def _require_admin_if_public(x_admin_token: str | None) -> None:
    expected = get_admin_token()
    if expected:
        if not x_admin_token or not hmac.compare_digest(
            x_admin_token.encode("utf-8"), expected.encode("utf-8")
        ):
            raise HTTPException(status_code=403, detail="Admin token required")
    elif is_public_mode():
        raise HTTPException(status_code=403, detail="Disabled in public mode")


@app.post("/api/recipes")
def api_save_recipe(
    graph: GraphSpec,
    x_admin_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_admin_if_public(x_admin_token)
    _enforce_graph_limits(graph)
    settings = get_settings()
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "-", graph.id).strip("-")[:64] or uuid.uuid4().hex[:8]
    graph.id = safe_id
    recipes_root = settings.recipes_dir.resolve()
    out = (recipes_root / f"{safe_id}.prismaudio.json").resolve()
    if recipes_root not in out.parents:
        raise HTTPException(status_code=400, detail="Invalid recipe identifier")
    out.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return {"saved": True, "id": safe_id}


def _probe_duration_sec(path: Path) -> float | None:
    """Fast header-only duration check via soundfile, falling back to scrubbed ffprobe."""
    try:
        info = sf.info(str(path))
        dur = float(info.duration)
        if math.isfinite(dur) and dur >= 0.0:
            return dur
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("soundfile.info probe failed for %s: %s", path.name, exc)

    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin is None:
        return None
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path.resolve()),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
            env=build_safe_subprocess_env(),
        )
        dur = float(res.stdout.strip())
        return dur if math.isfinite(dur) and dur >= 0.0 else None
    except (subprocess.SubprocessError, ValueError, OSError):
        return None


def _validate_and_measure_upload(path: Path) -> tuple[int, float, float]:
    """Run duration pre-check, decode, and loudness measurement on a staged upload."""
    probed_dur = _probe_duration_sec(path)
    if probed_dur is not None and probed_dur > _MAX_DURATION_SEC:
        raise HTTPException(
            status_code=400,
            detail=f"Audio duration ({probed_dur:.1f}s) exceeds max allowed {_MAX_DURATION_SEC:.0f}s.",
        )
    arr, sr = load_audio(path)
    dur = round(len(arr) / max(sr, 1), 3)
    if dur > _MAX_DURATION_SEC:
        raise HTTPException(
            status_code=400,
            detail=f"Audio duration ({dur:.1f}s) exceeds max allowed {_MAX_DURATION_SEC:.0f}s.",
        )
    lufs = round(measure_lufs(arr, sr), 2)
    return sr, dur, lufs


@app.post("/api/upload")
async def api_upload(file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    settings = get_settings()
    orig_name = Path(file.filename or "audio.wav").name
    ext = Path(orig_name).suffix.lower() or ".wav"
    if ext not in _ALLOWED_UPLOAD_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(_ALLOWED_UPLOAD_EXTS))}",
        )

    hasher = hashlib.sha256()
    total = 0
    uploads_root = settings.uploads_dir.resolve()
    tmp_path = (uploads_root / f".tmp_{uuid.uuid4().hex}{ext}").resolve()
    if uploads_root not in tmp_path.parents:
        raise HTTPException(status_code=400, detail="Invalid upload path")
    try:
        with tmp_path.open("wb") as out_f:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > _MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large. Maximum allowed size is {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
                    )
                hasher.update(chunk)
                out_f.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="Empty audio upload")

        file_hash = hasher.hexdigest()[:16]
        file_id = f"up_{file_hash}"
        try:
            sr, dur, lufs = await anyio.to_thread.run_sync(_validate_and_measure_upload, tmp_path)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            msg = sanitize_error(exc, generic="Could not decode audio file.")
            raise HTTPException(status_code=400, detail=msg)

        dst_raw = uploads_root / f"{file_id}{ext}"
        if dst_raw.is_symlink():
            raise HTTPException(status_code=400, detail="Invalid upload destination")
        dst = dst_raw.resolve()
        if uploads_root not in dst.parents:
            raise HTTPException(status_code=400, detail="Invalid upload destination")
        os.replace(tmp_path, dst)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return {
        "file_id": file_id,
        "file_hash": file_hash,
        "filename": orig_name,
        "sample_rate": sr,
        "duration_sec": dur,
        "lufs": lufs,
    }


@app.post("/api/graph/validate")
def api_validate_graph(graph: GraphSpec) -> dict[str, Any]:
    _enforce_graph_limits(graph)
    try:
        ordered, _ = validate_and_sort(graph)
        return {"valid": True, "execution_order": [n.id for n in ordered]}
    except GraphValidationError as exc:
        return {"valid": False, "error": redact_secrets(str(exc))}


def _strip_server_paths(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: _strip_server_paths(v)
            for k, v in value.items()
            if k != "file_path"
        }
    if isinstance(value, list):
        return [_strip_server_paths(item) for item in value]
    return value


def _sanitize_run_result_for_api(result: GraphRunResult) -> GraphRunResult:
    sanitized_results = {
        nid: res.model_copy(update={"outputs": _strip_server_paths(res.outputs)})
        for nid, res in result.results.items()
    }
    return result.model_copy(update={"results": sanitized_results})


@app.post("/api/graph/run", response_model=GraphRunResult)
def api_run_graph(
    graph: GraphSpec,
    bypass_cache: bool = Query(default=False),
) -> GraphRunResult:
    _enforce_graph_limits(graph)
    settings = get_settings()
    try:
        result = run_graph(graph, settings=settings, bypass_cache=bypass_cache)
        return _sanitize_run_result_for_api(result)
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=redact_secrets(str(exc)))


@app.post("/api/graph/run-stream")
async def api_run_graph_stream(
    graph: GraphSpec,
    bypass_cache: bool = Query(default=False),
) -> EventSourceResponse:
    _enforce_graph_limits(graph)
    settings = get_settings()
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def push_event(evt: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, _strip_server_paths(evt))

    def worker() -> None:
        try:
            result = run_graph(graph, settings=settings, progress_cb=push_event, bypass_cache=bypass_cache)
            push_event({"event": "complete", "result": _sanitize_run_result_for_api(result).model_dump()})
        except GraphValidationError as exc:
            push_event({"event": "error", "error": redact_secrets(str(exc))})
        except Exception as exc:  # noqa: BLE001
            msg = sanitize_error(exc, generic="Graph execution failed.")
            push_event({"event": "error", "error": msg})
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
        cache_root = settings.cache_dir.resolve()
        pcm_path = (cache_root / f"{wav_path.stem}.pcm16.wav").resolve()
        if cache_root not in pcm_path.parents:
            raise HTTPException(status_code=400, detail="Invalid artifact path")
        if not pcm_path.exists():
            arr, sr = load_audio(wav_path)
            save_playback_wav(pcm_path, arr, sr)
        return FileResponse(str(pcm_path), media_type="audio/wav", filename=f"{wav_path.stem}.wav")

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
    headers = {"Content-Disposition": f'attachment; filename="{wav_path.stem}.{ext}"'} if download else {}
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
    raw_ids = payload.get("artifact_ids")
    raw_labels = payload.get("labels")
    artifact_ids: list[str] = raw_ids if isinstance(raw_ids, list) else []
    labels: dict[str, str] = raw_labels if isinstance(raw_labels, dict) else {}
    if not artifact_ids:
        raise HTTPException(status_code=400, detail="No artifacts specified")
    if len(artifact_ids) > _MAX_EXPORT_ARTIFACTS:
        raise HTTPException(
            status_code=400,
            detail=f"Too many artifacts requested ({len(artifact_ids)} > {_MAX_EXPORT_ARTIFACTS}).",
        )
    deduped_ids: list[str] = []
    seen_ids: set[str] = set()
    for aid in artifact_ids:
        if not isinstance(aid, str) or aid in seen_ids:
            continue
        seen_ids.add(aid)
        deduped_ids.append(aid)
    if not deduped_ids:
        raise HTTPException(status_code=400, detail="No valid artifacts specified")

    # Closed on error below or in _stream_zip()'s finally block once streaming finishes.
    tmp_zip = tempfile.TemporaryFile()  # noqa: SIM115
    try:
        used_names: dict[str, int] = {}
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for aid in deduped_ids:
                try:
                    wav_path = _find_artifact_wav(aid)
                except HTTPException:
                    continue
                arr, sr = load_audio(wav_path)
                raw_label = str(labels.get(aid, aid))
                base = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_label).strip("_")[:64] or wav_path.stem
                count = used_names.get(base, 0) + 1
                used_names[base] = count
                entry = f"{base}.wav" if count == 1 else f"{base}_{count}.wav"
                with tempfile.TemporaryFile() as stem_tmp:
                    sf.write(
                        stem_tmp,
                        np.clip(ensure_stereo(arr), -1.0, 1.0),
                        sr,
                        format="WAV",
                        subtype="PCM_24",
                    )
                    stem_tmp.seek(0)
                    with zf.open(entry, "w") as zf_entry:
                        shutil.copyfileobj(stem_tmp, zf_entry, length=65536)
        tmp_zip.seek(0)
    except Exception:
        tmp_zip.close()
        raise

    def _stream_zip():
        try:
            while chunk := tmp_zip.read(65536):
                yield chunk
        finally:
            tmp_zip.close()

    return StreamingResponse(
        _stream_zip(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="prismaudio_stems.zip"'},
    )


@app.delete("/api/cache")
def api_clear_cache(x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    _require_admin_if_public(x_admin_token)
    settings = get_settings()
    cache_root = settings.cache_dir.resolve()
    removed = 0
    for p in cache_root.glob("*"):
        if p.is_symlink():
            continue
        try:
            resolved = p.resolve()
        except (OSError, ValueError):
            continue
        if cache_root in resolved.parents and resolved.is_file():
            resolved.unlink(missing_ok=True)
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
