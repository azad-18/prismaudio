import { memo } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { AlertCircle, CheckCircle2, Cpu, Loader2, Sparkles, Zap } from 'lucide-react';
import {
  PORT_COLORS,
  getCategoryAccent,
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
    return `GRADE ${r.grade} (${r.health_score}) · ${r.integrated_lufs} LUFS`;
  }
  if (outs.report?.kind === 'bleed_xray') {
    const r = outs.report;
    return `RES ${r.residual_energy_pct}% · BLEED ${r.bleed_score}%`;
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
  const accent = getCategoryAccent(spec.category, spec.available);

  return (
    <div
      className="relative min-w-[232px] max-w-[264px] rounded-lg transition-ui"
      style={{
        background: selected ? '#21252c' : '#1a1d22',
        border: `1px solid ${selected ? '#f0a020' : 'rgba(255,255,255,0.1)'}`,
        boxShadow: selected
          ? '0 0 0 1px rgba(240,160,32,0.4), 0 12px 28px rgba(0,0,0,0.62)'
          : 'inset 0 1px 0 rgba(255,255,255,0.05), 0 6px 18px rgba(0,0,0,0.45)',
      }}
    >
      {/* Left-edge hardware rail */}
      <div
        className="pointer-events-none absolute inset-y-0 left-0 w-[3px] rounded-l-lg"
        style={{ background: accent }}
      />

      {/* Module Header Plate */}
      <div className="flex items-start justify-between gap-2 rounded-t-lg border-b border-white/[0.06] bg-[#20242a] pl-3.5 pr-2.5 py-2">
        <div className="min-w-0">
          <div className="truncate text-[12px] font-semibold tracking-tight text-[#f1f3f5] leading-snug">
            {label || spec.label}
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-[9px] text-[#848d9a]">
            <span
              className="mono inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-sm border px-1 py-[1px] font-semibold uppercase tracking-wider"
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
                <Sparkles className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
              ) : (
                <Cpu className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
              )}
              {spec.engine_kind === 'neural' ? 'AI' : 'DSP'}
            </span>
            <span className="mono uppercase tracking-wider text-[#737c89]">{spec.category}</span>
            <span aria-hidden="true" className="text-[#4a515c]">·</span>
            <span className="truncate text-[#848d9a]">{spec.license}</span>
          </div>
        </div>

        {/* Status LED Badge */}
        {running ? (
          <span className="inline-flex shrink-0 items-center gap-1 rounded-sm border border-[#f0a020]/35 bg-[#f0a020]/12 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-[#f5b84d]">
            <Loader2 className="h-2.5 w-2.5 animate-spin" aria-hidden="true" />
            Run
          </span>
        ) : result?.status === 'cached' ? (
          <span
            title={`Cache hit (${result.cache_key})`}
            className="mono inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-sm border border-[#f0a020]/25 bg-[#f0a020]/10 px-1.5 py-0.5 text-[9px] font-medium text-[#f0b44c]"
          >
            <Zap className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
            HIT
          </span>
        ) : result?.status === 'executed' ? (
          <span
            title={`Executed in ${result.elapsed_ms} ms`}
            className="mono inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-sm border border-[#3ecf8e]/28 bg-[#3ecf8e]/10 px-1.5 py-0.5 text-[9px] font-medium text-[#5ad9a0]"
          >
            <CheckCircle2 className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
            {Math.round(result.elapsed_ms)}ms
          </span>
        ) : result?.status === 'error' ? (
          <span className="mono inline-flex shrink-0 items-center gap-0.5 rounded-sm border border-[#e5534b]/40 bg-[#e5534b]/15 px-1.5 py-0.5 text-[9px] font-semibold text-[#f07a73]">
            <AlertCircle className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
            ERR
          </span>
        ) : (
          <span
            className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-white/15"
            aria-hidden="true"
          />
        )}
      </div>

      {/* Signal Jack I/O Matrix */}
      <div
        className="relative pl-3.5 pr-3 py-2"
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
                    left: -19,
                    width: 10,
                    height: 10,
                    borderRadius: 3,
                    background: PORT_COLORS[port.type],
                    border: '2px solid #0d0e10',
                    boxShadow: `0 0 0 1px rgba(255,255,255,0.2)`,
                  }}
                />
                <span className="text-[10.5px] font-medium text-[#c5cbd3]">{port.label}</span>
              </div>
            ))}
          </div>

          <div className="flex flex-col items-end gap-1.5">
            {spec.outputs.map((port) => (
              <div key={port.name} className="relative flex h-4 items-center justify-end">
                <span className="text-[10.5px] font-medium text-[#c5cbd3]">{port.label}</span>
                <Handle
                  type="source"
                  id={port.name}
                  position={Position.Right}
                  style={{
                    right: -17,
                    width: 10,
                    height: 10,
                    borderRadius: 3,
                    background: PORT_COLORS[port.type],
                    border: '2px solid #0d0e10',
                    boxShadow: `0 0 0 1px rgba(255,255,255,0.2)`,
                  }}
                />
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Recessed LCD Telemetry Footer */}
      {(summary || result?.error || !spec.available) && (
        <div className="rounded-b-lg border-t border-white/[0.06] bg-[#111316] pl-3.5 pr-2.5 py-1.5">
          {result?.error ? (
            <div className="truncate mono text-[9.5px] font-medium text-[#f07a73]" title={result.error}>
              {result.error}
            </div>
          ) : !spec.available ? (
            <div className="mono text-[9.5px] text-[#f0b44c]/85">OPTIONAL PACK · OPEN MODELS</div>
          ) : (
            <div className="mono truncate text-[9.5px] font-medium text-[#5ad9a0]">
              {summary}
            </div>
          )}
        </div>
      )}
    </div>
  );
});

PrismNode.displayName = 'PrismNode';
