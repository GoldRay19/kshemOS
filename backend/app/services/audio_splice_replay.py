"""Deterministic WAV splice-point and replay-attack acoustic artifact detector.

Uses Python standard-library wave/struct parsing only (no unsafe deserialization or
external binary execution). Artifacts are reported as heuristic indicators and do not
prove intentional manipulation.
"""

from __future__ import annotations

import io
import math
import struct
import wave
from typing import Any


def _read_pcm16_mono(wav_bytes: bytes) -> tuple[list[float], int]:
    if not wav_bytes:
        raise ValueError("Audio payload is empty.")
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()
            if sample_width != 2:
                raise ValueError("Only 16-bit PCM WAV files are supported.")
            if channels < 1 or sample_rate <= 0:
                raise ValueError("Invalid WAV header parameters.")
            raw = wf.readframes(n_frames)
    except wave.Error as exc:
        raise ValueError(f"Malformed WAV file: {exc}") from exc

    total_samples = len(raw) // 2
    if total_samples == 0:
        raise ValueError("WAV file contains no audio samples.")
    samples = struct.unpack(f"<{total_samples}h", raw[: total_samples * 2])

    mono: list[float] = []
    scale = 32768.0
    if channels == 1:
        mono = [s / scale for s in samples]
    else:
        for i in range(0, len(samples) - channels + 1, channels):
            mono.append(sum(samples[i : i + channels]) / (channels * scale))
    return mono, sample_rate


def detect_audio_splice_and_replay(
    wav_bytes: bytes,
    *,
    frame_ms: int = 50,
    discontinuity_ratio: float = 0.65,
    min_energy_jump: float = 0.08,
) -> dict[str, Any]:
    """Analyze frame-level RMS energy discontinuities and replay clipping indicators."""
    if frame_ms < 10 or frame_ms > 500:
        raise ValueError("frame_ms must be between 10 and 500.")

    samples, sample_rate = _read_pcm16_mono(wav_bytes)
    frame_size = max(1, int(sample_rate * (frame_ms / 1000.0)))
    duration_ms = round((len(samples) / sample_rate) * 1000.0, 2)

    rms_values: list[float] = []
    for start in range(0, len(samples), frame_size):
        chunk = samples[start : start + frame_size]
        if len(chunk) < frame_size // 2:
            break
        rms = math.sqrt(sum(x * x for x in chunk) / len(chunk))
        rms_values.append(rms)

    splice_markers: list[dict[str, Any]] = []
    for idx in range(1, len(rms_values)):
        prev_rms = rms_values[idx - 1]
        curr_rms = rms_values[idx]
        diff = abs(curr_rms - prev_rms)
        denom = max(prev_rms, curr_rms, 1e-6)
        ratio = diff / denom
        if ratio >= discontinuity_ratio and diff >= min_energy_jump:
            timestamp_ms = round(idx * frame_ms, 2)
            confidence = round(min(0.99, 0.5 + 0.5 * min(1.0, diff / 0.4)), 3)
            splice_markers.append(
                {
                    "timestamp_ms": timestamp_ms,
                    "prev_rms": round(prev_rms, 4),
                    "curr_rms": round(curr_rms, 4),
                    "energy_jump": round(diff, 4),
                    "discontinuity_ratio": round(ratio, 4),
                    "confidence": confidence,
                }
            )

    clipped_samples = sum(1 for s in samples if abs(s) >= 0.98)
    clip_ratio = round(clipped_samples / len(samples), 4)
    replay_suspected = clip_ratio >= 0.05

    return {
        "sample_rate": sample_rate,
        "duration_ms": duration_ms,
        "frames_analyzed": len(rms_values),
        "splice_marker_count": len(splice_markers),
        "splice_markers": splice_markers,
        "replay_indicators": {
            "clipping_ratio": clip_ratio,
            "replay_suspected": replay_suspected,
        },
        "integrity_verdict": "suspicious_artifacts" if (splice_markers or replay_suspected) else "no_strong_artifacts",
        "assessment_note": (
            "Acoustic discontinuities and clipping ratios are heuristic indicators only; "
            "they do not prove deliberate tampering or replay attacks."
        ),
    }
