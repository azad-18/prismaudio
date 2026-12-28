import { useEffect, useRef } from 'react';
import { Check, Copy, Cpu, Sparkles, X } from 'lucide-react';
import type { HardwareInfo, NeuralPackInfo } from '../types/graph';

interface ModelManagerModalProps {
  open: boolean;
  onClose: () => void;
  hardware: HardwareInfo | null;
  neuralPacks: NeuralPackInfo[];
}

export function ModelManagerModal({
  open,
  onClose,
  hardware,
  neuralPacks,
}: ModelManagerModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  // Safari fallback for closedby="any" light dismiss
  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const outside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = outside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && outside(e)) dlg.close();
    };
    dlg.addEventListener('pointerdown', onDown);
    dlg.addEventListener('pointerup', onUp);
    return () => {
      dlg.removeEventListener('pointerdown', onDown);
      dlg.removeEventListener('pointerup', onUp);
    };
  }, []);

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: 'any' } as any)}
      aria-labelledby="model-manager-title"
      onClose={() => {
        if (dialogRef.current) dialogRef.current.returnValue = '';
        onClose();
      }}
      className="prism-dialog"
    >
      <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-violet-400" />
          <h1 id="model-manager-title" className="text-sm font-semibold text-slate-100">
            Hardware & Optional Open-Source Neural Packs
          </h1>
        </div>
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          aria-label="Close Model Manager"
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="studio-scroll max-h-[68vh] overflow-y-auto p-5 space-y-4">
        {hardware && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {[
              { k: 'CPU Cores', v: String(hardware.cpu_count) },
              { k: 'Accelerator', v: hardware.cuda_available ? hardware.cuda_device || 'CUDA GPU' : hardware.mps_available ? 'Apple MPS' : 'CPU-Only' },
              { k: 'FFmpeg', v: hardware.ffmpeg_available ? 'Ready' : 'Missing' },
              { k: 'Profile', v: hardware.recommended_profile },
            ].map((item) => (
              <div key={item.k} className="rounded-lg border border-slate-800 bg-[#141c28] p-2.5">
                <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-500">
                  <Cpu className="h-3 w-3" />
                  {item.k}
                </div>
                <div className="mono mt-1 text-xs font-semibold text-slate-100">{item.v}</div>
              </div>
            ))}
          </div>
        )}

        <p className="text-xs leading-relaxed text-slate-400">
          PrismAudio’s built-in <strong className="text-cyan-300">Hybrid DSP Core</strong> (Mid/Side, Azimuth Pan, HPSS, Cascade Peel 4-Stem, Wiener Denoiser, Hum Notch, De-Clipper, De-Clicker, Spectral Patch Mask, Reference Matcher, Health Diagnostics, and Bleed X-Ray) runs instantaneously on CPU with zero downloads. Install optional open-source neural packs below whenever you want heavier PyTorch/ONNX models:
        </p>

        <div className="space-y-2.5">
          {neuralPacks.map((pack) => (
            <div
              key={pack.type_id}
              className="rounded-xl border border-slate-800 bg-[#141b26] p-3.5"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-100">{pack.label}</span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9.5px] text-slate-300">
                      {pack.license}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] leading-snug text-slate-400">{pack.description}</p>
                </div>
                {pack.available ? (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                    <Check className="h-3 w-3" />
                    Installed
                  </span>
                ) : (
                  <span className="shrink-0 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                    Optional
                  </span>
                )}
              </div>

              {pack.install_command && !pack.available && (
                <div className="mt-2.5 flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0a0f16] px-2.5 py-1.5">
                  <code className="mono text-[10.5px] text-cyan-300">{pack.install_command}</code>
                  <button
                    type="button"
                    onClick={() => void navigator.clipboard?.writeText(pack.install_command!)}
                    className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] text-slate-400 hover:bg-slate-800 hover:text-white"
                  >
                    <Copy className="h-3 w-3" />
                    Copy
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </dialog>
  );
}
