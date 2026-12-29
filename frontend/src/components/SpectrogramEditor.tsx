import { useEffect, useRef, useState } from 'react';
import { Eraser, Layers, MousePointer2 } from 'lucide-react';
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
  // Hardware-calibrated perceptual ramp: obsidian -> slate blue -> cyan -> warm amber -> crisp peak
  const t = Math.max(0, Math.min(1, norm));
  if (t < 0.28) {
    const k = t / 0.28;
    return [Math.round(13 + k * 14), Math.round(14 + k * 34), Math.round(16 + k * 60)];
  }
  if (t < 0.58) {
    const k = (t - 0.28) / 0.3;
    return [Math.round(27 + k * 19), Math.round(48 + k * 140), Math.round(76 + k * 130)];
  }
  if (t < 0.84) {
    const k = (t - 0.58) / 0.26;
    return [Math.round(46 + k * 194), Math.round(188 - k * 28), Math.round(206 - k * 174)];
  }
  const k = (t - 0.84) / 0.16;
  return [Math.round(240 + k * 15), Math.round(160 + k * 85), Math.round(32 + k * 190)];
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
  const [hoverInfo, setHoverInfo] = useState<{ t: number; f: number } | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.fillStyle = '#0d0e10';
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

    // Subtle horizontal log-frequency reference grid
    if (spectrogram) {
      const logMin = Math.log(spectrogram.f_min);
      const logMax = Math.log(spectrogram.f_max);
      ctx.save();
      ctx.strokeStyle = 'rgba(255,255,255,0.06)';
      ctx.lineWidth = 1;
      for (const freq of [100, 400, 1000, 4000, 8000, 16000]) {
        if (freq <= spectrogram.f_min || freq >= spectrogram.f_max) continue;
        const y = h - ((Math.log(freq) - logMin) / (logMax - logMin)) * h;
        ctx.beginPath();
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(w, Math.round(y) + 0.5);
        ctx.stroke();
      }
      ctx.restore();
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
          img.data[idx] = 229;
          img.data[idx + 1] = Math.round(83 - v * 20);
          img.data[idx + 2] = Math.round(75 + v * 45);
          img.data[idx + 3] = Math.round(Math.min(205, v * 225));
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
        const y0 =
          h - ((Math.log(Math.max(p.f1, spectrogram.f_min)) - logMin) / (logMax - logMin)) * h;
        const y1 =
          h - ((Math.log(Math.max(p.f0, spectrogram.f_min)) - logMin) / (logMax - logMin)) * h;
        ctx.fillStyle =
          p.mode === 'isolate'
            ? 'rgba(46, 196, 214, 0.22)'
            : p.mode === 'inpaint'
            ? 'rgba(62, 207, 142, 0.22)'
            : 'rgba(240, 160, 32, 0.22)';
        ctx.strokeStyle =
          p.mode === 'isolate' ? '#2ec4d6' : p.mode === 'inpaint' ? '#3ecf8e' : '#f0a020';
        ctx.lineWidth = 1.5;
        ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
        ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
        ctx.fillStyle = '#f1f3f5';
        ctx.font = '600 10px "JetBrains Mono", monospace';
        ctx.fillText(p.mode.toUpperCase(), x0 + 5, Math.max(13, y0 + 13));
      }
    }

    if (dragStart && dragCur) {
      const x = Math.min(dragStart.x, dragCur.x);
      const y = Math.min(dragStart.y, dragCur.y);
      const bw = Math.abs(dragCur.x - dragStart.x);
      const bh = Math.abs(dragCur.y - dragStart.y);
      const stroke =
        brushMode === 'isolate' ? '#2ec4d6' : brushMode === 'inpaint' ? '#3ecf8e' : '#f0a020';
      ctx.fillStyle = `${stroke}33`;
      ctx.strokeStyle = stroke;
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1.5;
      ctx.fillRect(x, y, bw, bh);
      ctx.strokeRect(x, y, bw, bh);
      ctx.setLineDash([]);
    }
  }, [spectrogram, bleedXRay, showBleed, patches, dragStart, dragCur, brushMode]);

  const toCanvasCoords = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(e.currentTarget.width, ((e.clientX - rect.left) / rect.width) * e.currentTarget.width)),
      y: Math.max(0, Math.min(e.currentTarget.height, ((e.clientY - rect.top) / rect.height) * e.currentTarget.height)),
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

  const formatFreq = (hz: number) => (hz >= 1000 ? `${(hz / 1000).toFixed(2)} kHz` : `${Math.round(hz)} Hz`);

  return (
    <div className="flex h-full flex-col gap-1.5 px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="h-2 w-2 shrink-0 rounded-sm bg-[#2ec4d6]" aria-hidden="true" />
          <span className="truncate text-[11px] font-semibold text-[#f1f3f5]">
            {spectrogramLabel || 'Spectrogram'}
          </span>
          {spectrogram && (
            <span className="mono hw-lcd hidden rounded-sm px-1.5 py-0.5 text-[9.5px] text-[#aab2bd] sm:inline">
              {spectrogram.duration_sec.toFixed(1)}s · {Math.round(spectrogram.f_min)}Hz–
              {(spectrogram.f_max / 1000).toFixed(1)}kHz
            </span>
          )}
          {hoverInfo && (
            <span className="mono hw-lcd rounded-sm border-[#f0a020]/30 px-1.5 py-0.5 text-[9.5px] text-[#f5b84d]">
              {hoverInfo.t.toFixed(2)}s · {formatFreq(hoverInfo.f)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {bleedXRay && (
            <button
              type="button"
              aria-pressed={showBleed}
              onClick={() => setShowBleed((b) => !b)}
              className={`inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-2 py-0.5 text-[10px] font-semibold transition-ui ${
                showBleed
                  ? 'border-[#e5534b]/50 bg-[#e5534b]/18 text-[#f7948e]'
                  : 'border-white/[0.09] bg-[#1c1f24] text-[#aab2bd] hover:text-[#f1f3f5]'
              }`}
            >
              <Layers className="h-3 w-3" aria-hidden="true" />
              Bleed X-Ray
            </button>
          )}

          {canEditPatches && (
            <>
              <div
                role="group"
                aria-label="Patch brush mode"
                className="flex items-center rounded-sm border border-white/[0.08] bg-[#0e1013] p-0.5 text-[9.5px] font-semibold"
              >
                {(['attenuate', 'isolate', 'inpaint'] as const).map((m) => {
                  const activeStyle =
                    m === 'isolate'
                      ? 'bg-[#2ec4d6]/20 text-[#66d6e4] ring-1 ring-inset ring-[#2ec4d6]/40'
                      : m === 'inpaint'
                      ? 'bg-[#3ecf8e]/20 text-[#5ad9a0] ring-1 ring-inset ring-[#3ecf8e]/40'
                      : 'bg-[#f0a020]/20 text-[#f5b84d] ring-1 ring-inset ring-[#f0a020]/40';
                  return (
                    <button
                      key={m}
                      type="button"
                      aria-pressed={brushMode === m}
                      onClick={() => setBrushMode(m)}
                      className={`rounded-[3px] px-2 py-0.5 capitalize transition-ui ${
                        brushMode === m ? activeStyle : 'text-[#848d9a] hover:text-[#e6e9ed]'
                      }`}
                    >
                      {m}
                    </button>
                  );
                })}
              </div>
              {patches.length > 0 && onClearPatches && (
                <button
                  type="button"
                  onClick={onClearPatches}
                  className="inline-flex items-center gap-1 rounded-sm border border-white/[0.09] bg-[#1c1f24] px-2 py-0.5 text-[10px] text-[#aab2bd] transition-ui hover:border-[#e5534b]/45 hover:text-[#f07a73]"
                >
                  <Eraser className="h-3 w-3" aria-hidden="true" />
                  Clear ({patches.length})
                </button>
              )}
            </>
          )}
        </div>
      </div>

      <div className="hw-lcd relative min-h-[100px] flex-1 overflow-hidden rounded-md">
        <canvas
          ref={canvasRef}
          width={960}
          height={210}
          role="img"
          aria-label={
            spectrogram
              ? `Log-frequency spectrogram for ${spectrogramLabel || 'audio artifact'}, ${spectrogram.duration_sec.toFixed(1)} seconds, ${patches.length} surgical patches`
              : 'Empty spectrogram display'
          }
          onPointerDown={(e) => {
            if (!canEditPatches || !spectrogram) return;
            const c = toCanvasCoords(e);
            setDragStart(c);
            setDragCur(c);
          }}
          onPointerMove={(e) => {
            const c = toCanvasCoords(e);
            if (spectrogram) {
              const logMin = Math.log(spectrogram.f_min);
              const logMax = Math.log(spectrogram.f_max);
              const f = Math.exp(
                logMin + ((e.currentTarget.height - c.y) / e.currentTarget.height) * (logMax - logMin)
              );
              const t = (c.x / e.currentTarget.width) * spectrogram.duration_sec;
              setHoverInfo({ t, f });
            }
            if (dragStart) {
              setDragCur(c);
            }
          }}
          onPointerUp={handlePointerUp}
          onPointerLeave={() => {
            setHoverInfo(null);
            handlePointerUp();
          }}
          className={`block h-full w-full ${canEditPatches ? 'cursor-crosshair' : 'cursor-default'}`}
        />
        {!spectrogram && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center px-4 text-center text-[11.5px] text-[#9aa3b0]">
            Run the pipeline or click “Spec” on any audio module to inspect its log-frequency spectrogram.
          </div>
        )}
        {canEditPatches && spectrogram && (
          <div className="pointer-events-none absolute bottom-1.5 right-2 inline-flex items-center gap-1 rounded-sm border border-[#f0a020]/30 bg-[#0d0e10]/85 px-2 py-0.5 text-[9.5px] text-[#f5b84d]">
            <MousePointer2 className="h-2.5 w-2.5" aria-hidden="true" />
            Drag to paint <span className="mono uppercase">{brushMode}</span> mask
          </div>
        )}
        {spectrogram && spectrogram.f_min > 0 && spectrogram.f_max > spectrogram.f_min && (() => {
          const logMin = Math.log(spectrogram.f_min);
          const logMax = Math.log(spectrogram.f_max);
          const logSpan = logMax - logMin;
          return (
            <div className="mono pointer-events-none absolute inset-y-0 left-1 w-8 text-[8.5px] leading-none text-[#c5cbd3]">
              {[16000, 8000, 4000, 1000, 400, 100]
                .filter((f) => f >= spectrogram.f_min && f <= spectrogram.f_max)
                .map((f) => {
                  const topPct = ((logMax - Math.log(f)) / logSpan) * 100;
                  const translateY = topPct < 5 ? '0%' : topPct > 95 ? '-100%' : '-50%';
                  const label = f >= 1000 ? `${f / 1000}k` : `${f}`;
                  return (
                    <span
                      key={f}
                      style={{
                        top: `${topPct}%`,
                        transform: `translateY(${translateY})`,
                      }}
                      className="absolute left-0 rounded-sm bg-[#0d0e10]/75 px-1 py-0.5"
                    >
                      {label}
                    </span>
                  );
                })}
            </div>
          );
        })()}
        {spectrogram && (
          <div className="mono pointer-events-none absolute bottom-1 left-10 flex w-[calc(100%-48px)] justify-between text-[8.5px] text-[#e6e9ed]">
            <span className="rounded-sm bg-[#0d0e10]/75 px-1">0.0s</span>
            <span className="rounded-sm bg-[#0d0e10]/75 px-1">
              {(spectrogram.duration_sec / 2).toFixed(1)}s
            </span>
            <span className="rounded-sm bg-[#0d0e10]/75 px-1">
              {spectrogram.duration_sec.toFixed(1)}s
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
