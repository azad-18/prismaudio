import type { CSSProperties } from 'react';
import {
  Activity,
  Cpu,
  Download,
  Headphones,
  PanelRightClose,
  RotateCcw,
  Sliders,
  Sparkles,
  Trash2,
  Wand2,
  Zap,
} from 'lucide-react';
import { artifactAudioUrl } from '../api/client';
import {
  getCategoryAccent,
  type AudioArtifact,
  type FixSuggestion,
  type NodeExecutionResult,
  type ParamSpec,
  type PatchRegion,
  type ProcessorSpec,
} from '../types/graph';

interface InspectorPanelProps {
  width: number;
  nodeId: string | null;
  nodeLabel: string;
  params: Record<string, any>;
  spec: ProcessorSpec | null;
  result?: NodeExecutionResult;
  onChangeParam: (nodeId: string, name: string, value: any) => void;
  onDeleteNode: (nodeId: string) => void;
  onInspectAudio: (artifact: AudioArtifact, label: string, nodeId: string) => void;
  onPlayArtifact: (artifact: AudioArtifact) => void;
  onApplyAutoFix: (suggestion: FixSuggestion, healthNodeId: string) => void;
  onOpenPatchEditor: (nodeId: string) => void;
  onCollapse: () => void;
}

export function InspectorPanel({
  width,
  nodeId,
  nodeLabel,
  params,
  spec,
  result,
  onChangeParam,
  onDeleteNode,
  onInspectAudio,
  onPlayArtifact,
  onApplyAutoFix,
  onOpenPatchEditor,
  onCollapse,
}: InspectorPanelProps) {
  if (!nodeId || !spec) {
    return (
      <aside
        style={{ width }}
        aria-label="Module inspector"
        className="flex h-full shrink-0 flex-col bg-[#16181c]"
      >
        <div className="flex h-9 shrink-0 items-center justify-between border-b border-white/[0.07] bg-[#121417] px-3">
          <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
            <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
            Inspector
          </span>
          <button
            type="button"
            onClick={onCollapse}
            aria-label="Collapse inspector panel"
            title="Collapse inspector"
            className="flex h-6 w-6 items-center justify-center rounded text-[#9aa3b0] transition-ui hover:bg-white/[0.07] hover:text-[#f1f3f5]"
          >
            <PanelRightClose className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-1 flex-col justify-between p-4">
          <div className="mt-8 text-center">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-md border border-white/[0.09] bg-[#1c1f24]">
              <Sliders className="h-4 w-4 text-[#9aa3b0]" aria-hidden="true" />
            </div>
            <h2 className="mt-3 text-[13px] font-semibold text-[#f1f3f5]">No Module Selected</h2>
            <p className="mt-1.5 text-[11.5px] leading-relaxed text-[#9aa3b0]">
              Select any module on the DAG canvas to tune parameters, inspect its spectrogram, export WAV stems, or apply Auto-Fix nodes.
            </p>
          </div>

          <div className="hw-lcd space-y-2 rounded-md p-3 text-[10.5px] text-[#9ca4b0]">
            <div className="text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
              Keyboard Shortcuts
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Run Pipeline</span>
              <kbd className="mono rounded-sm border border-white/[0.12] bg-[#1c1f24] px-1.5 py-0.5 text-[9.5px] text-[#e6e9ed]">
                ⌘/Ctrl + ↵
              </kbd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Play / Stop A/B</span>
              <kbd className="mono rounded-sm border border-white/[0.12] bg-[#1c1f24] px-1.5 py-0.5 text-[9.5px] text-[#e6e9ed]">
                Space
              </kbd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Switch Dock Tab</span>
              <kbd className="mono rounded-sm border border-white/[0.12] bg-[#1c1f24] px-1.5 py-0.5 text-[9.5px] text-[#e6e9ed]">
                1 – 4
              </kbd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Delete Selected</span>
              <kbd className="mono rounded-sm border border-white/[0.12] bg-[#1c1f24] px-1.5 py-0.5 text-[9.5px] text-[#e6e9ed]">
                Del / ⌫
              </kbd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Reset Slider</span>
              <span className="mono text-[9.5px] text-[#f0a020]">Double-click label</span>
            </div>
          </div>
        </div>
      </aside>
    );
  }

  const accent = getCategoryAccent(spec.category, spec.available);
  const audioOutputs: Array<{ port: string; art: AudioArtifact }> = [];
  if (result?.outputs) {
    for (const [port, val] of Object.entries(result.outputs)) {
      if (val && val.kind === 'audio' && val.artifact_id) {
        audioOutputs.push({ port, art: val as AudioArtifact });
      }
    }
  }

  const healthSuggestions: FixSuggestion[] =
    result?.outputs?.report?.kind === 'health' ? result.outputs.report.suggestions || [] : [];

  const renderParam = (p: ParamSpec) => {
    const val = params[p.name] ?? p.default;

    if (p.type === 'number' || p.type === 'integer') {
      const min = p.min ?? 0;
      const max = p.max ?? 100;
      const step = p.step ?? (p.type === 'integer' ? 1 : 0.1);
      const numVal = Number(val);
      const isModified = Math.abs(numVal - Number(p.default)) > 0.0001;
      const sliderStyle = {
        '--attr-min': min,
        '--attr-max': max,
        '--control-value': numVal,
        '--slider-fill-color': accent,
      } as CSSProperties;

      return (
        <div key={p.name} className="space-y-1">
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <label
              htmlFor={`param-${nodeId}-${p.name}`}
              title="Double-click to reset to default"
              onDoubleClick={() => onChangeParam(nodeId, p.name, p.default)}
              className="flex cursor-pointer items-center gap-1.5 font-medium text-[#c5cbd3] select-none"
            >
              <span>{p.label}</span>
              {isModified && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    onChangeParam(nodeId, p.name, p.default);
                  }}
                  title={`Reset ${p.label} to ${p.default}`}
                  aria-label={`Reset ${p.label} to default`}
                  className="text-[#9aa3b0] hover:text-[#f0a020]"
                >
                  <RotateCcw className="h-2.5 w-2.5" aria-hidden="true" />
                </button>
              )}
            </label>
            <span className="mono hw-lcd rounded-sm px-1.5 py-[1px] text-[10px] text-[#e6e9ed]">
              {p.type === 'integer' ? Math.round(numVal) : numVal.toFixed(step < 0.1 ? 2 : 1)}
              {p.unit ? ` ${p.unit}` : ''}
            </span>
          </div>
          <input
            id={`param-${nodeId}-${p.name}`}
            type="range"
            className="prism-slider"
            style={sliderStyle}
            min={min}
            max={max}
            step={step}
            value={numVal}
            aria-valuetext={`${numVal}${p.unit ? ' ' + p.unit : ''}`}
            onChange={(e) =>
              onChangeParam(
                nodeId,
                p.name,
                p.type === 'integer' ? parseInt(e.target.value, 10) : parseFloat(e.target.value)
              )
            }
          />
        </div>
      );
    }

    if (p.type === 'boolean') {
      return (
        <label
          key={p.name}
          className="flex items-center justify-between gap-2 rounded-md border border-white/[0.06] bg-[#1c1f24] px-2.5 py-2 text-[11.5px] font-medium text-[#d5dae0] transition-ui hover:border-white/[0.12]"
        >
          <span>{p.label}</span>
          <input
            id={`param-${nodeId}-${p.name}`}
            name={`param-${nodeId}-${p.name}`}
            type="checkbox"
            checked={Boolean(val)}
            onChange={(e) => onChangeParam(nodeId, p.name, e.target.checked)}
            className="hw-switch"
          />
        </label>
      );
    }

    if (p.type === 'select') {
      return (
        <div key={p.name} className="space-y-1">
          <label
            htmlFor={`param-${nodeId}-${p.name}`}
            className="block text-[11px] font-medium text-[#c5cbd3]"
          >
            {p.label}
          </label>
          <select
            id={`param-${nodeId}-${p.name}`}
            value={String(val)}
            onChange={(e) => {
              const opt = p.options?.find((o) => String(o.value) === e.target.value);
              onChangeParam(nodeId, p.name, opt ? opt.value : e.target.value);
            }}
            className="hw-select hw-lcd w-full rounded-md px-2.5 py-1.5 text-[11.5px] text-[#f1f3f5] transition-ui focus:border-[#f0a020]/70"
          >
            {p.options?.map((o) => (
              <option key={String(o.value)} value={String(o.value)}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
      );
    }

    if (p.type === 'patches') {
      const list = (Array.isArray(val) ? val : []) as PatchRegion[];
      return (
        <div
          key={p.name}
          className="space-y-2 rounded-md border border-[#f0a020]/28 bg-[#f0a020]/[0.05] p-2.5"
        >
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="font-semibold text-[#f5b84d]">
              Patches ({list.length})
            </span>
            <button
              type="button"
              onClick={() => onOpenPatchEditor(nodeId)}
              className="rounded-sm border border-[#f0a020]/35 bg-[#f0a020]/15 px-2 py-0.5 text-[10px] font-semibold text-[#f5b84d] transition-ui hover:bg-[#f0a020]/25"
            >
              Draw on Spec
            </button>
          </div>
          {list.length === 0 ? (
            <div className="text-[10.5px] leading-snug text-[#9ca4b0]">
              No regions yet. Open the spectrogram to drag boxes over bleed, coughs, or hum.
            </div>
          ) : (
            <div className="studio-scroll max-h-40 space-y-1 overflow-y-auto">
              {list.map((patch, idx) => (
                <div
                  key={patch.id || idx}
                  className="hw-lcd flex items-center justify-between gap-2 rounded-sm px-2 py-1 text-[9.5px] mono text-[#c5cbd3]"
                >
                  <div className="truncate">
                    <span
                      className={`mr-1.5 font-semibold uppercase ${
                        patch.mode === 'isolate'
                          ? 'text-[#2ec4d6]'
                          : patch.mode === 'inpaint'
                          ? 'text-[#3ecf8e]'
                          : 'text-[#f0a020]'
                      }`}
                    >
                      {patch.mode.slice(0, 5)}
                    </span>
                    {patch.t0.toFixed(1)}–{patch.t1.toFixed(1)}s · {Math.round(patch.f0)}–
                    {Math.round(patch.f1)}Hz
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove patch ${idx + 1}`}
                    onClick={() =>
                      onChangeParam(
                        nodeId,
                        p.name,
                        list.filter((_, i) => i !== idx)
                      )
                    }
                    className="text-[#9aa3b0] hover:text-[#e5534b]"
                  >
                    <Trash2 className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      );
    }

    return (
      <div key={p.name} className="space-y-1">
        <label
          htmlFor={`param-${nodeId}-${p.name}`}
          className="block text-[11px] font-medium text-[#c5cbd3]"
        >
          {p.label}
        </label>
        <input
          id={`param-${nodeId}-${p.name}`}
          type="text"
          value={String(val ?? '')}
          onChange={(e) => onChangeParam(nodeId, p.name, e.target.value)}
          className="mono hw-lcd w-full rounded-md px-2.5 py-1.5 text-[11px] text-[#f1f3f5] focus:border-[#f0a020]/70"
        />
      </div>
    );
  };

  return (
    <aside
      style={{ width }}
      aria-label="Module inspector"
      className="flex h-full shrink-0 flex-col bg-[#16181c]"
    >
      {/* Top Bar */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-white/[0.07] bg-[#121417] px-3">
        <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
          <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
          Inspector
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => onDeleteNode(nodeId)}
            title="Delete node"
            aria-label="Delete node"
            className="flex h-6 w-6 items-center justify-center rounded text-[#9aa3b0] transition-ui hover:bg-[#e5534b]/15 hover:text-[#e5534b]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onCollapse}
            aria-label="Collapse inspector panel"
            title="Collapse inspector"
            className="flex h-6 w-6 items-center justify-center rounded text-[#9aa3b0] transition-ui hover:bg-white/[0.07] hover:text-[#f1f3f5]"
          >
            <PanelRightClose className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Selected Module Header */}
      <div className="relative border-b border-white/[0.07] bg-[#1b1e23] px-3.5 py-2.5 pl-4">
        <span
          className="absolute inset-y-0 left-0 w-[3px]"
          style={{ background: accent }}
          aria-hidden="true"
        />
        <h2 className="truncate text-[13px] font-semibold text-[#f1f3f5]">
          {nodeLabel || spec.label}
        </h2>
        <div className="mt-1 flex items-center gap-1.5 text-[9.5px] text-[#9aa3b0]">
          <span
            className="mono inline-flex items-center gap-1 rounded-sm border px-1 py-[1px] font-semibold uppercase"
            style={
              spec.engine_kind === 'neural'
                ? {
                    borderColor: 'rgba(240,160,32,0.32)',
                    background: 'rgba(240,160,32,0.1)',
                    color: '#f5b84d',
                  }
                : {
                    borderColor: 'rgba(46,196,214,0.28)',
                    background: 'rgba(46,196,214,0.09)',
                    color: '#5ad1df',
                  }
            }
          >
            {spec.engine_kind === 'neural' ? (
              <Sparkles className="h-2.5 w-2.5" aria-hidden="true" />
            ) : (
              <Cpu className="h-2.5 w-2.5" aria-hidden="true" />
            )}
            {spec.engine_kind}
          </span>
          <span className="mono uppercase">{spec.category}</span>
          <span aria-hidden="true">·</span>
          <span>{spec.license}</span>
        </div>
        <p className="mt-1.5 text-[11px] leading-snug text-[#9ca4b0]">{spec.description}</p>

        {result && (
          <div className="hw-lcd mono mt-2 flex items-center justify-between gap-2 rounded-sm px-2 py-1 text-[9.5px]">
            <span
              className={`inline-flex items-center gap-1 font-medium uppercase ${
                result.status === 'cached'
                  ? 'text-[#f0b44c]'
                  : result.status === 'executed'
                  ? 'text-[#5ad9a0]'
                  : 'text-[#f07a73]'
              }`}
            >
              {result.status === 'cached' && <Zap className="h-2.5 w-2.5" aria-hidden="true" />}
              {result.status}
              {result.status !== 'error' && ` · ${Math.round(result.elapsed_ms)}ms`}
            </span>
            <span className="truncate text-[#9aa3b0]" title={`SHA-256: ${result.cache_key}`}>
              #{result.cache_key.slice(0, 8)}
            </span>
          </div>
        )}
      </div>

      <div className="studio-scroll flex-1 overflow-y-auto p-3.5 space-y-4">
        {/* Parameters */}
        {spec.params.length > 0 && (
          <div className="space-y-3">
            <div className="text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
              Parameters
            </div>
            {spec.params.map(renderParam)}
          </div>
        )}

        {/* Audio Outputs */}
        {audioOutputs.length > 0 && (
          <div className="space-y-2 border-t border-white/[0.07] pt-3">
            <div className="text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
              Audio Outputs
            </div>
            {audioOutputs.map(({ port, art }) => (
              <div key={port} className="hw-module rounded-md p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-semibold capitalize text-[#f1f3f5]">
                    {port}
                  </span>
                  <span className="mono hw-lcd rounded-sm px-1.5 py-[1px] text-[9.5px] text-[#5ad9a0]">
                    {art.lufs?.toFixed(1)} LU · {art.peak_db?.toFixed(1)} dB
                  </span>
                </div>
                <div className="mt-2 flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => onPlayArtifact(art)}
                    className="flex flex-1 items-center justify-center gap-1 rounded-sm border border-[#3ecf8e]/30 bg-[#3ecf8e]/12 px-2 py-1 text-[10.5px] font-semibold text-[#5ad9a0] transition-ui hover:bg-[#3ecf8e]/22"
                  >
                    <Headphones className="h-3 w-3" aria-hidden="true" />
                    Solo
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      onInspectAudio(art, `${nodeLabel || spec.label} · ${port}`, nodeId)
                    }
                    className="flex flex-1 items-center justify-center gap-1 rounded-sm border border-[#2ec4d6]/30 bg-[#2ec4d6]/12 px-2 py-1 text-[10.5px] font-semibold text-[#5ad1df] transition-ui hover:bg-[#2ec4d6]/22"
                  >
                    <Activity className="h-3 w-3" aria-hidden="true" />
                    Spec
                  </button>
                  <a
                    href={artifactAudioUrl(art.artifact_id, true)}
                    download
                    aria-label={`Download ${port} WAV`}
                    title={`Download ${port} WAV`}
                    className="flex items-center justify-center rounded-sm border border-white/[0.1] bg-[#252930] p-1.5 text-[#aab2bd] transition-ui hover:border-white/[0.2] hover:text-[#f1f3f5]"
                  >
                    <Download className="h-3 w-3" aria-hidden="true" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Contextual Auto-Fix Suggestions */}
        {healthSuggestions.length > 0 && (
          <div className="space-y-2 border-t border-white/[0.07] pt-3">
            <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#3ecf8e]">
              <Wand2 className="h-3 w-3" aria-hidden="true" />
              Auto-Fix Planner ({healthSuggestions.length})
            </div>
            {healthSuggestions.map((s) => {
              const sevColor =
                s.severity === 'critical'
                  ? '#e5534b'
                  : s.severity === 'warn'
                  ? '#f0a020'
                  : '#2ec4d6';
              return (
                <div
                  key={s.id}
                  className="relative overflow-hidden rounded-md border border-white/[0.07] bg-[#1c1f24] p-2.5 pl-3 space-y-1.5"
                >
                  <span
                    className="absolute inset-y-0 left-0 w-[2.5px]"
                    style={{ background: sevColor }}
                    aria-hidden="true"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold text-[#f1f3f5]">{s.title}</span>
                    <span
                      className="mono rounded-sm px-1.5 py-[1px] text-[9px] font-semibold uppercase"
                      style={{
                        background: `${sevColor}22`,
                        color: sevColor,
                      }}
                    >
                      {s.metric_value}
                    </span>
                  </div>
                  <p className="text-[10.5px] leading-relaxed text-[#9ca4b0]">{s.reason}</p>
                  <button
                    type="button"
                    onClick={() => onApplyAutoFix(s, nodeId)}
                    className="w-full rounded-sm border border-[#3ecf8e]/30 bg-[#3ecf8e]/12 py-1 text-[10.5px] font-semibold text-[#5ad9a0] transition-ui hover:bg-[#3ecf8e]/22"
                  >
                    + Insert Fix Node & Re-Run
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
