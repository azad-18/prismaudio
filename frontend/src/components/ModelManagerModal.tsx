import { useEffect, useRef, useState } from 'react';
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
  const [copiedId, setCopiedId] = useState<string | null>(null);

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

  const handleCopy = (id: string, cmd: string) => {
    void navigator.clipboard?.writeText(cmd).then(() => {
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((cur) => (cur === id ? null : cur)), 1600);
    });
  };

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
      <div className="flex items-center justify-between border-b border-white/[0.08] bg-[#121417] px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-[#f0a020]" aria-hidden="true" />
          <h1 id="model-manager-title" className="text-[13.5px] font-semibold text-[#f1f3f5]">
            Hardware & Optional Neural Packs
          </h1>
        </div>
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          aria-label="Close Model Manager"
          className="rounded-sm p-1 text-[#848d9a] transition-ui hover:bg-white/[0.08] hover:text-[#f1f3f5]"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="studio-scroll max-h-[68vh] overflow-y-auto p-5 space-y-4">
        {hardware && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {[
              { k: 'CPU Cores', v: String(hardware.cpu_count) },
              {
                k: 'Accelerator',
                v: hardware.cuda_available
                  ? hardware.cuda_device || 'CUDA GPU'
                  : hardware.mps_available
                  ? 'Apple MPS'
                  : 'CPU-Only',
              },
              { k: 'FFmpeg', v: hardware.ffmpeg_available ? 'Ready' : 'Missing' },
              { k: 'Profile', v: hardware.recommended_profile },
            ].map((item) => (
              <div key={item.k} className="hw-lcd rounded-md p-2.5">
                <div className="flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-[0.07em] text-[#848d9a]">
                  <Cpu className="h-3 w-3" aria-hidden="true" />
                  {item.k}
                </div>
                <div className="mono mt-1 truncate text-[11.5px] font-semibold text-[#f1f3f5]">
                  {item.v}
                </div>
              </div>
            ))}
          </div>
        )}

        <p className="text-[11.5px] leading-relaxed text-[#aab2bd]">
          PrismAudio’s built-in <strong className="text-[#2ec4d6]">Hybrid DSP Core</strong>{' '}
          (Mid/Side, Azimuth Pan, HPSS, Cascade Peel 4-Stem, Wiener Denoiser, Hum Notch,
          De-Clipper, De-Clicker, Spectral Patch Mask, Reference Matcher, Health Diagnostics, and
          Bleed X-Ray) runs instantaneously on CPU with zero downloads. Install optional open-source
          neural packs below for PyTorch/ONNX models:
        </p>

        <div className="space-y-2">
          {neuralPacks.map((pack) => {
            const isCopied = copiedId === pack.type_id;
            return (
              <div key={pack.type_id} className="hw-module rounded-md p-3.5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[12px] font-semibold text-[#f1f3f5]">{pack.label}</span>
                      <span className="mono rounded-sm border border-white/[0.1] bg-[#121417] px-1.5 py-0.5 text-[9px] text-[#aab2bd]">
                        {pack.license}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-[#9ca4b0]">{pack.description}</p>
                  </div>
                  {pack.available ? (
                    <span className="mono inline-flex shrink-0 items-center gap-1 rounded-sm border border-[#3ecf8e]/35 bg-[#3ecf8e]/14 px-2 py-0.5 text-[9.5px] font-semibold text-[#5ad9a0]">
                      <Check className="h-3 w-3" aria-hidden="true" />
                      Installed
                    </span>
                  ) : (
                    <span className="mono shrink-0 rounded-sm border border-[#f0a020]/30 bg-[#f0a020]/12 px-2 py-0.5 text-[9.5px] font-medium text-[#f5b84d]">
                      Optional
                    </span>
                  )}
                </div>

                {pack.install_command && !pack.available && (
                  <div className="hw-lcd mt-2.5 flex items-center justify-between gap-2 rounded-sm px-2.5 py-1.5">
                    <code className="mono truncate text-[10.5px] text-[#5ad1df]">
                      {pack.install_command}
                    </code>
                    <button
                      type="button"
                      onClick={() => handleCopy(pack.type_id, pack.install_command!)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-sm border border-white/[0.08] bg-[#1c1f24] px-2 py-0.5 text-[10px] text-[#c5cbd3] transition-ui hover:border-white/[0.18] hover:text-[#f1f3f5]"
                    >
                      {isCopied ? (
                        <>
                          <Check className="h-3 w-3 text-[#3ecf8e]" aria-hidden="true" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" aria-hidden="true" />
                          Copy
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </dialog>
  );
}
