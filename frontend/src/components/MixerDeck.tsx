import type { CSSProperties } from 'react';
import { Download, Pause, Play, Scale, Volume2, VolumeX } from 'lucide-react';
import type { MonitorMode, StemTrackState } from '../audio/engine';
import type { AudioArtifact } from '../types/graph';

interface MixerDeckProps {
  stems: StemTrackState[];
  artifactA: AudioArtifact | null;
  artifactB: AudioArtifact | null;
  playing: boolean;
  playTime: number;
  duration: number;
  monitorMode: MonitorMode;
  abMix: number;
  lufsMatch: boolean;
  activeTab: 'spectrogram' | 'health' | 'xray' | 'mixer';
  onSetTab: (t: 'spectrogram' | 'health' | 'xray' | 'mixer') => void;
  onPlayStems: () => void;
  onPlayAB: (mode?: MonitorMode) => void;
  onStop: () => void;
  onChangeMonitorMode: (m: MonitorMode) => void;
  onChangeAbMix: (v: number) => void;
  onToggleLufsMatch: () => void;
  onUpdateStem: (id: string, patch: Partial<StemTrackState>) => void;
  onExportZip: () => void;
}

const STEM_COLORS: Record<string, string> = {
  vocals: '#a78bfa',
  drums: '#f59e0b',
  bass: '#22d3ee',
  other: '#22c55e',
  instrumental: '#6366f1',
  harmonic: '#a78bfa',
  percussive: '#f59e0b',
  texture: '#22d3ee',
};

function fmtTime(s: number): string {
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  const tenths = Math.floor((s % 1) * 10);
  return `${m}:${String(sec).padStart(2, '0')}.${tenths}`;
}

export function StemMixerPanel({
  stems,
  playing,
  onPlayStems,
  onStop,
  onUpdateStem,
  onExportZip,
}: {
  stems: StemTrackState[];
  playing: boolean;
  onPlayStems: () => void;
  onStop: () => void;
  onUpdateStem: (id: string, patch: Partial<StemTrackState>) => void;
  onExportZip: () => void;
}) {
  if (!stems.length) {
    return (
      <div className="flex h-full items-center justify-center text-xs text-slate-400">
        Run a separation node (Cascade Peel, Mid/Side, HPSS, or 4-Band Crossover) to mix stems live.
      </div>
    );
  }

  return (
    <div className="studio-scroll flex h-full items-center gap-2.5 overflow-x-auto px-3 py-2.5">
      <div className="flex shrink-0 flex-col gap-1.5 border-r border-white/[0.08] pr-3">
        <button
          type="button"
          onClick={playing ? onStop : onPlayStems}
          className="inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-[#22c55e] px-3 py-1.5 text-xs font-semibold text-[#052e16] shadow-[0_0_16px_rgba(34,197,94,0.3)] transition-ui hover:bg-emerald-400"
        >
          {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
          {playing ? 'Stop Mix' : 'Play All'}
        </button>
        <button
          type="button"
          onClick={onExportZip}
          className="inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-lg border border-white/[0.1] bg-[#151e31] px-2.5 py-1 text-[10.5px] font-medium text-slate-200 transition-ui hover:border-violet-400/45 hover:bg-[#1c273e]"
        >
          <Download className="h-3 w-3" />
          Export ZIP
        </button>
      </div>

      {stems.map((s) => {
        const stemColor = STEM_COLORS[s.label.toLowerCase()] || '#7c3aed';
        return (
          <div
            key={s.id}
            className="studio-card relative flex w-[132px] shrink-0 flex-col gap-1.5 overflow-hidden rounded-xl p-2.5"
          >
            <div
              className="absolute inset-x-0 top-0 h-[3px]"
              style={{ background: stemColor, boxShadow: `0 0 10px ${stemColor}88` }}
            />
            <div className="flex items-center justify-between gap-1 pt-0.5">
              <span className="truncate text-[11px] font-semibold capitalize text-white">
                {s.label}
              </span>
              <span className="mono text-[9px] text-slate-400">
                {typeof s.lufs === 'number' ? `${s.lufs.toFixed(0)} LU` : ''}
              </span>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onUpdateStem(s.id, { muted: !s.muted })}
                aria-label={`Mute ${s.label}`}
                className={`flex flex-1 items-center justify-center gap-0.5 rounded-md py-0.5 text-[9.5px] font-semibold transition-ui ${
                  s.muted
                    ? 'bg-rose-500/25 text-rose-200 ring-1 ring-inset ring-rose-400/40'
                    : 'bg-white/[0.06] text-slate-400 hover:text-slate-100'
                }`}
              >
                {s.muted ? <VolumeX className="h-2.5 w-2.5" /> : <Volume2 className="h-2.5 w-2.5" />}
                M
              </button>
              <button
                type="button"
                onClick={() => onUpdateStem(s.id, { solo: !s.solo })}
                aria-label={`Solo ${s.label}`}
                className={`flex-1 rounded-md py-0.5 text-[9.5px] font-semibold transition-ui ${
                  s.solo
                    ? 'bg-amber-500/28 text-amber-200 ring-1 ring-inset ring-amber-400/45'
                    : 'bg-white/[0.06] text-slate-400 hover:text-slate-100'
                }`}
              >
                S
              </button>
            </div>

            <div>
              <div className="flex justify-between text-[9px] text-slate-400">
                <span>Vol</span>
                <span className="mono text-slate-200">{Math.round(s.gain * 100)}%</span>
              </div>
              <input
                type="range"
                aria-label={`${s.label} volume`}
                className="prism-slider !h-4"
                min={0}
                max={1.5}
                step={0.02}
                value={s.gain}
                style={
                  {
                    '--attr-min': 0,
                    '--attr-max': 1.5,
                    '--control-value': s.gain,
                    '--slider-fill-color': stemColor,
                  } as CSSProperties
                }
                onChange={(e) => onUpdateStem(s.id, { gain: parseFloat(e.target.value) })}
              />
            </div>

            <div>
              <div className="flex justify-between text-[9px] text-slate-400">
                <span>Pan</span>
                <span className="mono text-slate-200">
                  {s.pan === 0 ? 'C' : s.pan < 0 ? `L${Math.round(-s.pan * 100)}` : `R${Math.round(s.pan * 100)}`}
                </span>
              </div>
              <input
                type="range"
                aria-label={`${s.label} pan`}
                className="prism-slider !h-4"
                min={-1}
                max={1}
                step={0.05}
                value={s.pan}
                style={
                  {
                    '--attr-min': -1,
                    '--attr-max': 1,
                    '--control-value': s.pan,
                    '--slider-fill-color': '#6366f1',
                  } as CSSProperties
                }
                onChange={(e) => onUpdateStem(s.id, { pan: parseFloat(e.target.value) })}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TransportBar(props: MixerDeckProps) {
  const {
    artifactA,
    artifactB,
    playing,
    playTime,
    duration,
    monitorMode,
    abMix,
    lufsMatch,
    activeTab,
    onSetTab,
    onPlayAB,
    onStop,
    onChangeMonitorMode,
    onChangeAbMix,
    onToggleLufsMatch,
  } = props;

  return (
    <div className="studio-scroll flex h-11 shrink-0 items-center justify-between gap-2 overflow-x-auto border-y border-white/[0.08] bg-[#0b1120] px-2.5">
      {/* Dock Tabs */}
      <div className="flex shrink-0 items-center gap-0.5 rounded-lg border border-white/[0.06] bg-[#070a11] p-0.5">
        {(
          [
            { id: 'spectrogram', label: 'Spectrogram' },
            { id: 'health', label: 'Health' },
            { id: 'xray', label: 'Bleed X-Ray' },
            { id: 'mixer', label: 'Mixer' },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onSetTab(t.id)}
            className={`whitespace-nowrap rounded-md px-2.5 py-1 text-[10.5px] font-semibold transition-ui ${
              activeTab === t.id
                ? 'bg-[#7c3aed]/25 text-violet-200 ring-1 ring-inset ring-violet-400/35'
                : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* LUFS-Matched A/B/Null Test Comparator */}
      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          disabled={!artifactA || !artifactB}
          onClick={() => (playing ? onStop() : onPlayAB(monitorMode))}
          className="inline-flex whitespace-nowrap items-center gap-1 rounded-lg bg-[#22c55e]/20 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-300 ring-1 ring-inset ring-emerald-400/35 transition-ui hover:bg-[#22c55e]/30 disabled:opacity-40"
        >
          {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
          {playing ? 'Stop' : 'A/B'}
        </button>

        <div className="flex items-center rounded-lg border border-white/[0.08] bg-[#070a11] p-0.5 text-[9.5px] font-semibold">
          {(
            [
              { id: 'A', label: 'Orig' },
              { id: 'B', label: 'Proc' },
              { id: 'AB', label: 'Fade' },
              { id: 'NULL', label: 'Null' },
            ] as const
          ).map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => onChangeMonitorMode(m.id)}
              className={`whitespace-nowrap rounded-md px-1.5 py-0.5 transition-ui ${
                monitorMode === m.id
                  ? m.id === 'NULL'
                    ? 'bg-violet-500/35 text-violet-100 ring-1 ring-inset ring-violet-400/45'
                    : 'bg-slate-700/90 text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {monitorMode === 'AB' && (
          <input
            type="range"
            aria-label="A/B crossfade"
            className="prism-slider !w-16"
            min={0}
            max={1}
            step={0.02}
            value={abMix}
            style={{ '--attr-min': 0, '--attr-max': 1, '--control-value': abMix } as CSSProperties}
            onChange={(e) => onChangeAbMix(parseFloat(e.target.value))}
          />
        )}

        <button
          type="button"
          onClick={onToggleLufsMatch}
          title="Auto-match loudness between A and B so louder never sounds artificially better"
          className={`inline-flex whitespace-nowrap items-center gap-1 rounded-lg border px-2 py-1 text-[9.5px] font-semibold transition-ui ${
            lufsMatch
              ? 'border-emerald-400/40 bg-emerald-500/14 text-emerald-300'
              : 'border-white/[0.08] text-slate-400 hover:text-slate-200'
          }`}
        >
          <Scale className="h-3 w-3" />
          LUFS
        </button>

        <span className="mono hidden whitespace-nowrap text-[10px] text-slate-400 lg:inline">
          {fmtTime(playTime)}/{fmtTime(duration)}
        </span>
      </div>
    </div>
  );
}
