import { AlertTriangle, CheckCircle2, ShieldCheck, Wand2 } from 'lucide-react';
import type { BleedXRayReport, FixSuggestion, HealthReport, MusicInfoReport } from '../types/graph';

interface HealthPanelProps {
  beforeHealth: HealthReport | null;
  afterHealth: HealthReport | null;
  musicInfo: MusicInfoReport | null;
  healthNodeId: string | null;
  onApplyAutoFix: (s: FixSuggestion, healthNodeId: string) => void;
}

function RadialGauge({
  value,
  grade,
  color,
  size = 68,
  showValue = true,
}: {
  value: number;
  grade: string;
  color: string;
  size?: number;
  showValue?: boolean;
}) {
  const stroke = 6;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, value));
  const offset = c - (clamped / 100) * c;

  return (
    <div className="relative flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="rgba(148,163,184,0.16)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={offset}
          style={{ filter: `drop-shadow(0 0 6px ${color}66)`, transition: 'stroke-dashoffset 450ms ease' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center leading-none">
        <span className={`mono font-bold ${showValue ? 'text-lg' : 'text-xs'}`} style={{ color }}>
          {grade}
        </span>
        {showValue && <span className="mono mt-0.5 text-[9.5px] text-slate-300">{clamped}</span>}
      </div>
    </div>
  );
}

export function HealthPanel({
  beforeHealth,
  afterHealth,
  musicInfo,
  healthNodeId,
  onApplyAutoFix,
}: HealthPanelProps) {
  const active = afterHealth || beforeHealth;
  if (!active) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-xs text-slate-400">
        Connect a Signal Health Scorecard node and run the pipeline to inspect objective audio diagnostics and Auto-Fix plans.
      </div>
    );
  }

  const gaugeColor =
    active.health_score >= 85
      ? '#22c55e'
      : active.health_score >= 65
      ? '#f59e0b'
      : '#ef4444';

  const fmtDelta = (a?: number, b?: number, suffix = '') => {
    if (a == null || b == null) return null;
    const d = b - a;
    if (Math.abs(d) < 0.05) return null;
    return `${d > 0 ? '+' : ''}${d.toFixed(1)}${suffix}`;
  };

  return (
    <div className="studio-scroll flex h-full items-stretch gap-3 overflow-x-auto px-3 py-2.5">
      {/* Radial Health Gauge */}
      <div className="studio-card flex w-[124px] shrink-0 flex-col items-center justify-center rounded-xl p-2">
        <div className="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-400">
          {afterHealth && beforeHealth ? 'Output Health' : 'Health Score'}
        </div>
        <div className="mt-1.5">
          <RadialGauge value={active.health_score} grade={active.grade} color={gaugeColor} size={66} />
        </div>
        {beforeHealth && afterHealth && (
          <div className="mono mt-1 text-[9.5px] font-medium text-emerald-300">
            {beforeHealth.grade}({beforeHealth.health_score}) → {afterHealth.grade}({afterHealth.health_score})
          </div>
        )}
        {musicInfo && (
          <div className="mono mt-1.5 whitespace-nowrap rounded-md border border-violet-400/25 bg-violet-500/15 px-1.5 py-0.5 text-[9px] text-violet-200">
            {musicInfo.bpm} BPM · {musicInfo.camelot}
          </div>
        )}
      </div>

      {/* 2x3 Metric Cards */}
      <div className="grid shrink-0 grid-cols-2 gap-1.5 content-center">
        {[
          {
            label: 'LUFS',
            val: `${active.integrated_lufs.toFixed(1)}`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.integrated_lufs, afterHealth.integrated_lufs, ' LU')
                : null,
          },
          {
            label: 'Peak',
            val: `${active.true_peak_db.toFixed(1)} dB`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.true_peak_db, afterHealth.true_peak_db, ' dB')
                : null,
          },
          {
            label: 'SNR',
            val: `${active.estimated_snr_db.toFixed(1)} dB`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.estimated_snr_db, afterHealth.estimated_snr_db, ' dB')
                : null,
          },
          {
            label: 'Clips',
            val: `${active.clipping_samples}`,
            delta:
              beforeHealth && afterHealth && beforeHealth.clipping_samples !== afterHealth.clipping_samples
                ? `${beforeHealth.clipping_samples}→${afterHealth.clipping_samples}`
                : 'Clean',
          },
          {
            label: 'Phase',
            val: active.phase_correlation.toFixed(2),
            delta: active.phase_correlation < 0 ? 'Risk' : 'OK',
          },
          {
            label: 'Hum',
            val: active.hum_detected_hz ? `${active.hum_detected_hz}Hz` : `${active.click_events} clk`,
            delta: active.hum_detected_hz ? 'Resid' : 'Clean',
          },
        ].map((m) => (
          <div
            key={m.label}
            className="w-[108px] rounded-lg border border-white/[0.07] bg-[#131b2e]/90 px-2.5 py-1.5"
          >
            <div className="flex items-center justify-between gap-1 whitespace-nowrap text-[8.5px] font-semibold uppercase tracking-wider text-slate-400">
              <span>{m.label}</span>
              {m.delta && <span className="mono normal-case text-emerald-300">{m.delta}</span>}
            </div>
            <div className="mono mt-0.5 whitespace-nowrap text-[11.5px] font-semibold text-white">{m.val}</div>
          </div>
        ))}
      </div>

      {/* Auto-Fix Suggestions */}
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-1.5">
        <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.09em] text-emerald-400">
          <Wand2 className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">
            {beforeHealth ? 'Input Auto-Fix Plan' : 'Auto-Fix Plan'}
          </span>
        </div>
        {(beforeHealth?.suggestions || active.suggestions).length === 0 ? (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-400/25 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            Signal looks clean — no repair nodes needed.
          </div>
        ) : (
          <div className="studio-scroll flex gap-2 overflow-x-auto pb-1">
            {(beforeHealth?.suggestions || active.suggestions).slice(0, 4).map((s) => (
              <div
                key={s.id}
                className="studio-card flex w-[188px] shrink-0 flex-col justify-between rounded-xl p-2.5 transition-ui hover:border-violet-400/35"
              >
                <div>
                  <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-white">
                    <AlertTriangle
                      className={`h-3.5 w-3.5 shrink-0 ${
                        s.severity === 'critical'
                          ? 'text-rose-400'
                          : s.severity === 'warn'
                          ? 'text-amber-400'
                          : 'text-cyan-400'
                      }`}
                    />
                    <span className="truncate">{s.title}</span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[9.5px] leading-snug text-slate-400">
                    {s.reason}
                  </p>
                </div>
                {healthNodeId && (
                  <button
                    type="button"
                    onClick={() => onApplyAutoFix(s, healthNodeId)}
                    className="mt-2 rounded-lg bg-[#22c55e]/18 px-2 py-1 text-[10px] font-semibold text-emerald-300 ring-1 ring-inset ring-emerald-400/30 transition-ui hover:bg-[#22c55e]/28"
                  >
                    + Apply Fix Node
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function BleedXRayPanel({ xray }: { xray: BleedXRayReport | null }) {
  if (!xray) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-xs text-slate-400">
        Run a pipeline with a Bleed X-Ray Verifier node to audit energy conservation and cross-stem bleed.
      </div>
    );
  }

  const conservedPct = Math.max(0, Math.min(100, 100 - xray.residual_energy_pct));

  return (
    <div className="studio-scroll flex h-full items-center gap-3 overflow-x-auto px-3 py-2.5">
      {/* Conservation Gauge */}
      <div className="studio-card flex w-[184px] shrink-0 items-center gap-3 rounded-xl p-3">
        <RadialGauge
          value={conservedPct}
          grade={xray.energy_conserved ? '100%' : `${Math.round(conservedPct)}%`}
          color={xray.energy_conserved ? '#22c55e' : '#f59e0b'}
          size={62}
          showValue={false}
        />
        <div className="min-w-0">
          <div className="flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-wider text-slate-400">
            <ShieldCheck
              className={`h-3 w-3 shrink-0 ${xray.energy_conserved ? 'text-emerald-400' : 'text-amber-400'}`}
            />
            Sum Check
          </div>
          <div className="mono mt-1 text-[10px] text-slate-200">
            Res: {xray.residual_energy_pct.toFixed(4)}%
          </div>
          <div className="mono mt-0.5 text-[10px] text-violet-300">
            Bleed: {xray.bleed_score}%
          </div>
        </div>
      </div>

      {/* Stem Energy Share */}
      <div className="studio-card flex w-[230px] shrink-0 flex-col gap-1.5 rounded-xl p-3">
        <div className="text-[9.5px] font-semibold uppercase tracking-[0.09em] text-slate-400">
          Stem Energy Share
        </div>
        {xray.stem_names.map((name) => {
          const pct = xray.energy_share_pct[name] ?? 0;
          return (
            <div key={name} className="space-y-0.5">
              <div className="flex justify-between text-[10.5px]">
                <span className="capitalize text-slate-200">{name}</span>
                <span className="mono text-emerald-300">{pct.toFixed(1)}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.08]">
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${Math.min(100, pct)}%`,
                    background: 'linear-gradient(90deg, #7c3aed 0%, #6366f1 55%, #22c55e 100%)',
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* Pairwise Spectral Overlap Table */}
      <div className="studio-card shrink-0 rounded-xl p-3">
        <div className="mb-1.5 text-[9.5px] font-semibold uppercase tracking-[0.09em] text-slate-400">
          Pairwise Cross-Bleed Correlation
        </div>
        <table className="mono border-separate border-spacing-1 text-[10px]">
          <thead>
            <tr>
              <th />
              {xray.stem_names.map((n) => (
                <th key={n} className="px-1.5 font-medium capitalize text-slate-400">
                  {n.slice(0, 4)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {xray.stem_names.map((a) => (
              <tr key={a}>
                <td className="pr-1.5 capitalize text-slate-400">{a.slice(0, 4)}</td>
                {xray.stem_names.map((b) => {
                  const v = xray.pairwise_similarity[a]?.[b] ?? 0;
                  const self = a === b;
                  return (
                    <td
                      key={b}
                      className="rounded-md px-2 py-0.5 text-center"
                      style={{
                        background: self
                          ? 'rgba(124,58,237,0.22)'
                          : `rgba(239,68,68,${Math.min(0.62, v * 0.68)})`,
                        color: self ? '#ddd6fe' : '#f8fafc',
                      }}
                    >
                      {v.toFixed(2)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
