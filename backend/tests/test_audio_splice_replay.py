import io
import math
import struct
import sys
import wave
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.audio_splice_replay import detect_audio_splice_and_replay  # noqa: E402


def _make_wav(samples: list[float], sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        packed = struct.pack(
            f"<{len(samples)}h",
            *[max(-32767, min(32767, int(s * 32767))) for s in samples],
        )
        wf.writeframes(packed)
    return buf.getvalue()


def test_detects_synthetic_splice_point_discontinuity():
    sr = 8000
    # 200ms quiet noise floor followed by 200ms loud tone -> sharp discontinuity at 200ms
    quiet = [0.02 * math.sin(2 * math.pi * 440 * i / sr) for i in range(int(sr * 0.2))]
    loud = [0.65 * math.sin(2 * math.pi * 440 * i / sr) for i in range(int(sr * 0.2))]
    spliced_wav = _make_wav(quiet + loud, sr)

    res = detect_audio_splice_and_replay(spliced_wav, frame_ms=50)
    assert res["splice_marker_count"] >= 1
    assert res["integrity_verdict"] == "suspicious_artifacts"
    assert res["splice_markers"][0]["timestamp_ms"] == 200.0


def test_continuous_tone_has_no_splice_markers():
    sr = 8000
    steady = [0.3 * math.sin(2 * math.pi * 440 * i / sr) for i in range(int(sr * 0.4))]
    clean_wav = _make_wav(steady, sr)

    res = detect_audio_splice_and_replay(clean_wav, frame_ms=50)
    assert res["splice_marker_count"] == 0
    assert res["replay_indicators"]["replay_suspected"] is False
    assert res["integrity_verdict"] == "no_strong_artifacts"
