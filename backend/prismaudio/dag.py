"""Topological DAG compiler, cycle checker, content-addressed SHA-256 cache, and runner."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import time
import uuid
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import ENGINE_VERSION
from .config import Settings, redact_secrets, sanitize_error
from .models import (
    GraphEdge,
    GraphNode,
    GraphRunResult,
    GraphSpec,
    NodeExecutionResult,
)
from .processors.source import resolve_upload_sha256
from .registry import ProcessContext, registry

logger = logging.getLogger(__name__)
_CACHE_KEY_RE = re.compile(r"^[0-9a-f]{24}$")


class GraphValidationError(ValueError):
    """Raised when a DAG contains cycles, unknown processors, or invalid port wiring."""


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _hash_value(val: Any) -> Any:
    if isinstance(val, dict):
        if val.get("kind") == "audio" and "artifact_id" in val:
            return {"audio": val["artifact_id"]}
        if val.get("kind") == "stems" and "items" in val:
            return {"stems": {k: _hash_value(v) for k, v in sorted(val["items"].items())}}
        return {k: _hash_value(v) for k, v in sorted(val.items())}
    if isinstance(val, list):
        return [_hash_value(x) for x in val]
    return val


def compute_cache_key(
    node_type: str,
    resolved_params: dict[str, Any],
    input_port_values: dict[str, Any],
    engine_version: str = ENGINE_VERSION,
) -> str:
    payload = {
        "engine_version": engine_version,
        "node_type": node_type,
        "params": resolved_params,
        "inputs": {k: _hash_value(v) for k, v in sorted(input_port_values.items())},
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()[:24]


def validate_and_sort(graph: GraphSpec) -> tuple[list[GraphNode], dict[str, list[GraphEdge]]]:
    """Validate nodes, edges, and return topologically ordered nodes plus incoming edges per node."""
    node_map: dict[str, GraphNode] = {}
    for node in graph.nodes:
        if node.id in node_map:
            raise GraphValidationError(f"Duplicate node id: {node.id}")
        if not registry.has(node.type):
            raise GraphValidationError(f"Unknown processor type '{node.type}' on node '{node.id}'")
        node_map[node.id] = node

    incoming: dict[str, list[GraphEdge]] = {n.id: [] for n in graph.nodes}
    outgoing: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    in_degree: dict[str, int] = {n.id: 0 for n in graph.nodes}

    for edge in graph.edges:
        if edge.source not in node_map:
            raise GraphValidationError(f"Edge '{edge.id}' references missing source node '{edge.source}'")
        if edge.target not in node_map:
            raise GraphValidationError(f"Edge '{edge.id}' references missing target node '{edge.target}'")
        if edge.source == edge.target:
            raise GraphValidationError(f"Self-loop detected on node '{edge.source}'")

        src_spec = registry.get(node_map[edge.source].type).spec
        dst_spec = registry.get(node_map[edge.target].type).spec
        src_port = next((p for p in src_spec.outputs if p.name == edge.source_port), None)
        dst_port = next((p for p in dst_spec.inputs if p.name == edge.target_port), None)
        if src_port is None:
            raise GraphValidationError(
                f"Edge '{edge.id}': node '{edge.source}' ({src_spec.type_id}) has no output port '{edge.source_port}'"
            )
        if dst_port is None:
            raise GraphValidationError(
                f"Edge '{edge.id}': node '{edge.target}' ({dst_spec.type_id}) has no input port '{edge.target_port}'"
            )
        if src_port.type != dst_port.type:
            raise GraphValidationError(
                f"Edge '{edge.id}': port type mismatch {src_port.type} -> {dst_port.type}"
            )

        incoming[edge.target].append(edge)
        outgoing[edge.source].append(edge.target)
        in_degree[edge.target] += 1

    queue = deque([nid for nid, deg in in_degree.items() if deg == 0])
    ordered: list[GraphNode] = []
    while queue:
        nid = queue.popleft()
        ordered.append(node_map[nid])
        for nxt in outgoing[nid]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(ordered) != len(graph.nodes):
        raise GraphValidationError("Graph contains a cycle and cannot be executed as a DAG")

    return ordered, incoming


def _outputs_exist_on_disk(outputs: dict[str, Any], cache_root: Path | None = None) -> bool:
    resolved_root = cache_root.resolve() if cache_root is not None else None

    def _is_valid_file(raw_path: Any) -> bool:
        if not raw_path or not isinstance(raw_path, str):
            return False
        try:
            resolved = Path(raw_path).resolve()
        except (OSError, ValueError):
            return False
        if resolved_root is not None and resolved_root not in resolved.parents:
            return False
        return resolved.is_file()

    for val in outputs.values():
        if isinstance(val, dict):
            if val.get("kind") == "audio":
                if not _is_valid_file(val.get("file_path")):
                    return False
            elif val.get("kind") == "stems":
                for item in val.get("items", {}).values():
                    if not isinstance(item, dict) or not _is_valid_file(item.get("file_path")):
                        return False
    return True


def _serialize_outputs(outputs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in outputs.items():
        if hasattr(v, "model_dump"):
            out[k] = v.model_dump()
        else:
            out[k] = v
    return out


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent),
            prefix=f".{path.stem}.",
            suffix=".tmp",
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_f:
            json.dump(data, tmp_f, indent=2)
            tmp_f.flush()
            os.fsync(tmp_f.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


ProgressCallback = Callable[[dict[str, Any]], None]


def run_graph(
    graph: GraphSpec,
    settings: Settings,
    progress_cb: ProgressCallback | None = None,
    bypass_cache: bool = False,
) -> GraphRunResult:
    """Validate and execute a DAG with SHA-256 content-addressed node caching."""
    run_id = uuid.uuid4().hex[:12]
    start_total = time.perf_counter()

    ordered, incoming = validate_and_sort(graph)
    results: dict[str, NodeExecutionResult] = {}
    node_outputs: dict[str, dict[str, Any]] = {}
    cache_hits = 0
    executed_count = 0

    for idx, node in enumerate(ordered):
        proc = registry.get(node.type)
        resolved_params = proc.resolve_params(node.params)

        # Gather upstream port values
        input_values: dict[str, Any] = {}
        for edge in incoming[node.id]:
            src_outs = node_outputs.get(edge.source, {})
            if edge.source_port in src_outs:
                input_values[edge.target_port] = src_outs[edge.source_port]

        # Enforce required ports
        missing = [
            p.name
            for p in proc.spec.inputs
            if p.required and p.name not in input_values
        ]
        if missing:
            err = redact_secrets(
                f"Node '{node.id}' ({node.type}) missing required inputs: {', '.join(missing)}"
            )
            res = NodeExecutionResult(
                node_id=node.id,
                node_type=node.type,
                cache_key="",
                status="error",
                elapsed_ms=0.0,
                error=err,
            )
            results[node.id] = res
            if progress_cb:
                progress_cb({"event": "node", "run_id": run_id, "index": idx, "total": len(ordered), **res.model_dump()})
            return GraphRunResult(
                run_id=run_id,
                graph_id=graph.id,
                status="error",
                total_elapsed_ms=round((time.perf_counter() - start_total) * 1000.0, 2),
                cache_hits=cache_hits,
                executed_count=executed_count,
                results=results,
                error=err,
            )

        # Allow audio source nodes to include actual file hash in cache key for safety
        cache_inputs = dict(input_values)
        if node.type == "audio_input":
            file_id = str(resolved_params.get("file_id") or "").strip()
            if file_id:
                try:
                    actual_hash = resolve_upload_sha256(settings.uploads_dir, file_id)
                    resolved_params = {**resolved_params, "file_hash": actual_hash}
                    cache_inputs["_upload_sha256"] = actual_hash
                except (ValueError, FileNotFoundError, OSError):
                    # Let node execution fail cleanly via sanitize_error.
                    pass
        cache_key = compute_cache_key(node.type, resolved_params, cache_inputs)
        if not _CACHE_KEY_RE.fullmatch(cache_key):
            raise GraphValidationError("Invalid cache key generated.")
        cache_root = settings.cache_dir.resolve()
        meta_path = (cache_root / f"{cache_key}.meta.json").resolve()
        if cache_root not in meta_path.parents:
            raise GraphValidationError("Cache path escapes cache directory.")

        if progress_cb:
            progress_cb(
                {
                    "event": "node_start",
                    "run_id": run_id,
                    "node_id": node.id,
                    "node_type": node.type,
                    "index": idx,
                    "total": len(ordered),
                }
            )

        t0 = time.perf_counter()
        if not bypass_cache and meta_path.is_file() and not meta_path.is_symlink():
            try:
                cached = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(cached, dict) and _outputs_exist_on_disk(cached, cache_root=cache_root):
                    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                    node_outputs[node.id] = cached
                    res = NodeExecutionResult(
                        node_id=node.id,
                        node_type=node.type,
                        cache_key=cache_key,
                        status="cached",
                        elapsed_ms=elapsed,
                        outputs=cached,
                    )
                    results[node.id] = res
                    cache_hits += 1
                    if progress_cb:
                        progress_cb({"event": "node", "run_id": run_id, "index": idx, "total": len(ordered), **res.model_dump()})
                    continue
            except Exception as exc:  # noqa: BLE001
                logger.debug("Ignoring unreadable cache entry %s: %s", cache_key, exc)

        # Execute node
        try:
            if not proc.spec.available:
                raise RuntimeError(
                    proc.spec.unavailable_reason
                    or f"Processor '{proc.spec.label}' is unavailable. Install with: {proc.spec.install_command}"
                )
            ctx = ProcessContext(
                node_id=node.id,
                cache_dir=settings.cache_dir,
                settings=settings,
                cache_key=cache_key,
            )
            raw_outputs = proc.run(input_values, resolved_params, ctx)
            outputs = _serialize_outputs(raw_outputs)
            _atomic_write_json(meta_path, outputs)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            node_outputs[node.id] = outputs
            res = NodeExecutionResult(
                node_id=node.id,
                node_type=node.type,
                cache_key=cache_key,
                status="executed",
                elapsed_ms=elapsed,
                outputs=outputs,
            )
            results[node.id] = res
            executed_count += 1
            if progress_cb:
                progress_cb({"event": "node", "run_id": run_id, "index": idx, "total": len(ordered), **res.model_dump()})
        except Exception as exc:  # noqa: BLE001
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            err = sanitize_error(exc, generic="Node execution failed.")
            res = NodeExecutionResult(
                node_id=node.id,
                node_type=node.type,
                cache_key=cache_key,
                status="error",
                elapsed_ms=elapsed,
                error=err,
            )
            results[node.id] = res
            if progress_cb:
                progress_cb({"event": "node", "run_id": run_id, "index": idx, "total": len(ordered), **res.model_dump()})
            return GraphRunResult(
                run_id=run_id,
                graph_id=graph.id,
                status="error",
                total_elapsed_ms=round((time.perf_counter() - start_total) * 1000.0, 2),
                cache_hits=cache_hits,
                executed_count=executed_count,
                results=results,
                error=err,
            )

    return GraphRunResult(
        run_id=run_id,
        graph_id=graph.id,
        status="completed",
        total_elapsed_ms=round((time.perf_counter() - start_total) * 1000.0, 2),
        cache_hits=cache_hits,
        executed_count=executed_count,
        results=results,
    )
