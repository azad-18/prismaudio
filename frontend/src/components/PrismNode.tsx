import { memo } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { AlertCircle, CheckCircle2, Cpu, Loader2, Sparkles, Zap } from 'lucide-react';
import {
  PORT_COLORS,
  type NodeExecutionResult,
  type ProcessorSpec,
} from '../types/graph';

export interface PrismNodeData extends Record<string, unknown> {
  label: string;
  spec: ProcessorSpec;
  result?: NodeExecutionResult;
  running?: boolean;
  onSelect?: () => void;
}

function summarizeNodeResult(res?: NodeExecutionResult): string | null {
  if (!res || res.status === 'error') return null;
  const outs = res.outputs || {};
  if (outs.report?.kind === 'health') {
    const r = outs.report;
    return `Grade ${r.grade} (${r.health_score}) · ${r.integrated_lufs} LUFS`;
  }
  if (outs.report?.kind === 'bleed_xray') {
    const r = outs.report;
    return `Res ${r.residual_energy_pct}% · Bleed ${r.bleed_score}%`;
  }
  if (outs.report?.kind === 'music_info') {
    const r = outs.report;
    return `${r.bpm} BPM · ${r.key} (${r.camelot})`;
  }
  const firstAudio = Object.values(outs).find((v: any) => v && v.kind === 'audio') as any;
  if (firstAudio && typeof firstAudio.lufs === 'number') {
    return `${firstAudio.lufs.toFixed(1)} LUFS · ${firstAudio.duration_sec.toFixed(1)}s`;
  }
  return null;
}

export const PrismNode = memo(({ data, selected }: NodeProps) => {
  const nd = data as PrismNodeData;
  const { spec, result, running, label } = nd;
  const maxPorts = Math.max(spec.inputs.length, spec.outputs.length, 1);
  const summary = summarizeNodeResult(result);
  const accent = spec.available ? spec.color : '#64748b';

  return (
    <div
      className="relative min-w-[224px] max-w-[254px] rounded-2xl transition-ui"
      style={{
        background: selected
          ? 'linear-gradient(180deg, #1d2740 0%, #131b2e 100%)'
          : 'linear-gradient(180deg, rgba(25,33,52,0.96) 0%, rgba(15,23,42,0.98) 100%)',
        border: `1px solid ${selected ? accent : 'rgba(255,255,255,0.09)'}`,
        boxShadow: selected
          ? `0 0 0 1px ${accent}55, 0 0 24px ${accent}22, 0 16px 36px rgba(0,0,0,0.62)`
          : 'inset 0 1px 0 rgba(255,255,255,0.06), 0 10px 26px rgba(0,0,0,0.48)',
      }}
    >
      {/* Top Category Strip */}
      <div
        className="h-[3px] w-full rounded-t-2xl opacity-90"
        style={{ background: `linear-gradient(90deg, ${accent}, ${accent}66)` }}
      />

      {/* Header */}
      <div className="flex items-start justify-between gap-2 px-3 pt-2.5 pb-1.5">
        <div className="min-w-0">
          <div className="truncate text-[12px] font-semibold tracking-tight text-white leading-tight">
            {label || spec.label}
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-[9.5px] text-slate-400">
            <span
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-[1px] font-semibold uppercase tracking-wide"
              style={{
                background:
                  spec.engine_kind === 'neural'
                    ? 'rgba(124,58,237,0.22)'
                    : 'rgba(34,211,238,0.12)',
                color: spec.engine_kind === 'neural' ? '#ddd6fe' : '#67e8f9',
              }}
            >
              {spec.engine_kind === 'neural' ? (
                <Sparkles className="h-2.5 w-2.5 shrink-0" />
              ) : (
                <Cpu className="h-2.5 w-2.5 shrink-0" />
              )}
              {spec.engine_kind}
            </span>
            <span className="truncate text-slate-500">{spec.license}</span>
          </div>
        </div>

        {/* Status Pill */}
        {running ? (
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-violet-400" />
        ) : result?.status === 'cached' ? (
          <span
            title={`Cache hit (${result.cache_key})`}
            className="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-full border border-amber-400/25 bg-amber-500/12 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-300"
          >
            <Zap className="h-2.5 w-2.5 shrink-0" />
            Cached
          </span>
        ) : result?.status === 'executed' ? (
          <span
            title={`Executed in ${result.elapsed_ms} ms`}
            className="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-full border border-emerald-400/25 bg-emerald-500/12 px-1.5 py-0.5 text-[9.5px] font-semibold text-emerald-300"
          >
            <CheckCircle2 className="h-2.5 w-2.5 shrink-0" />
            {Math.round(result.elapsed_ms)}ms
          </span>
        ) : result?.status === 'error' ? (
          <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
        ) : null}
      </div>

      {/* Ports area */}
      <div
        className="relative px-3 py-2"
        style={{ minHeight: `${Math.max(30, maxPorts * 22)}px` }}
      >
        <div className="flex justify-between gap-4">
          <div className="flex flex-col gap-1.5">
            {spec.inputs.map((port) => (
              <div key={port.name} className="relative flex h-4 items-center">
                <Handle
                  type="target"
                  id={port.name}
                  position={Position.Left}
                  style={{
                    left: -17,
                    width: 11,
                    height: 11,
                    background: PORT_COLORS[port.type],
                    border: '2px solid #0b1020',
                    boxShadow: `0 0 8px ${PORT_COLORS[port.type]}66`,
                  }}
                />
                <span className="text-[10.5px] font-medium text-slate-300">{port.label}</span>
              </div>
            ))}
          </div>

          <div className="flex flex-col items-end gap-1.5">
            {spec.outputs.map((port) => (
              <div key={port.name} className="relative flex h-4 items-center justify-end">
                <span className="text-[10.5px] font-medium text-slate-300">{port.label}</span>
                <Handle
                  type="source"
                  id={port.name}
                  position={Position.Right}
                  style={{
                    right: -17,
                    width: 11,
                    height: 11,
                    background: PORT_COLORS[port.type],
                    border: '2px solid #0b1020',
                    boxShadow: `0 0 8px ${PORT_COLORS[port.type]}66`,
                  }}
                />
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Telemetry Footer */}
      {(summary || result?.error || !spec.available) && (
        <div className="rounded-b-2xl border-t border-white/[0.06] bg-black/25 px-3 py-1.5">
          {result?.error ? (
            <div className="truncate text-[10px] font-medium text-rose-300" title={result.error}>
              {result.error}
            </div>
          ) : !spec.available ? (
            <div className="text-[10px] text-violet-300/80">Optional pack · open Models</div>
          ) : (
            <div className="mono truncate text-[10px] font-medium text-emerald-300/95">
              {summary}
            </div>
          )}
        </div>
      )}
    </div>
  );
});

PrismNode.displayName = 'PrismNode';
