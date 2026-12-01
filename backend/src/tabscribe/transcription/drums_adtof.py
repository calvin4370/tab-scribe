"""Drum transcription with ADTOF (PyTorch port of Zehren et al.'s Frame_RNN).

Five classes: kick, snare, tom, hi-hat, cymbal. Tom pitch hints come from the spectral
centroid of the drum stem around each tom hit (used later to split high/mid/low toms).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from tabscribe.config import device, free_gpu
from tabscribe.project.ir import RawNote

_LABEL_TO_CLASS = {35: "kick", 38: "snare", 47: "tom", 42: "hihat", 49: "cymbal"}


def transcribe_drums(audio: Path, id_prefix: str = "d") -> list[RawNote]:
    import adtof_pytorch as a
    import torch

    model = a.create_frame_rnn_model(a.calculate_n_bins())
    model.eval()
    w = a.get_default_weights_path()
    if w:
        model = a.load_pytorch_weights(model, str(w), strict=False)
    dev = device()
    model.to(dev)
    x = a.load_audio_for_model(str(audio)).to(dev)
    with torch.no_grad():
        pred = model(x).cpu().numpy()
    del model, x
    free_gpu()

    picker = a.PeakPicker(thresholds=a.FRAME_RNN_THRESHOLDS, fps=100)
    peaks = picker.pick(pred, labels=a.LABELS_5, label_offset=0)[0]
    act = pred[0]  # [time, classes]
    label_index = {lab: i for i, lab in enumerate(a.LABELS_5)}

    notes: list[RawNote] = []
    hints = _tom_hints(audio, peaks.get(47, []))
    for label, times in peaks.items():
        cls = _LABEL_TO_CLASS.get(int(label))
        if cls is None:
            continue
        ci = label_index[int(label)]
        for t in times:
            frame = min(int(round(t * 100)), len(act) - 1)
            strength = float(act[frame, ci])
            notes.append(RawNote(
                id="",
                onset=float(t),
                offset=float(t) + 0.1,
                pitch=int(hints.get(round(float(t), 3), 0)) if cls == "tom" else int(label),
                velocity=int(np.clip(50 + strength * 77, 1, 127)),
                confidence=strength,
                drumClass=cls,
            ))
    notes.sort(key=lambda n: (n.onset, n.pitch))
    for i, n in enumerate(notes):
        n.id = f"{id_prefix}{i}"
    return notes


def _tom_hints(audio: Path, times: list[float]) -> dict[float, int]:
    """Map tom hit time -> pseudo-pitch (MIDI of spectral centroid) for clustering."""
    if not times:
        return {}
    import librosa

    from tabscribe.audio.io import read_audio

    y, sr = read_audio(audio, mono=True)
    out = {}
    for t in times:
        a = int(t * sr)
        seg = y[a:a + int(0.12 * sr)]
        if len(seg) < 512:
            continue
        c = librosa.feature.spectral_centroid(y=seg, sr=sr).mean()
        out[round(float(t), 3)] = int(librosa.hz_to_midi(max(c, 20.0)))
    return out
