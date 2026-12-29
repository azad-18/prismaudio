/**
 * Synchronized Web Audio Engine supporting:
 * 1) Multi-stem live playback with Mute / Solo / Gain / Pan
 * 2) Sample-aligned LUFS-matched A / B / Crossfade / Null Diff (A - B) monitoring
 */

import { artifactAudioUrl } from '../api/client';

export type MonitorMode = 'A' | 'B' | 'AB' | 'NULL';

export interface StemTrackState {
  id: string;
  label: string;
  artifactId: string;
  gain: number;
  pan: number;
  muted: boolean;
  solo: boolean;
  lufs?: number | null;
}

export class PrismAudioEngine {
  private ctx: AudioContext | null = null;
  private bufferCache = new Map<string, AudioBuffer>();
  private activeSources: AudioBufferSourceNode[] = [];
  private playing = false;
  private startCtxTime = 0;
  private offsetSec = 0;
  private durationSec = 0;
  private rafId = 0;
  private onProgress?: (timeSec: number, durationSec: number, playing: boolean) => void;

  // Dynamic live gain nodes for instant zero-glitch tweaking
  private gainNodes = new Map<string, GainNode>();
  private panNodes = new Map<string, StereoPannerNode>();
  private abGainA: GainNode | null = null;
  private abGainB: GainNode | null = null;

  constructor(onProgress?: (timeSec: number, durationSec: number, playing: boolean) => void) {
    this.onProgress = onProgress;
  }

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      const AC = window.AudioContext || (window as any).webkitAudioContext;
      this.ctx = new AC();
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  async loadBuffer(artifactId: string): Promise<AudioBuffer> {
    const cached = this.bufferCache.get(artifactId);
    if (cached) return cached;
    const ctx = this.ensureContext();
    const res = await fetch(artifactAudioUrl(artifactId));
    if (!res.ok) throw new Error(`Failed to fetch audio ${artifactId}`);
    const ab = await res.arrayBuffer();
    const decoded = await ctx.decodeAudioData(ab);
    this.bufferCache.set(artifactId, decoded);
    return decoded;
  }

  stop(): void {
    cancelAnimationFrame(this.rafId);
    for (const s of this.activeSources) {
      try {
        s.stop();
        s.disconnect();
      } catch {
        // already stopped
      }
    }
    this.activeSources = [];
    this.gainNodes.clear();
    this.panNodes.clear();
    this.abGainA = null;
    this.abGainB = null;
    if (this.playing && this.ctx) {
      this.offsetSec = Math.min(this.durationSec, this.ctx.currentTime - this.startCtxTime + this.offsetSec);
    }
    this.playing = false;
    this.onProgress?.(this.offsetSec, this.durationSec, false);
  }

  async playStems(stems: StemTrackState[], seekSec = 0): Promise<void> {
    this.stop();
    if (!stems.length) return;
    const ctx = this.ensureContext();
    const buffers = await Promise.all(stems.map((s) => this.loadBuffer(s.artifactId)));
    this.durationSec = Math.max(...buffers.map((b) => b.duration));
    this.offsetSec = Math.max(0, Math.min(seekSec, this.durationSec));
    this.startCtxTime = ctx.currentTime + 0.04;

    const anySolo = stems.some((s) => s.solo);
    stems.forEach((stem, idx) => {
      const src = ctx.createBufferSource();
      src.buffer = buffers[idx];
      const gain = ctx.createGain();
      const pan = ctx.createStereoPanner();
      const audible = !stem.muted && (!anySolo || stem.solo);
      gain.gain.value = audible ? stem.gain : 0;
      pan.pan.value = stem.pan;
      src.connect(pan);
      pan.connect(gain);
      gain.connect(ctx.destination);
      src.start(this.startCtxTime, this.offsetSec);
      this.activeSources.push(src);
      this.gainNodes.set(stem.id, gain);
      this.panNodes.set(stem.id, pan);
    });
    this.playing = true;
    this.tick();
  }

  updateStemMix(stems: StemTrackState[]): void {
    const anySolo = stems.some((s) => s.solo);
    for (const s of stems) {
      const g = this.gainNodes.get(s.id);
      const p = this.panNodes.get(s.id);
      if (g && this.ctx) {
        const audible = !s.muted && (!anySolo || s.solo);
        g.gain.setTargetAtTime(audible ? s.gain : 0, this.ctx.currentTime, 0.02);
      }
      if (p && this.ctx) {
        p.pan.setTargetAtTime(s.pan, this.ctx.currentTime, 0.02);
      }
    }
  }

  async playAB(
    artifactA: string,
    artifactB: string,
    mode: MonitorMode,
    mix: number,
    lufsMatch: boolean,
    lufsA?: number | null,
    lufsB?: number | null,
    seekSec = 0
  ): Promise<void> {
    this.stop();
    const ctx = this.ensureContext();
    const [bufA, bufB] = await Promise.all([this.loadBuffer(artifactA), this.loadBuffer(artifactB)]);
    this.durationSec = Math.max(bufA.duration, bufB.duration);
    this.offsetSec = Math.max(0, Math.min(seekSec, this.durationSec));
    this.startCtxTime = ctx.currentTime + 0.04;

    const srcA = ctx.createBufferSource();
    srcA.buffer = bufA;
    const srcB = ctx.createBufferSource();
    srcB.buffer = bufB;

    const gA = ctx.createGain();
    const gB = ctx.createGain();
    srcA.connect(gA);
    srcB.connect(gB);
    gA.connect(ctx.destination);
    gB.connect(ctx.destination);

    this.abGainA = gA;
    this.abGainB = gB;
    this.updateAB(mode, mix, lufsMatch, lufsA, lufsB);

    srcA.start(this.startCtxTime, this.offsetSec);
    srcB.start(this.startCtxTime, this.offsetSec);
    this.activeSources.push(srcA, srcB);
    this.playing = true;
    this.tick();
  }

  updateAB(
    mode: MonitorMode,
    mix: number,
    lufsMatch: boolean,
    lufsA?: number | null,
    lufsB?: number | null
  ): void {
    if (!this.abGainA || !this.abGainB || !this.ctx) return;
    // Match louder track down toward quieter one so neither clips!
    let matchA = 1.0;
    let matchB = 1.0;
    if (lufsMatch && typeof lufsA === 'number' && typeof lufsB === 'number' && isFinite(lufsA) && isFinite(lufsB)) {
      const target = Math.min(lufsA, lufsB);
      matchA = Math.pow(10, Math.max(-24, Math.min(0, target - lufsA)) / 20);
      matchB = Math.pow(10, Math.max(-24, Math.min(0, target - lufsB)) / 20);
    }

    let gA = 0;
    let gB = 0;
    if (mode === 'A') {
      gA = matchA;
    } else if (mode === 'B') {
      gB = matchB;
    } else if (mode === 'AB') {
      gA = matchA * Math.cos(mix * Math.PI * 0.5);
      gB = matchB * Math.sin(mix * Math.PI * 0.5);
    } else if (mode === 'NULL') {
      // Exact phase-inverted null difference with -6 dB headroom regardless of LUFS matching:
      // unequal LUFS gains break cancellation and unity gains can sum to +6 dBFS.
      gA = 0.5;
      gB = -0.5;
    }
    this.abGainA.gain.setTargetAtTime(gA, this.ctx.currentTime, 0.015);
    this.abGainB.gain.setTargetAtTime(gB, this.ctx.currentTime, 0.015);
  }

  private tick = (): void => {
    if (!this.playing || !this.ctx) return;
    const now = this.ctx.currentTime - this.startCtxTime + this.offsetSec;
    if (now >= this.durationSec) {
      this.offsetSec = 0;
      this.stop();
      return;
    }
    this.onProgress?.(Math.max(0, now), this.durationSec, true);
    this.rafId = requestAnimationFrame(this.tick);
  };
}
