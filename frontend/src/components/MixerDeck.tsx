import type { CSSProperties } from 'react';
import {
  Activity,
  ChevronDown,
  ChevronUp,
  Download,
  Layers,
  Pause,
  Play,
  Scale,
  ShieldAlert,
  SlidersHorizontal,
  Volume2,
  VolumeX,
} from 'lucide-react';
import type { MonitorMode, StemTrackState } from '../audio/engine';
import { STEM_COLORS, type AudioArtifact } from '../types/graph';

export type DockTab = 'spectrogram' | 'health' | 'xray' | 'mixer';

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
  activeTab: DockTab;
  dockOpen: boolean;
  onSetTab: (t: DockTab) => void;
  onToggleDock: () => void;
  onPlayStems: () => void;
  onPlayAB: (mode?: MonitorMode) => void;
  onStop: () => void;
  onChangeMonitorMode: (m: MonitorMode) => void;
  onChangeAbMix: (v: number) => void;
  onToggleLufsMatch: () => void;
  onUpdateStem: (id: string, patch: Partial<StemTrackState>) => void;
  onExportZip: () => void;
}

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
      <div className="flex h-full items-center justify-center px-4 text-center text-[11.5px] text-[#9aa3b0]">
        Run a separation module (Cascade Peel, Mid/Side, HPSS, or 4-Band Crossover) to audition and mix stems live.
      </div>
    );
  }

  const anySolo = stems.some((s) => s.solo);

  return (
    <div className="studio-scroll flex h-full items-stretch gap-2 overflow-x-auto px-3 py-2.5">
      {/* Master Control Rail */}
      <div className="flex w-[108px] shrink-0 flex-col justify-between gap-2 border-r border-white/[0.08] pr-2.5">
        <div>
          <div className="text-[9px] font-semibold uppercase tracking-[0.09em] text-[#9aa3b0]">
            Stem Bus
          </div>
          <div className="mono mt-0.5 text-[10px] text-[#aab2bd]">
            {stems.length} {stems.length === 1 ? 'track' : 'tracks'}
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <button
            type="button"
            onClick={playing ? onStop : onPlayStems}
            className={`inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-sm px-2 py-1.5 text-[10.5px] font-semibold transition-ui ${
              playing
                ? 'border border-[#f0a020]/45 bg-[#f0a020]/18 text-[#f5b84d] hover:bg-[#f0a020]/28'
                : 'bg-[#3ecf8e] text-[#082418] hover:bg-[#52d99c]'
            }`}
          >
            {playing ? (
              <Pause className="h-3 w-3" aria-hidden="true" />
            ) : (
              <Play className="h-3 w-3 fill-current" aria-hidden="true" />
            )}
            {playing ? 'Stop' : 'Play All'}
          </button>
          <button
            type="button"
            onClick={onExportZip}
            className="inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-sm border border-white/[0.1] bg-[#1c1f24] px-2 py-1 text-[10px] font-medium text-[#d5dae0] transition-ui hover:border-white/[0.2] hover:bg-[#252930]"
          >
            <Download className="h-3 w-3" aria-hidden="true" />
            Export ZIP
          </button>
        </div>
      </div>

      {/* Console Channel Strips */}
      {stems.map((s) => {
        const stemColor = STEM_COLORS[s.label.toLowerCase()] || '#84a9dc';
        const effectiveMuted = s.muted || (anySolo && !s.solo);
        return (
          <div
            key={s.id}
            className={`hw-module relative flex w-[132px] shrink-0 flex-col justify-between gap-1.5 overflow-hidden rounded-md p-2 transition-ui ${
              effectiveMuted ? 'opacity-55' : 'opacity-100'
            }`}
          >
            <div
              className="absolute inset-x-0 top-0 h-[2.5px]"
              style={{ background: stemColor }}
              aria-hidden="true"
            />
            <div className="flex items-center justify-between gap-1 pt-0.5">
              <span className="truncate text-[11px] font-semibold capitalize text-[#f1f3f5]">
                {s.label}
              </span>
              <span className="mono hw-lcd rounded-sm px-1 py-[1px] text-[8.5px] text-[#aab2bd]">
                {typeof s.lufs === 'number' ? `${s.lufs.toFixed(0)} LU` : '--'}
              </span>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-pressed={s.muted}
                onClick={() => onUpdateStem(s.id, { muted: !s.muted })}
                aria-label={`Mute ${s.label}`}
                className={`flex flex-1 items-center justify-center gap-1 rounded-sm border py-0.5 text-[9.5px] font-semibold transition-ui ${
                  s.muted
                    ? 'border-[#e5534b]/50 bg-[#e5534b]/22 text-[#f07a73]'
                    : 'border-white/[0.08] bg-[#121417] text-[#9aa3b0] hover:text-[#f1f3f5]'
                }`}
              >
                {s.muted ? (
                  <VolumeX className="h-2.5 w-2.5" aria-hidden="true" />
                ) : (
                  <Volume2 className="h-2.5 w-2.5" aria-hidden="true" />
                )}
                M
              </button>
              <button
                type="button"
                aria-pressed={s.solo}
                onClick={() => onUpdateStem(s.id, { solo: !s.solo })}
                aria-label={`Solo ${s.label}`}
                className={`flex-1 rounded-sm border py-0.5 text-[9.5px] font-semibold transition-ui ${
                  s.solo
                    ? 'border-[#f0a020]/50 bg-[#f0a020]/22 text-[#f5b84d]'
                    : 'border-white/[0.08] bg-[#121417] text-[#9aa3b0] hover:text-[#f1f3f5]'
                }`}
              >
                S
              </button>
            </div>

            <div className="space-y-1.5">
              <div>
                <div className="flex justify-between text-[9px] text-[#9aa3b0]">
                  <span
                    className="cursor-pointer select-none"
                    title="Double-click to reset gain"
                    onDoubleClick={() => onUpdateStem(s.id, { gain: 1 })}
                  >
                    Gain
                  </span>
                  <span className="mono text-[#e6e9ed]">{Math.round(s.gain * 100)}%</span>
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
                <div className="flex justify-between text-[9px] text-[#9aa3b0]">
                  <span
                    className="cursor-pointer select-none"
                    title="Double-click to center pan"
                    onDoubleClick={() => onUpdateStem(s.id, { pan: 0 })}
                  >
                    Pan
                  </span>
                  <span className="mono text-[#e6e9ed]">
                    {s.pan === 0
                      ? 'C'
                      : s.pan < 0
                      ? `L${Math.round(-s.pan * 100)}`
                      : `R${Math.round(s.pan * 100)}`}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label={`${s.label} pan`}
                  className="prism-slider prism-slider-bipolar !h-4"
                  min={-1}
                  max={1}
                  step={0.05}
                  value={s.pan}
                  style={
                    {
                      '--attr-min': -1,
                      '--attr-max': 1,
                      '--control-value': s.pan,
                      '--slider-fill-color': '#84a9dc',
                    } as CSSProperties
                  }
                  onChange={(e) => onUpdateStem(s.id, { pan: parseFloat(e.target.value) })}
                />
              </div>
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
    dockOpen,
    onSetTab,
    onToggleDock,
    onPlayAB,
    onStop,
    onChangeMonitorMode,
    onChangeAbMix,
    onToggleLufsMatch,
  } = props;

  const tabs: Array<{ id: DockTab; label: string; keyHint: string; Icon: typeof Activity }> = [
    { id: 'spectrogram', label: 'Spectrogram', keyHint: '1', Icon: Activity },
    { id: 'health', label: 'Health', keyHint: '2', Icon: ShieldAlert },
    { id: 'xray', label: 'Bleed X-Ray', keyHint: '3', Icon: Layers },
    { id: 'mixer', label: 'Mixer', keyHint: '4', Icon: SlidersHorizontal },
  ];

  return (
    <div className="studio-scroll flex h-10 shrink-0 items-center justify-between gap-2 overflow-x-auto border-y border-white/[0.08] bg-[#121417] px-2">
      {/* Accessible Dock Tablist */}
      <div
        role="tablist"
        aria-label="Analysis and mixer views"
        className="flex h-full shrink-0 items-stretch gap-0.5"
      >
        {tabs.map(({ id, label, keyHint, Icon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`dock-tab-${id}`}
            aria-selected={activeTab === id && dockOpen}
            onClick={() => onSetTab(id)}
            title={`${label} (Shortcut: ${keyHint})`}
            className="hw-tab inline-flex shrink-0 items-center gap-1 whitespace-nowrap px-2 text-[10.5px] font-medium text-[#9ca4b0] transition-ui hover:text-[#f1f3f5]"
          >
            <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {/* LUFS-Matched A/B/Null Transport Console */}
      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          disabled={!artifactA || !artifactB}
          onClick={() => (playing ? onStop() : onPlayAB(monitorMode))}
          title="Play / Stop A/B Comparator (Space)"
          className={`inline-flex whitespace-nowrap items-center gap-1 rounded-sm border px-2 py-1 text-[10px] font-semibold transition-ui disabled:opacity-40 ${
            playing
              ? 'border-[#f0a020]/50 bg-[#f0a020]/18 text-[#f5b84d]'
              : 'border-[#3ecf8e]/35 bg-[#3ecf8e]/14 text-[#5ad9a0] hover:bg-[#3ecf8e]/24'
          }`}
        >
          {playing ? (
            <Pause className="h-3 w-3" aria-hidden="true" />
          ) : (
            <Play className="h-3 w-3 fill-current" aria-hidden="true" />
          )}
          {playing ? 'Stop' : 'A/B'}
        </button>

        {/* LCD Timecode (shown when viewport has comfortable room) */}
        <div className="hw-lcd mono hidden items-center rounded-sm px-2 py-1 text-[10px] text-[#e6e9ed] 2xl:inline-flex">
          <span>{fmtTime(playTime)}</span>
          <span className="mx-1 text-[#9aa3b0]">/</span>
          <span className="text-[#9aa3b0]">{fmtTime(duration)}</span>
        </div>

        {/* Orig / Proc / Fade / Null Segmented Switch */}
        <div
          role="group"
          aria-label="Monitor source"
          className="flex items-center rounded-sm border border-white/[0.08] bg-[#0e1013] p-0.5 text-[9.5px] font-semibold"
        >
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
              aria-pressed={monitorMode === m.id}
              onClick={() => onChangeMonitorMode(m.id)}
              className={`whitespace-nowrap rounded-[3px] px-2 py-0.5 transition-ui ${
                monitorMode === m.id
                  ? m.id === 'NULL'
                    ? 'bg-[#e5534b]/25 text-[#f7948e] ring-1 ring-inset ring-[#e5534b]/45'
                    : m.id === 'A'
                    ? 'bg-[#2a2f37] text-[#f1f3f5]'
                    : 'bg-[#2ec4d6]/20 text-[#66d6e4] ring-1 ring-inset ring-[#2ec4d6]/40'
                  : 'text-[#9aa3b0] hover:text-[#e6e9ed]'
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {monitorMode === 'AB' && (
          <div className="flex items-center gap-1">
            <span className="mono text-[9px] text-[#9aa3b0]">A</span>
            <input
              type="range"
              aria-label="A/B crossfade"
              className="prism-slider !w-16"
              min={0}
              max={1}
              step={0.02}
              value={abMix}
              style={
                {
                  '--attr-min': 0,
                  '--attr-max': 1,
                  '--control-value': abMix,
                  '--slider-fill-color': '#2ec4d6',
                } as CSSProperties
              }
              onChange={(e) => onChangeAbMix(parseFloat(e.target.value))}
            />
            <span className="mono text-[9px] text-[#9aa3b0]">B</span>
          </div>
        )}

        <button
          type="button"
          aria-pressed={lufsMatch}
          onClick={onToggleLufsMatch}
          title="Auto-match loudness between Original and Processed so louder never sounds artificially better"
          className={`inline-flex whitespace-nowrap items-center gap-1 rounded-sm border px-2 py-1 text-[9.5px] font-semibold transition-ui ${
            lufsMatch
              ? 'border-[#3ecf8e]/40 bg-[#3ecf8e]/14 text-[#5ad9a0]'
              : 'border-white/[0.08] bg-[#16181c] text-[#9aa3b0] hover:text-[#e6e9ed]'
          }`}
        >
          <Scale className="h-3 w-3" aria-hidden="true" />
          LUFS
        </button>

        <button
          type="button"
          onClick={onToggleDock}
          aria-expanded={dockOpen}
          aria-label={dockOpen ? 'Collapse bottom dock' : 'Expand bottom dock'}
          title={dockOpen ? 'Collapse dock' : 'Expand dock'}
          className="flex h-6 w-6 items-center justify-center rounded-sm border border-white/[0.08] bg-[#16181c] text-[#9aa3b0] transition-ui hover:border-white/[0.18] hover:text-[#f1f3f5]"
        >
          {dockOpen ? (
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </button>
      </div>
    </div>
  );
}
