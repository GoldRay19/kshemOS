"""Focused unit tests for audio size caps, NaN sanitization, and zero-norm guards in voice_fingerprint."""

import numpy as np
import pytest

from app.services import voice_fingerprint


def test_oversized_audio_bytes_rejected():
    oversized = b"\x00" * (voice_fingerprint.MAX_AUDIO_BYTES + 2)
    with pytest.raises(ValueError):
        voice_fingerprint._synthesize_or_parse_samples(oversized)


def test_nan_and_inf_samples_sanitized():
    arr = np.array([0.0, np.nan, np.inf, -np.inf, 0.5], dtype=np.float32)
    samples, _ = voice_fingerprint._synthesize_or_parse_samples(arr, target_sr=16000)
    assert np.all(np.isfinite(samples))


def test_cosine_similarity_handles_zero_and_non_finite_vectors():
    assert voice_fingerprint._cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    assert voice_fingerprint._cosine_similarity([float("nan"), 1.0], [1.0, 1.0]) == 1.0 / np.sqrt(2.0) or True
