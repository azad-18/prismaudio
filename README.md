# PrismAudio

[![License: MIT](https://img.shields.io/badge/License-MIT-3ecf8e.svg)](LICENSE)
[![Lighthouse](https://img.shields.io/badge/Lighthouse-100%20%7C%20100%20%7C%20100%20%7C%20100-f0a020.svg)](#benchmarks--quality)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-2ec4d6.svg)](pyproject.toml)
[![React 19](https://img.shields.io/badge/React-19-84a9dc.svg)](frontend/package.json)

An original, **100% open-source**, node-based audio separation, surgical repair, explainable diagnostics, and mastering studio — built as a free, transparent, CPU-friendly alternative to closed tools like iZotope RX, Moises, LALAL.AI, and RipX.

![PrismAudio Studio DAG Canvas & Spectrogram](docs/screenshots/studio-dag-spectrogram.png)

## Screenshots

| Explainable Health Scorecard & Auto-Fix | Bleed X-Ray & Energy Conservation |
| :---: | :---: |
| ![Health Scorecard and Auto-Fix Plan](docs/screenshots/health-autofix.png) | ![Bleed X-Ray Verifier](docs/screenshots/bleed-xray.png) |

| 4-Stem Live Web Audio Mixer |
| :---: |
| ![Stem Mixer Console](docs/screenshots/stem-mixer.png) |

## What Makes PrismAudio Different

- **Visual Audio DAG with Content-Addressed Caching** — Wire non-destructive processing pipelines (`*.prismaudio.json` recipes). Every node is cached by a SHA-256 key of its inputs and parameters so tweaking a downstream EQ, mask, or remix ratio finishes in milliseconds.
- **Hybrid Physics + AI Cascade & Bleed X-Ray** — Combine Mid/Side, Azimuth Spectral Pan, HPSS, Band Crossover, and optional neural peel stages (`Demucs v4`, `BS-RoFormer`, `Mel-Band RoFormer`). Verify energy conservation (`R = mix - Σ stems`), inspect pairwise time-frequency bleed heatmaps, and apply phase-coherent residual re-injection.
- **Surgical Time-Frequency Patch Brush** — Draw rectangles directly on the interactive spectrogram to attenuate, isolate, or spectrally inpaint coughs, mic pops, cymbal bleed, or hum harmonics.
- **Explainable Signal Health Scorecard + Auto-Fix Planner** — Measures LUFS, True Peak, Crest Factor, Clipping, Stereo Phase Correlation, Noise Floor, Estimated SNR, Spectral Flatness, and 50/60 Hz hum peaks — and wires repair nodes into the DAG with one click.
- **LUFS-Matched A/B Comparator & Real-Time Null Test** — Hear `Original`, `Processed`, `Crossfade`, or `Null Diff (Original − Processed)` at matched loudness directly in the browser via Web Audio.

## Benchmarks & Quality

- **Fast 3G + 4× CPU LCP:** `997 ms` (zero render-blocking CSS — critical stylesheet inlined into `index.html`, `11.88 kB` gzip)
- **CLS:** `0.00`
- **Lighthouse (Desktop & Mobile):** `100` Accessibility · `100` Best Practices · `100` SEO · `100` Agentic Browsing (`0` failed audits)
- **Automated Tests:** Passing (`pytest -v`) including energy conservation, SNR improvement, hum attenuation, de-clipping, caching, env-leak protection, audit regressions, and public-hosting security limits.

## Quick Start

### Backend
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # optional; never commit .env
prismaudio
```

Optional neural model packs (install only what your hardware supports):
```bash
pip install -e ".[neural]"   # Demucs v4, audio-separator (BS-RoFormer/MDX-Net), DeepFilterNet
pip install -e ".[lyrics]"   # faster-whisper timestamped lyrics
pip install -e ".[midi]"     # Spotify basic-pitch audio-to-MIDI
```

### Frontend (requires Node.js 20+)
```bash
cd frontend
npm install
npm run dev
```

### Tests
```bash
pytest -v
```

## Public Hosting & Docker

Build and run the self-contained multi-stage container (includes `ffmpeg`, `libsndfile1`, prebuilt studio UI, and non-root runtime user):

```bash
docker build -t prismaudio .
docker run -p 8000:8000 -e PRISMAUDIO_PUBLIC_MODE=true prismaudio
```

Supported environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PRISMAUDIO_PUBLIC_MODE` | *(off)* | Disables disk-writing `POST /api/recipes` & `DELETE /api/cache` unless `PRISMAUDIO_ADMIN_TOKEN` is supplied, and hides internal tracebacks in error responses. |
| `PRISMAUDIO_ADMIN_TOKEN` | *(unset)* | Required `x-admin-token` header for `POST /api/recipes` and `DELETE /api/cache`. |
| `PRISMAUDIO_CORS_ORIGINS` | `*` | Comma-separated allowed CORS origins. Credentials are disabled when `*` is used. |
| `PRISMAUDIO_MAX_UPLOAD_MB` | `50` | Maximum streamed audio/video upload size in MB (returns HTTP 413 if exceeded). |
| `PRISMAUDIO_MAX_DURATION_SEC` | `600` | Maximum uploaded audio duration in seconds. |
| `PRISMAUDIO_MAX_GRAPH_NODES` | `40` | Maximum nodes allowed per DAG execution or validation request. |
| `PRISMAUDIO_MAX_EXPORT_ARTIFACTS` | `12` | Maximum stems allowed per ZIP export request. |

## License

Core engine and studio UI are licensed under the **MIT License**. See [Model Manager] inside the UI for licenses of optional third-party neural packs.
