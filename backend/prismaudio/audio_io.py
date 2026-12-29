"""Audio loading, saving, resampling, spectrogram generation, and waveform peak extraction."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import ndimage, signal

from .config import build_safe_subprocess_env, get_env_float


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_stereo(audio: np.ndarray) -> np.ndarray:
    """Return float32 array of shape (samples, 2)."""
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 1:
        return np.stack([arr, arr], axis=-1)
    if arr.shape[1] == 1:
        return np.repeat(arr, 2, axis=1)
    if arr.shape[1] > 2:
        return arr[:, :2]
    return arr


def _atomic_sf_write(path: Path, arr: np.ndarray, sr: int, subtype: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent),
            prefix=f".{path.stem}.",
            suffix=path.suffix or ".wav",
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        sf.write(str(tmp_path), arr, sr, subtype=subtype)
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return path


def load_audio(path: Path, target_sr: int | None = None) -> tuple[np.ndarray, int]:
    """Load audio as float32 stereo array (samples, 2), falling back to ffmpeg for exotic formats."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:  # noqa: BLE001
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin is None:
            raise RuntimeError(f"Unsupported audio format for soundfile and ffmpeg is missing: {path.name}")
        resolved_src = path.resolve()
        max_decode_sec = int(get_env_float("PRISMAUDIO_MAX_DURATION_SEC", 600.0, minimum=1.0, maximum=7200.0)) + 5
        tmp_wav: Path | None = None
        try:
            fd, tmp_name = tempfile.mkstemp(prefix="prismaudio_dec_", suffix=".wav")
            os.close(fd)
            tmp_wav = Path(tmp_name)
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-y",
                "-protocol_whitelist",
                "file",
                "-i",
                str(resolved_src),
                "-t",
                str(max_decode_sec),
                "-acodec",
                "pcm_f32le",
                "-ac",
                "2",
                str(tmp_wav),
            ]
            try:
                subprocess.run(
                    cmd,
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                    env=build_safe_subprocess_env(),
                )
            except subprocess.TimeoutExpired:
                raise RuntimeError("Audio decode timed out.") from None
            data, sr = sf.read(str(tmp_wav), dtype="float32", always_2d=True)
        finally:
            if tmp_wav is not None:
                tmp_wav.unlink(missing_ok=True)

    audio = ensure_stereo(data)
    if target_sr is not None and sr != target_sr:
        gcd = np.gcd(sr, target_sr)
        audio = signal.resample_poly(audio, target_sr // gcd, sr // gcd, axis=0).astype(np.float32)
        sr = target_sr
    return audio, int(sr)


def save_audio(path: Path, audio: np.ndarray, sr: int, subtype: str = "FLOAT") -> Path:
    arr = ensure_stereo(audio)
    # Guard against NaN/Inf from numerical edge cases
    arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    return _atomic_sf_write(path, arr, sr, subtype=subtype)


def save_playback_wav(path: Path, audio: np.ndarray, sr: int) -> Path:
    """Save 16-bit PCM WAV clamped cleanly to [-1, 1] for universal browser playback."""
    arr = np.clip(np.nan_to_num(ensure_stereo(audio), nan=0.0), -1.0, 1.0)
    return _atomic_sf_write(path, arr, sr, subtype="PCM_16")


def measure_lufs(audio: np.ndarray, sr: int) -> float:
    """Compute ITU-R BS.1770-4 integrated loudness, with RMS fallback for very short clips."""
    arr = ensure_stereo(audio).astype(np.float64)
    if len(arr) < int(0.45 * sr):
        rms = float(np.sqrt(np.mean(arr**2) + 1e-12))
        return float(max(-70.0, 20.0 * np.log10(rms + 1e-12)))
    try:
        meter = pyln.Meter(sr)
        val = float(meter.integrated_loudness(arr))
        if not np.isfinite(val):
            return -70.0
        return float(np.clip(val, -70.0, 10.0))
    except Exception:  # noqa: BLE001
        rms = float(np.sqrt(np.mean(arr**2) + 1e-12))
        return float(max(-70.0, 20.0 * np.log10(rms + 1e-12)))


def measure_peak_db(audio: np.ndarray) -> float:
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    return float(max(-90.0, 20.0 * np.log10(peak + 1e-12)))


def measure_true_peak_db(audio: np.ndarray) -> float:
    """Compute 4x oversampled true peak level in dBTP (ITU-R BS.1770-4 style)."""
    arr = ensure_stereo(audio)
    if arr.size == 0 or arr.shape[0] == 0:
        return -90.0
    sample_peak = float(np.max(np.abs(arr)))
    oversampled = signal.resample_poly(arr, 4, 1, axis=0)
    os_peak = float(np.max(np.abs(oversampled))) if oversampled.size else 0.0
    peak = max(sample_peak, os_peak)
    return float(max(-90.0, 20.0 * np.log10(peak + 1e-12)))


def measure_rms_db(audio: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)) + 1e-12)) if audio.size else 0.0
    return float(max(-90.0, 20.0 * np.log10(rms + 1e-12)))


def soft_limit(audio: np.ndarray, ceiling_db: float = -1.0) -> np.ndarray:
    """4x oversampled lookahead true-peak limiter respecting target ceiling in dBTP."""
    ceiling = float(10.0 ** (ceiling_db / 20.0))
    arr = ensure_stereo(audio)
    n_samples = arr.shape[0]
    if arr.size == 0 or n_samples == 0:
        return arr.astype(np.float32)

    oversampled = signal.resample_poly(arr, 4, 1, axis=0)
    os_mag = np.max(np.abs(oversampled), axis=1)
    sample_mag = np.max(np.abs(arr), axis=1)
    if float(np.max(os_mag)) <= ceiling and float(np.max(sample_mag)) <= ceiling:
        return arr.astype(np.float32)

    os_env = ndimage.maximum_filter1d(os_mag, size=65, mode="nearest")
    needed = n_samples * 4
    if os_env.size >= needed:
        env = os_env[:needed].reshape(n_samples, 4).max(axis=1)
    else:
        padded = np.pad(os_env, (0, needed - os_env.size), mode="edge")
        env = padded.reshape(n_samples, 4).max(axis=1)
    env = np.maximum(env, sample_mag)

    req_gain = np.where(env > ceiling, ceiling / np.maximum(env, 1e-12), 1.0).astype(np.float64)
    deficit = np.maximum(0.0, 1.0 - req_gain)
    hold_win = min(n_samples, 129)
    smooth_win = min(n_samples, 65)
    if hold_win >= 3 and smooth_win >= 3:
        held = ndimage.maximum_filter1d(deficit, size=hold_win, mode="nearest")
        smooth_def = ndimage.uniform_filter1d(held, size=smooth_win, mode="nearest")
        gain = np.minimum(req_gain, 1.0 - smooth_def)
    else:
        gain = req_gain

    out = (arr * gain[:, None].astype(np.float32)).astype(np.float32)
    # Final true-peak guard against tiny inter-sample overshoot from gain modulation.
    os_out = signal.resample_poly(out, 4, 1, axis=0)
    out_tp = max(
        float(np.max(np.abs(out))) if out.size else 0.0,
        float(np.max(np.abs(os_out))) if os_out.size else 0.0,
    )
    if out_tp > ceiling and out_tp > 0.0:
        out = (out * (ceiling / out_tp)).astype(np.float32)
    return out


def compute_waveform_peaks(audio: np.ndarray, num_buckets: int = 240) -> list[float]:
    mono = np.mean(ensure_stereo(audio), axis=1)
    if mono.size == 0:
        return [0.0] * num_buckets
    bucket_size = max(1, int(np.ceil(mono.size / num_buckets)))
    peaks = []
    for i in range(0, mono.size, bucket_size):
        chunk = mono[i : i + bucket_size]
        peaks.append(round(float(np.max(np.abs(chunk))), 4))
    if len(peaks) < num_buckets:
        peaks.extend([0.0] * (num_buckets - len(peaks)))
    return peaks[:num_buckets]


def compute_spectrogram_matrix(
    audio: np.ndarray,
    sr: int,
    n_fft: int = 1024,
    hop_length: int = 512,
    max_time_bins: int = 220,
    max_freq_bins: int = 96,
) -> dict:
    """Return a compact log-frequency magnitude spectrogram (dB) for fast browser Canvas rendering."""
    mono = np.mean(ensure_stereo(audio), axis=1)
    duration = float(len(mono) / max(sr, 1))
    freqs, _times, zxx = signal.stft(
        mono,
        fs=sr,
        nperseg=n_fft,
        noverlap=n_fft - hop_length,
        window="hann",
    )
    mag_db = 20.0 * np.log10(np.abs(zxx) + 1e-6)
    mag_db = np.clip(mag_db, -90.0, 0.0)

    # Map linear FFT bins onto perceptually spaced log-frequency bins (40 Hz -> Nyquist)
    f_min = 40.0
    f_max = float(sr / 2.0)
    log_edges = np.geomspace(f_min, f_max, max_freq_bins)
    freq_indices = np.clip(np.searchsorted(freqs, log_edges), 0, len(freqs) - 1)
    log_spec = mag_db[freq_indices, :]

    # Downsample time axis cleanly by taking max per bin so transients remain crisp
    t_bins = log_spec.shape[1]
    if t_bins > max_time_bins:
        edges = np.linspace(0, t_bins, max_time_bins + 1, dtype=int)
        ds = np.zeros((max_freq_bins, max_time_bins), dtype=np.float32)
        for idx in range(max_time_bins):
            s0, s1 = edges[idx], max(edges[idx] + 1, edges[idx + 1])
            ds[:, idx] = np.max(log_spec[:, s0:s1], axis=1)
        log_spec = ds

    return {
        "duration_sec": round(duration, 4),
        "sample_rate": sr,
        "f_min": f_min,
        "f_max": f_max,
        "freq_bins": int(log_spec.shape[0]),
        "time_bins": int(log_spec.shape[1]),
        "db_min": -90.0,
        "db_max": 0.0,
        "freqs": [round(float(f), 1) for f in log_edges],
        # Row 0 is lowest frequency; serialize quantized integers (-900..0) for tiny JSON payloads
        "matrix": np.round(log_spec, 1).tolist(),
    }
