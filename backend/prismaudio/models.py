"""Pydantic models describing PrismAudio DAG graphs, processor schemas, diagnostics, and jobs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

PortType = Literal["audio", "stems", "analysis", "mask"]
EngineKind = Literal["dsp", "neural"]
CategoryType = Literal["source", "separate", "enhance", "surgical", "master", "transform", "analyze"]


class PortSpec(BaseModel):
    name: str
    label: str
    type: PortType
    required: bool = True
    description: str = ""


class ParamOption(BaseModel):
    label: str
    value: Any


class ParamSpec(BaseModel):
    name: str
    label: str
    type: Literal["number", "integer", "boolean", "select", "string", "patches"]
    default: Any
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str | None = None
    options: list[ParamOption] | None = None
    description: str = ""


class ProcessorSpec(BaseModel):
    type_id: str
    label: str
    category: CategoryType
    description: str
    engine_kind: EngineKind = "dsp"
    license: str = "MIT"
    requires_package: str | None = None
    available: bool = True
    unavailable_reason: str | None = None
    install_command: str | None = None
    inputs: list[PortSpec] = Field(default_factory=list)
    outputs: list[PortSpec] = Field(default_factory=list)
    params: list[ParamSpec] = Field(default_factory=list)
    color: str = "#06b6d4"


class PatchRegion(BaseModel):
    id: str
    t0: float = Field(ge=0.0)
    t1: float = Field(ge=0.0)
    f0: float = Field(ge=0.0)
    f1: float = Field(ge=0.0)
    gain_db: float = Field(default=-24.0, ge=-60.0, le=24.0)
    mode: Literal["attenuate", "isolate", "inpaint"] = "attenuate"
    feather: float = Field(default=0.25, ge=0.0, le=1.0)


class GraphNode(BaseModel):
    id: str
    type: str
    label: str | None = None
    position: dict[str, float] = Field(default_factory=lambda: {"x": 0.0, "y": 0.0})
    params: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    source_port: str
    target: str
    target_port: str


class GraphSpec(BaseModel):
    id: str = "untitled"
    name: str = "Untitled Pipeline"
    description: str = ""
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class AudioArtifact(BaseModel):
    artifact_id: str
    kind: Literal["audio"] = "audio"
    label: str = "audio"
    file_path: str
    sample_rate: int
    channels: int
    duration_sec: float
    lufs: float | None = None
    peak_db: float | None = None
    rms_db: float | None = None


class NodeExecutionResult(BaseModel):
    node_id: str
    node_type: str
    cache_key: str
    status: Literal["cached", "executed", "error"]
    elapsed_ms: float
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class FixSuggestion(BaseModel):
    id: str
    severity: Literal["info", "warn", "critical"]
    title: str
    reason: str
    metric_name: str
    metric_value: str
    recommended_node_type: str
    recommended_params: dict[str, Any] = Field(default_factory=dict)
    insert_after_node_id: str | None = None


class HealthReport(BaseModel):
    duration_sec: float
    sample_rate: int
    channels: int
    integrated_lufs: float
    true_peak_db: float
    rms_db: float
    crest_factor_db: float
    clipping_samples: int
    clipping_ratio_pct: float
    phase_correlation: float
    noise_floor_db: float
    estimated_snr_db: float
    spectral_flatness: float
    hum_detected_hz: float | None = None
    hum_peak_db: float | None = None
    click_events: int = 0
    health_score: int = Field(ge=0, le=100)
    grade: str
    suggestions: list[FixSuggestion] = Field(default_factory=list)


class GraphRunResult(BaseModel):
    run_id: str
    graph_id: str
    status: Literal["completed", "error"]
    total_elapsed_ms: float
    cache_hits: int
    executed_count: int
    results: dict[str, NodeExecutionResult] = Field(default_factory=dict)
    error: str | None = None
