import { AlertTriangle, CheckCircle2, ShieldCheck, Wand2 } from 'lucide-react';
import {
  STEM_COLORS,
  type BleedXRayReport,
  type FixSuggestion,
  type HealthReport,
  type MusicInfoReport,
} from '../types/graph';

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
  size = 66,
  showValue = true,
}: {
  value: number;
  grade: string;
  color: string;
  size?: number;
  showValue?: boolean;
}) {
  const stroke = 5;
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
          stroke="rgba(255,255,255,0.09)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="butt"
          strokeDasharray={c}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 380ms ease' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center leading-none">
        <span className={`mono font-bold ${showValue ? 'text-lg' : 'text-[11px]'}`} style={{ color }}>
          {grade}
        </span>
        {showValue && <span className="mono mt-0.5 text-[9.5px] text-[#c5cbd3]">{clamped}</span>}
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
      <div className="flex h-full items-center justify-center px-4 text-center text-[11.5px] text-[#9aa3b0]">
        Connect a Signal Health Scorecard module and run the pipeline to inspect diagnostics and Auto-Fix plans.
      </div>
    );
  }

  const gaugeColor =
    active.health_score >= 85
      ? '#3ecf8e'
      : active.health_score >= 65
      ? '#f0a020'
      : '#e5534b';

  const fmtDelta = (a?: number, b?: number, suffix = '') => {
    if (a == null || b == null) return null;
    const d = b - a;
    if (Math.abs(d) < 0.05) return null;
    return `${d > 0 ? '+' : ''}${d.toFixed(1)}${suffix}`;
  };

  const suggestions = beforeHealth?.suggestions || active.suggestions;

  return (
    <div className="studio-scroll flex h-full items-stretch gap-2 overflow-x-auto px-3 py-2.5">
      {/* Radial Health Gauge */}
      <div className="hw-module flex w-[118px] shrink-0 flex-col items-center justify-center rounded-md p-2">
        <div className="text-[9px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
          {afterHealth && beforeHealth ? 'Output Health' : 'Health Score'}
        </div>
        <div className="mt-1.5">
          <RadialGauge value={active.health_score} grade={active.grade} color={gaugeColor} size={64} />
        </div>
        {beforeHealth && afterHealth && (
          <div className="mono mt-1 text-[9.5px] font-medium text-[#5ad9a0]">
            {beforeHealth.grade}({beforeHealth.health_score}) → {afterHealth.grade}({afterHealth.health_score})
          </div>
        )}
        {musicInfo && (
          <div className="mono hw-lcd mt-1.5 whitespace-nowrap rounded-sm px-1.5 py-0.5 text-[9px] text-[#2ec4d6]">
            {musicInfo.bpm} BPM · {musicInfo.camelot}
          </div>
        )}
      </div>

      {/* 2x3 LCD Metric Grid */}
      <div className="grid shrink-0 grid-cols-2 gap-1.5 content-center">
        {[
          {
            label: 'LUFS',
            val: `${active.integrated_lufs.toFixed(1)}`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.integrated_lufs, afterHealth.integrated_lufs, ' LU')
                : null,
            tone: 'neutral',
          },
          {
            label: 'Peak',
            val: `${active.true_peak_db.toFixed(1)} dB`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.true_peak_db, afterHealth.true_peak_db, ' dB')
                : null,
            tone: active.true_peak_db > -0.3 ? 'warn' : 'ok',
          },
          {
            label: 'SNR',
            val: `${active.estimated_snr_db.toFixed(1)} dB`,
            delta:
              beforeHealth && afterHealth
                ? fmtDelta(beforeHealth.estimated_snr_db, afterHealth.estimated_snr_db, ' dB')
                : null,
            tone: active.estimated_snr_db < 35 ? 'warn' : 'ok',
          },
          {
            label: 'Clips',
            val: `${active.clipping_samples}`,
            delta:
              beforeHealth && afterHealth && beforeHealth.clipping_samples !== afterHealth.clipping_samples
                ? `${beforeHealth.clipping_samples}→${afterHealth.clipping_samples}`
                : active.clipping_samples > 0
                ? 'Clip'
                : 'Clean',
            tone: active.clipping_samples > 0 ? 'bad' : 'ok',
          },
          {
            label: 'Phase',
            val: active.phase_correlation.toFixed(2),
            delta: active.phase_correlation < 0 ? 'Risk' : 'OK',
            tone: active.phase_correlation < 0 ? 'bad' : 'ok',
          },
          {
            label: 'Hum',
            val: active.hum_detected_hz ? `${active.hum_detected_hz}Hz` : `${active.click_events} clk`,
            delta: active.hum_detected_hz ? 'Resid' : 'Clean',
            tone: active.hum_detected_hz ? 'warn' : 'ok',
          },
        ].map((m) => (
          <div
            key={m.label}
            className="hw-lcd w-[108px] overflow-hidden rounded-sm px-2 py-1.5"
          >
            <div className="flex items-center justify-between gap-1 whitespace-nowrap text-[8.5px] font-semibold uppercase tracking-[0.06em] text-[#9aa3b0]">
              <span>{m.label}</span>
              {m.delta && (
                <span
                  className={`mono normal-case ${
                    m.tone === 'bad'
                      ? 'text-[#f07a73]'
                      : m.tone === 'warn'
                      ? 'text-[#f5b84d]'
                      : 'text-[#5ad9a0]'
                  }`}
                >
                  {m.delta}
                </span>
              )}
            </div>
            <div className="mono mt-0.5 whitespace-nowrap text-[11px] font-semibold text-[#f1f3f5]">
              {m.val}
            </div>
          </div>
        ))}
      </div>

      {/* Auto-Fix Plan */}
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-1.5">
        <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#3ecf8e]">
          <Wand2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate">
            {beforeHealth ? 'Input Auto-Fix Plan' : 'Auto-Fix Plan'}
          </span>
        </div>
        {suggestions.length === 0 ? (
          <div className="flex items-center gap-2 rounded-md border border-[#3ecf8e]/30 bg-[#3ecf8e]/10 px-3 py-2.5 text-[11.5px] text-[#5ad9a0]">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            Signal looks clean — no repair modules needed.
          </div>
        ) : (
          <div className="studio-scroll flex gap-1.5 overflow-x-auto pb-1">
            {suggestions.slice(0, 4).map((s) => {
              const sevColor =
                s.severity === 'critical'
                  ? '#e5534b'
                  : s.severity === 'warn'
                  ? '#f0a020'
                  : '#2ec4d6';
              return (
                <div
                  key={s.id}
                  className="hw-module relative flex w-[164px] shrink-0 flex-col justify-between overflow-hidden rounded-md p-2 pl-2.5 transition-ui hover:border-white/[0.16]"
                >
                  <span
                    className="absolute inset-y-0 left-0 w-[2.5px]"
                    style={{ background: sevColor }}
                    aria-hidden="true"
                  />
                  <div>
                    <div className="flex items-center gap-1.5 text-[10.5px] font-semibold text-[#f1f3f5]">
                      <AlertTriangle
                        className="h-3.5 w-3.5 shrink-0"
                        style={{ color: sevColor }}
                        aria-hidden="true"
                      />
                      <span className="truncate">{s.title}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[9.5px] leading-snug text-[#9ca4b0]">
                      {s.reason}
                    </p>
                  </div>
                  {healthNodeId && (
                    <button
                      type="button"
                      onClick={() => onApplyAutoFix(s, healthNodeId)}
                      className="mt-2 rounded-sm border border-[#3ecf8e]/32 bg-[#3ecf8e]/12 px-2 py-1 text-[10px] font-semibold text-[#5ad9a0] transition-ui hover:bg-[#3ecf8e]/22"
                    >
                      + Apply Fix Node
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

export function BleedXRayPanel({ xray }: { xray: BleedXRayReport | null }) {
  if (!xray) {
    return (
      <div className="flex h-full items-center justify-center px-4 text-center text-[11.5px] text-[#9aa3b0]">
        Run a pipeline with a Bleed X-Ray Verifier module to audit energy conservation and cross-stem bleed.
      </div>
    );
  }

  const conservedPct = Math.max(0, Math.min(100, 100 - xray.residual_energy_pct));

  return (
    <div className="studio-scroll flex h-full items-center gap-2.5 overflow-x-auto px-3 py-2.5">
      {/* Conservation Gauge */}
      <div className="hw-module flex w-[188px] shrink-0 items-center gap-3 rounded-md p-3">
        <RadialGauge
          value={conservedPct}
          grade={xray.energy_conserved ? '100%' : `${Math.round(conservedPct)}%`}
          color={xray.energy_conserved ? '#3ecf8e' : '#f0a020'}
          size={60}
          showValue={false}
        />
        <div className="min-w-0">
          <div className="flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-[0.07em] text-[#9aa3b0]">
            <ShieldCheck
              className={`h-3 w-3 shrink-0 ${
                xray.energy_conserved ? 'text-[#3ecf8e]' : 'text-[#f0a020]'
              }`}
              aria-hidden="true"
            />
            Sum Check
          </div>
          <div className="mono mt-1 text-[10px] text-[#e6e9ed]">
            Res: {xray.residual_energy_pct.toFixed(4)}%
          </div>
          <div className="mono mt-0.5 text-[10px] text-[#f5b84d]">
            Bleed: {xray.bleed_score}%
          </div>
        </div>
      </div>

      {/* Stem Energy Share Meters */}
      <div className="hw-module flex w-[236px] shrink-0 flex-col gap-1.5 rounded-md p-3">
        <div className="text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
          Stem Energy Share
        </div>
        {xray.stem_names.map((name) => {
          const pct = xray.energy_share_pct[name] ?? 0;
          const barColor = STEM_COLORS[name.toLowerCase()] || '#2ec4d6';
          return (
            <div key={name} className="space-y-0.5">
              <div className="flex justify-between text-[10.5px]">
                <span className="capitalize text-[#d5dae0]">{name}</span>
                <span className="mono text-[#c5cbd3]">{pct.toFixed(1)}%</span>
              </div>
              <div className="hw-lcd h-1.5 w-full overflow-hidden rounded-[2px]">
                <div
                  className="h-full"
                  style={{
                    width: `${Math.min(100, pct)}%`,
                    background: barColor,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* Pairwise Spectral Overlap Matrix */}
      <div className="hw-module shrink-0 rounded-md p-3">
        <div className="mb-1.5 text-[9.5px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
          Pairwise Cross-Bleed Correlation
        </div>
        <table className="mono border-separate border-spacing-1 text-[10px]">
          <caption className="sr-only">Pairwise cross-bleed correlation between stems</caption>
          <thead>
            <tr>
              <th scope="col" className="sr-only">Stem</th>
              {xray.stem_names.map((n) => (
                <th scope="col" key={n} className="px-1.5 font-medium capitalize text-[#9aa3b0]">
                  {n.slice(0, 4)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {xray.stem_names.map((a) => (
              <tr key={a}>
                <th scope="row" className="pr-1.5 text-left font-medium capitalize text-[#9aa3b0]">
                  {a.slice(0, 4)}
                </th>
                {xray.stem_names.map((b) => {
                  const v = xray.pairwise_similarity[a]?.[b] ?? 0;
                  const self = a === b;
                  return (
                    <td
                      key={b}
                      className="rounded-sm px-2 py-0.5 text-center"
                      style={{
                        background: self
                          ? 'rgba(132,169,220,0.18)'
                          : `rgba(229,83,75,${Math.min(0.62, v * 0.7)})`,
                        color: self ? '#b8cde8' : '#f1f3f5',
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
