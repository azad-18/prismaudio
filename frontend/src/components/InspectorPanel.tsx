import type { CSSProperties } from 'react';
import { Activity, Download, Headphones, Trash2, Wand2, Waves } from 'lucide-react';
import { artifactAudioUrl } from '../api/client';
import type {
  AudioArtifact,
  FixSuggestion,
  NodeExecutionResult,
  ParamSpec,
  PatchRegion,
  ProcessorSpec,
} from '../types/graph';

interface InspectorPanelProps {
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
}

export function InspectorPanel({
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
}: InspectorPanelProps) {
  if (!nodeId || !spec) {
    return (
      <aside className="flex h-full w-[294px] shrink-0 flex-col border-l border-white/[0.08] bg-[#0d1424] p-4">
        <div className="mt-8 text-center">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl border border-violet-400/25 bg-violet-500/10 shadow-[0_0_24px_rgba(124,58,237,0.18)]">
            <Waves className="h-5 w-5 text-violet-300" />
          </div>
          <h3 className="mt-3 text-sm font-semibold text-white">Select a Node</h3>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
            Click any node on the canvas to tune parameters, inspect its spectrogram, export WAV stems, or apply Auto-Fix suggestions.
          </p>
          <div className="mt-6 space-y-2 rounded-xl border border-white/[0.07] bg-[#080c16] p-3 text-left text-[10.5px] text-slate-400">
            <div className="text-[9.5px] font-semibold uppercase tracking-wider text-slate-500">
              Shortcuts
            </div>
            <div className="flex items-center justify-between">
              <span>Run Pipeline</span>
              <kbd className="mono rounded border border-white/[0.12] bg-white/[0.05] px-1.5 py-0.5 text-[9.5px] text-slate-200">⌘/Ctrl + ↵</kbd>
            </div>
            <div className="flex items-center justify-between">
              <span>Play / Stop A/B</span>
              <kbd className="mono rounded border border-white/[0.12] bg-white/[0.05] px-1.5 py-0.5 text-[9.5px] text-slate-200">Space</kbd>
            </div>
            <div className="flex items-center justify-between">
              <span>Paint Patch Mask</span>
              <span className="text-amber-300">Drag spectrogram</span>
            </div>
          </div>
        </div>
      </aside>
    );
  }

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
      const sliderStyle = {
        '--attr-min': min,
        '--attr-max': max,
        '--control-value': numVal,
        '--slider-fill-color': spec.color,
      } as CSSProperties;

      return (
        <div key={p.name} className="space-y-1">
          <div className="flex items-center justify-between text-[11px]">
            <label htmlFor={`param-${nodeId}-${p.name}`} className="font-medium text-slate-300">
              {p.label}
            </label>
            <span className="mono text-cyan-300">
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
            onChange={(e) => onChangeParam(nodeId, p.name, p.type === 'integer' ? parseInt(e.target.value, 10) : parseFloat(e.target.value))}
          />
        </div>
      );
    }

    if (p.type === 'boolean') {
      return (
        <label key={p.name} className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#141b26] px-2.5 py-2 text-xs text-slate-200 cursor-pointer">
          <span>{p.label}</span>
          <input
            type="checkbox"
            checked={Boolean(val)}
            onChange={(e) => onChangeParam(nodeId, p.name, e.target.checked)}
            className="h-4 w-4 accent-cyan-400"
          />
        </label>
      );
    }

    if (p.type === 'select') {
      return (
        <div key={p.name} className="space-y-1">
          <label htmlFor={`param-${nodeId}-${p.name}`} className="block text-[11px] font-medium text-slate-300">
            {p.label}
          </label>
          <select
            id={`param-${nodeId}-${p.name}`}
            value={String(val)}
            onChange={(e) => {
              const opt = p.options?.find((o) => String(o.value) === e.target.value);
              onChangeParam(nodeId, p.name, opt ? opt.value : e.target.value);
            }}
            className="w-full rounded-lg border border-slate-700 bg-[#0b1017] px-2.5 py-1.5 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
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
        <div key={p.name} className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/5 p-2.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-medium text-amber-300">Time-Freq Patches ({list.length})</span>
            <button
              type="button"
              onClick={() => onOpenPatchEditor(nodeId)}
              className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-200 hover:bg-amber-500/30"
            >
              Draw on Spectrogram
            </button>
          </div>
          {list.length === 0 ? (
            <div className="text-[10.5px] text-slate-400">No patches yet. Click above to drag boxes over bleed, coughs, or hum.</div>
          ) : (
            <div className="space-y-1.5 max-h-40 overflow-y-auto studio-scroll">
              {list.map((patch, idx) => (
                <div key={patch.id || idx} className="flex items-center justify-between rounded bg-[#0c1119] px-2 py-1 text-[10px] mono text-slate-300">
                  <div>
                    <span className="uppercase text-amber-300 mr-1.5">{patch.mode}</span>
                    {patch.t0.toFixed(1)}–{patch.t1.toFixed(1)}s · {Math.round(patch.f0)}–{Math.round(patch.f1)}Hz
                  </div>
                  <button
                    type="button"
                    aria-label="Remove patch"
                    onClick={() =>
                      onChangeParam(
                        nodeId,
                        p.name,
                        list.filter((_, i) => i !== idx)
                      )
                    }
                    className="text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="h-3 w-3" />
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
        <label htmlFor={`param-${nodeId}-${p.name}`} className="block text-[11px] font-medium text-slate-300">
          {p.label}
        </label>
        <input
          id={`param-${nodeId}-${p.name}`}
          type="text"
          value={String(val ?? '')}
          onChange={(e) => onChangeParam(nodeId, p.name, e.target.value)}
          className="mono w-full rounded-lg border border-slate-700 bg-[#0b1017] px-2.5 py-1.5 text-[11px] text-slate-100 focus:border-cyan-500 focus:outline-none"
        />
      </div>
    );
  };

  return (
    <aside className="flex h-full w-[294px] shrink-0 flex-col border-l border-white/[0.08] bg-[#0d1424]">
      <div className="flex items-start justify-between border-b border-white/[0.08] px-3.5 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-full"
              style={{ background: spec.color, boxShadow: `0 0 8px ${spec.color}88` }}
            />
            <h2 className="truncate text-sm font-semibold text-white">{nodeLabel || spec.label}</h2>
          </div>
          <p className="mt-1 text-[11px] leading-snug text-slate-400">{spec.description}</p>
        </div>
        <button
          type="button"
          onClick={() => onDeleteNode(nodeId)}
          title="Delete node"
          aria-label="Delete node"
          className="ml-2 rounded-lg p-1.5 text-slate-500 transition-ui hover:bg-rose-500/15 hover:text-rose-400"
        >
          <Trash2 className="h-4 w-4" />
        </button>
      </div>

      <div className="studio-scroll flex-1 overflow-y-auto p-3.5 space-y-4">
        {/* Parameters */}
        {spec.params.length > 0 && (
          <section className="space-y-3">
            <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
              Parameters
            </div>
            {spec.params.map(renderParam)}
          </section>
        )}

        {/* Audio Outputs */}
        {audioOutputs.length > 0 && (
          <section className="space-y-2 border-t border-white/[0.07] pt-3">
            <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
              Audio Outputs
            </div>
            {audioOutputs.map(({ port, art }) => (
              <div
                key={port}
                className="studio-card rounded-xl p-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold capitalize text-white">{port}</span>
                  <span className="mono text-[10px] text-emerald-300/90">
                    {art.lufs?.toFixed(1)} LU · {art.peak_db?.toFixed(1)} dB
                  </span>
                </div>
                <div className="mt-2 flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => onPlayArtifact(art)}
                    className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-[#22c55e]/18 px-2 py-1 text-[10.5px] font-semibold text-emerald-300 transition-ui hover:bg-[#22c55e]/28"
                  >
                    <Headphones className="h-3 w-3" />
                    Solo
                  </button>
                  <button
                    type="button"
                    onClick={() => onInspectAudio(art, `${nodeLabel || spec.label} · ${port}`, nodeId)}
                    className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-[#7c3aed]/20 px-2 py-1 text-[10.5px] font-semibold text-violet-200 transition-ui hover:bg-[#7c3aed]/32"
                  >
                    <Activity className="h-3 w-3" />
                    Spec
                  </button>
                  <a
                    href={artifactAudioUrl(art.artifact_id, true)}
                    download
                    aria-label={`Download ${port}`}
                    className="flex items-center justify-center rounded-lg border border-white/[0.1] bg-white/[0.04] p-1.5 text-slate-300 transition-ui hover:bg-white/[0.1] hover:text-white"
                  >
                    <Download className="h-3 w-3" />
                  </a>
                </div>
              </div>
            ))}
          </section>
        )}

        {/* Contextual Auto-Fix Suggestions */}
        {healthSuggestions.length > 0 && (
          <section className="space-y-2 border-t border-slate-800/80 pt-3">
            <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-emerald-400">
              <Wand2 className="h-3 w-3" />
              Auto-Fix Planner ({healthSuggestions.length})
            </div>
            {healthSuggestions.map((s) => (
              <div
                key={s.id}
                className="rounded-lg border border-slate-800 bg-[#141b26] p-2.5 space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-semibold text-slate-100">{s.title}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[9px] font-semibold uppercase ${
                      s.severity === 'critical'
                        ? 'bg-rose-500/20 text-rose-300'
                        : s.severity === 'warn'
                        ? 'bg-amber-500/20 text-amber-300'
                        : 'bg-cyan-500/20 text-cyan-300'
                    }`}
                  >
                    {s.metric_value}
                  </span>
                </div>
                <p className="text-[10.5px] leading-relaxed text-slate-400">{s.reason}</p>
                <button
                  type="button"
                  onClick={() => onApplyAutoFix(s, nodeId)}
                  className="w-full rounded-md bg-emerald-500/20 py-1 text-[10.5px] font-semibold text-emerald-200 transition hover:bg-emerald-500/30"
                >
                  + Insert Fix Node & Re-Run
                </button>
              </div>
            ))}
          </section>
        )}
      </div>
    </aside>
  );
}
