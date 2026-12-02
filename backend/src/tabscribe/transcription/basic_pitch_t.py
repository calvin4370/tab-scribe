"""Polyphonic note transcription with Spotify Basic Pitch (ONNX model, CPU)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tabscribe.project.ir import PitchBend, RawNote

log = logging.getLogger(__name__)


@dataclass
class BPParams:
    onset_threshold: float = 0.5
    frame_threshold: float = 0.3
    min_note_ms: float = 58.0
    min_hz: float | None = None
    max_hz: float | None = None
    melodia_trick: bool = True


# instrument-specific defaults
GUITAR = BPParams(onset_threshold=0.5, frame_threshold=0.25, min_hz=70.0, max_hz=1400.0)
BASS = BPParams(onset_threshold=0.45, frame_threshold=0.3, min_hz=27.0, max_hz=400.0,
                min_note_ms=70.0)
MELODIC = BPParams(onset_threshold=0.5, frame_threshold=0.3)

_model = None


def _get_model():
    global _model
    if _model is None:
        from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
        from basic_pitch.inference import Model

        _model = Model(build_icassp_2022_model_path(FilenameSuffix.onnx))
    return _model


def note_activation(y: np.ndarray, sr: int) -> np.ndarray:
    """Raw note strength (frames x 88 pitches) for a short mono clip."""
    import tempfile

    import soundfile as sf
    from basic_pitch.inference import run_inference

    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "clip.wav"
        sf.write(f, y, sr)
        return run_inference(str(f), _get_model())["note"]


def transcribe(audio: Path, params: BPParams, id_prefix: str) -> list[RawNote]:
    from basic_pitch.inference import predict

    _, _, events = predict(
        str(audio),
        _get_model(),
        onset_threshold=params.onset_threshold,
        frame_threshold=params.frame_threshold,
        minimum_note_length=params.min_note_ms,
        minimum_frequency=params.min_hz,
        maximum_frequency=params.max_hz,
        multiple_pitch_bends=False,
        melodia_trick=params.melodia_trick,
    )
    notes = []
    for i, (start, end, pitch, amp, bends) in enumerate(sorted(events, key=lambda e: e[0])):
        notes.append(RawNote(
            id=f"{id_prefix}{i}",
            onset=float(start),
            offset=float(end),
            pitch=int(pitch),
            velocity=int(np.clip(30 + amp * 97, 1, 127)),
            confidence=float(amp),
            bends=_bends(bends, float(start), float(end)),
        ))
    return notes


def _bends(bends, start: float, end: float) -> list[PitchBend]:
    """Basic Pitch bends are in 1/3-semitone bins at ~86 fps relative to the note pitch.
    Keep a compact summary: points where the bend exceeds a quarter tone."""
    if bends is None or len(bends) == 0:
        return []
    arr = np.asarray(bends, dtype=float) / 3.0
    if np.max(np.abs(arr)) < 0.5:
        return []
    times = np.linspace(start, end, len(arr))
    # downsample to at most 8 points
    idx = np.linspace(0, len(arr) - 1, min(8, len(arr))).astype(int)
    return [PitchBend(t=float(times[i]), semitones=float(round(arr[i] * 2) / 2)) for i in idx]
