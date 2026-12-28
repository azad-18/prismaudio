import { useEffect, useRef, useState } from 'react';
import { Eraser, Layers, MousePointer2, Sparkles } from 'lucide-react';
import type { BleedXRayReport, PatchRegion, SpectrogramData } from '../types/graph';

interface SpectrogramEditorProps {
  spectrogram: SpectrogramData | null;
  spectrogramLabel: string;
  bleedXRay: BleedXRayReport | null;
  patches: PatchRegion[];
  canEditPatches: boolean;
  onAddPatch?: (patch: PatchRegion) => void;
  onClearPatches?: () => void;
}

function colorMag(norm: number): [number, number, number] {
  // OLED PrismAudio perceptual ramp: deep midnight -> studio violet -> electric cyan -> waveform gold
  const t = Math.max(0, Math.min(1, norm));
  if (t < 0.28) {
    const k = t / 0.28;
    return [Math.round(7 + k * 54), Math.round(10 + k * 20), Math.round(20 + k * 102)];
  }
  if (t < 0.58) {
    const k = (t - 0.28) / 0.3;
    return [Math.round(61 - k * 18), Math.round(30 + k * 150), Math.round(122 + k * 108)];
  }
  if (t < 0.84) {
    const k = (t - 0.58) / 0.26;
    return [Math.round(43 + k * 165), Math.round(180 + k * 50), Math.round(230 - k * 130)];
  }
  const k = (t - 0.84) / 0.16;
  return [Math.round(208 + k * 47), Math.round(230 + k * 20), Math.round(100 + k * 130)];
}

export function SpectrogramEditor({
  spectrogram,
  spectrogramLabel,
  bleedXRay,
  patches,
  canEditPatches,
  onAddPatch,
  onClearPatches,
}: SpectrogramEditorProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [showBleed, setShowBleed] = useState(false);
  const [brushMode, setBrushMode] = useState<'attenuate' | 'isolate' | 'inpaint'>('attenuate');
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [dragCur, setDragCur] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.fillStyle = '#070a11';
    ctx.fillRect(0, 0, w, h);

    if (spectrogram && spectrogram.matrix.length > 0) {
      const fBins = spectrogram.freq_bins;
      const tBins = spectrogram.time_bins;
      const img = ctx.createImageData(tBins, fBins);
      const dbSpan = spectrogram.db_max - spectrogram.db_min;

      for (let f = 0; f < fBins; f++) {
        const rowY = fBins - 1 - f;
        for (let t = 0; t < tBins; t++) {
          const val = spectrogram.matrix[f][t];
          const norm = (val - spectrogram.db_min) / Math.max(dbSpan, 1);
          const [r, g, b] = colorMag(norm);
          const idx = (rowY * tBins + t) * 4;
          img.data[idx] = r;
          img.data[idx + 1] = g;
          img.data[idx + 2] = b;
          img.data[idx + 3] = 255;
        }
      }
      const off = document.createElement('canvas');
      off.width = tBins;
      off.height = fBins;
      off.getContext('2d')!.putImageData(img, 0, 0);
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(off, 0, 0, w, h);
    }

    if (showBleed && bleedXRay && bleedXRay.matrix.length > 0) {
      const fBins = bleedXRay.freq_bins;
      const tBins = bleedXRay.time_bins;
      const img = ctx.createImageData(tBins, fBins);
      for (let f = 0; f < fBins; f++) {
        const rowY = fBins - 1 - f;
        for (let t = 0; t < tBins; t++) {
          const v = bleedXRay.matrix[f][t];
          const idx = (rowY * tBins + t) * 4;
          img.data[idx] = 244;
          img.data[idx + 1] = Math.round(63 + (1 - v) * 80);
          img.data[idx + 2] = Math.round(118 + v * 90);
          img.data[idx + 3] = Math.round(Math.min(210, v * 235));
        }
      }
      const off = document.createElement('canvas');
      off.width = tBins;
      off.height = fBins;
      off.getContext('2d')!.putImageData(img, 0, 0);
      ctx.drawImage(off, 0, 0, w, h);
    }

    if (spectrogram && patches.length > 0) {
      const logMin = Math.log(spectrogram.f_min);
      const logMax = Math.log(spectrogram.f_max);
      const dur = Math.max(spectrogram.duration_sec, 0.01);

      for (const p of patches) {
        const x0 = (p.t0 / dur) * w;
        const x1 = (p.t1 / dur) * w;
        const y0 = h - ((Math.log(Math.max(p.f1, spectrogram.f_min)) - logMin) / (logMax - logMin)) * h;
        const y1 = h - ((Math.log(Math.max(p.f0, spectrogram.f_min)) - logMin) / (logMax - logMin)) * h;
        ctx.fillStyle =
          p.mode === 'isolate'
            ? 'rgba(34, 211, 238, 0.22)'
            : p.mode === 'inpaint'
            ? 'rgba(34, 197, 94, 0.24)'
            : 'rgba(245, 158, 11, 0.24)';
        ctx.strokeStyle =
          p.mode === 'isolate' ? '#22d3ee' : p.mode === 'inpaint' ? '#22c55e' : '#f59e0b';
        ctx.lineWidth = 1.6;
        ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
        ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
        ctx.fillStyle = '#f8fafc';
        ctx.font = '600 10px ui-monospace, monospace';
        ctx.fillText(p.mode.toUpperCase(), x0 + 5, Math.max(13, y0 + 13));
      }
    }

    if (dragStart && dragCur) {
      const x = Math.min(dragStart.x, dragCur.x);
      const y = Math.min(dragStart.y, dragCur.y);
      const bw = Math.abs(dragCur.x - dragStart.x);
      const bh = Math.abs(dragCur.y - dragStart.y);
      ctx.fillStyle = 'rgba(245, 158, 11, 0.22)';
      ctx.strokeStyle = '#fbbf24';
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1.5;
      ctx.fillRect(x, y, bw, bh);
      ctx.strokeRect(x, y, bw, bh);
      ctx.setLineDash([]);
    }
  }, [spectrogram, bleedXRay, showBleed, patches, dragStart, dragCur]);

  const toCanvasCoords = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    return {
      x: ((e.clientX - rect.left) / rect.width) * e.currentTarget.width,
      y: ((e.clientY - rect.top) / rect.height) * e.currentTarget.height,
    };
  };

  const handlePointerUp = () => {
    if (!dragStart || !dragCur || !spectrogram || !onAddPatch) {
      setDragStart(null);
      setDragCur(null);
      return;
    }
    const canvas = canvasRef.current;
    if (!canvas) return;
    const w = canvas.width;
    const h = canvas.height;
    const x0 = Math.min(dragStart.x, dragCur.x);
    const x1 = Math.max(dragStart.x, dragCur.x);
    const y0 = Math.min(dragStart.y, dragCur.y);
    const y1 = Math.max(dragStart.y, dragCur.y);
    if (x1 - x0 > 8 && y1 - y0 > 6) {
      const logMin = Math.log(spectrogram.f_min);
      const logMax = Math.log(spectrogram.f_max);
      const fHigh = Math.exp(logMin + ((h - y0) / h) * (logMax - logMin));
      const fLow = Math.exp(logMin + ((h - y1) / h) * (logMax - logMin));
      onAddPatch({
        id: `patch-${Date.now()}`,
        t0: Number(((x0 / w) * spectrogram.duration_sec).toFixed(2)),
        t1: Number(((x1 / w) * spectrogram.duration_sec).toFixed(2)),
        f0: Math.round(Math.max(spectrogram.f_min, fLow)),
        f1: Math.round(Math.min(spectrogram.f_max, fHigh)),
        gain_db: -28,
        mode: brushMode,
        feather: 0.25,
      });
    }
    setDragStart(null);
    setDragCur(null);
  };

  return (
    <div className="flex h-full flex-col gap-2 px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-violet-400 shadow-[0_0_8px_rgba(167,139,250,0.8)]" />
          <span className="text-[11px] font-semibold text-white">
            {spectrogramLabel || 'Spectrogram'}
          </span>
          {spectrogram && (
            <span className="mono rounded-md bg-white/[0.05] px-1.5 py-0.5 text-[10px] text-slate-400">
              {spectrogram.duration_sec.toFixed(1)}s · {Math.round(spectrogram.f_min)}–{(spectrogram.f_max / 1000).toFixed(1)}kHz
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {bleedXRay && (
            <button
              type="button"
              onClick={() => setShowBleed((b) => !b)}
              className={`inline-flex items-center gap-1 whitespace-nowrap rounded-lg border px-2.5 py-1 text-[10.5px] font-semibold transition-ui ${
                showBleed
                  ? 'border-rose-400/50 bg-rose-500/20 text-rose-200 shadow-[0_0_12px_rgba(244,63,94,0.22)]'
                  : 'border-white/[0.09] bg-[#151e31] text-slate-300 hover:text-white'
              }`}
            >
              <Layers className="h-3 w-3" />
              Bleed X-Ray Overlay
            </button>
          )}

          {canEditPatches && (
            <>
              <div className="flex items-center rounded-lg border border-white/[0.08] bg-[#070a11] p-0.5 text-[10px] font-semibold">
                {(['attenuate', 'isolate', 'inpaint'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setBrushMode(m)}
                    className={`rounded-md px-2 py-0.5 capitalize transition-ui ${
                      brushMode === m
                        ? 'bg-amber-500/28 text-amber-200 ring-1 ring-inset ring-amber-400/40'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
              {patches.length > 0 && onClearPatches && (
                <button
                  type="button"
                  onClick={onClearPatches}
                  className="inline-flex items-center gap-1 rounded-lg border border-white/[0.09] px-2 py-1 text-[10.5px] text-slate-400 transition-ui hover:border-rose-400/40 hover:text-rose-300"
                >
                  <Eraser className="h-3 w-3" />
                  Clear
                </button>
              )}
            </>
          )}
        </div>
      </div>

      <div className="relative min-h-[110px] flex-1 overflow-hidden rounded-xl border border-white/[0.09] bg-[#070a11] shadow-inner">
        <canvas
          ref={canvasRef}
          width={960}
          height={210}
          onPointerDown={(e) => {
            if (!canEditPatches || !spectrogram) return;
            const c = toCanvasCoords(e);
            setDragStart(c);
            setDragCur(c);
          }}
          onPointerMove={(e) => {
            if (!dragStart) return;
            setDragCur(toCanvasCoords(e));
          }}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
          className={`block h-full w-full ${canEditPatches ? 'cursor-crosshair' : 'cursor-default'}`}
        />
        {!spectrogram && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">
            Run the pipeline or click “Spec” on any audio node to view its log-frequency spectrogram.
          </div>
        )}
        {canEditPatches && spectrogram && (
          <div className="pointer-events-none absolute bottom-1.5 right-2 inline-flex items-center gap-1 rounded-md border border-amber-400/25 bg-black/75 px-2 py-0.5 text-[10px] text-amber-200 backdrop-blur-sm">
            <MousePointer2 className="h-2.5 w-2.5" />
            Drag to paint <Sparkles className="h-2.5 w-2.5" /> {brushMode} patch
          </div>
        )}
        <div className="mono pointer-events-none absolute left-1.5 top-1.5 flex h-[calc(100%-12px)] flex-col justify-between rounded bg-black/45 px-1 py-0.5 text-[9px] text-slate-300/85 backdrop-blur-sm">
          <span>20k</span>
          <span>2k</span>
          <span>400</span>
          <span>40</span>
        </div>
      </div>
    </div>
  );
}
