from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.audio_splice_replay import detect_audio_splice_and_replay
from app.services.cadence_analyzer import analyze_wav_cadence

router = APIRouter(prefix="/api/audio", tags=["Voice & Deepfake Forensics"])


@router.post("/analyze")
async def analyze_audio_recording(
    file: UploadFile = File(...),
    transcript: str | None = Form(default=None),
):
    filename = (file.filename or "").lower()
    if filename and not filename.endswith(".wav"):
        raise HTTPException(
            status_code=400,
            detail="Only uncompressed PCM .wav recordings are supported.",
        )

    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    try:
        result = analyze_wav_cadence(wav_bytes=payload, transcript=transcript)
        return {"filename": file.filename or "recording.wav", **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/splice-check")
async def check_audio_splices(file: UploadFile = File(...)):
    """Detect candidate splice-point discontinuities and replay clipping indicators."""
    filename = (file.filename or "").lower()
    if filename and not filename.endswith(".wav"):
        raise HTTPException(status_code=400, detail="Only uncompressed PCM .wav recordings are supported.")
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    try:
        result = detect_audio_splice_and_replay(payload)
        return {"filename": file.filename or "recording.wav", **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc