# PrismAudio

An original, 100% open-source, node-based audio separation, surgical repair, explainable diagnostics, and mastering studio.

## What Makes PrismAudio Different

- **Visual Audio DAG with Content-Addressed Caching** — Wire non-destructive processing pipelines (`*.prismaudio.json` recipes). Every node is cached by a SHA-256 key of its inputs and parameters so tweaking a downstream EQ, mask, or remix ratio finishes in milliseconds.
- **Hybrid Physics + AI Cascade & Bleed X-Ray** — Combine Mid/Side, Azimuth Spectral Pan, HPSS, Band Crossover, and optional neural peel stages (`Demucs v4`, `BS-RoFormer`, `Mel-Band RoFormer`). Verify energy conservation (`R = mix - Σ stems`), inspect pairwise time-frequency bleed heatmaps, and apply phase-coherent residual re-injection.
- **Surgical Time-Frequency Patch Brush** — Draw rectangles directly on the interactive spectrogram to attenuate, isolate, or spectrally inpaint coughs, mic pops, cymbal bleed, or hum harmonics.
- **Explainable Signal Health Scorecard + Auto-Fix Planner** — Measures LUFS, True Peak, Crest Factor, Clipping, Stereo Phase Correlation, Noise Floor, Estimated SNR, Spectral Flatness, and 50/60 Hz hum peaks — and wires repair nodes into the DAG with one click.
- **LUFS-Matched A/B Comparator & Real-Time Null Test** — Hear `Original`, `Processed`, `Crossfade`, or `Null Diff (Original − Processed)` at matched loudness directly in the browser via Web Audio.

## Quick Start

### Backend
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
prismaudio
```

Optional neural model packs (install only what your hardware supports):
```bash
pip install -e ".[neural]"   # Demucs v4, audio-separator (BS-RoFormer/MDX-Net), DeepFilterNet
pip install -e ".[lyrics]"   # faster-whisper timestamped lyrics
pip install -e ".[midi]"     # Spotify basic-pitch audio-to-MIDI
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Tests
```bash
pytest -v
```

## License

Core engine and studio UI are licensed under the **MIT License**. See [Model Manager] inside the UI for licenses of optional third-party neural packs.
