"""Keys transcription with the ByteDance high-resolution piano model (Kong et al.)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from tabscribe.config import device, free_gpu
from tabscribe.models_dl import ensure
from tabscribe.project.ir import RawNote


def transcribe_keys(audio: Path, id_prefix: str = "k") -> list[RawNote]:
    import librosa
    from piano_transcription_inference import PianoTranscription, sample_rate

    ckpt = ensure("piano")
    y, _ = librosa.load(str(audio), sr=sample_rate, mono=True)
    model = PianoTranscription(device=device(), checkpoint_path=str(ckpt))
    result = model.transcribe(y, None)
    del model
    free_gpu()
    events = result.get("est_note_events", [])
    notes = []
    for i, e in enumerate(sorted(events, key=lambda e: e["onset_time"])):
        notes.append(RawNote(
            id=f"{id_prefix}{i}",
            onset=float(e["onset_time"]),
            offset=float(e["offset_time"]),
            pitch=int(e["midi_note"]),
            velocity=int(np.clip(e.get("velocity", 90), 1, 127)),
            confidence=float(np.clip(e.get("velocity", 90) / 127, 0, 1)),
        ))
    return notes
