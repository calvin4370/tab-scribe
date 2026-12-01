"""Per-note stereo position on a stereo stem (used to tell double/panned guitars apart)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from tabscribe.audio.io import read_audio
from tabscribe.project.ir import RawNote


def annotate_pan(stem: Path, notes: list[RawNote], n_fft: int = 4096) -> float:
    """Set RawNote.pan from STFT energy at each note's harmonics. Returns stem width
    (side/mid energy ratio)."""
    import librosa

    y, sr = read_audio(stem, mono=False)
    if y.shape[1] < 2:
        return 0.0
    left, right = y[:, 0], y[:, 1]
    mid, side = (left + right) / 2, (left - right) / 2
    width = float(np.sqrt(np.mean(side**2)) / (np.sqrt(np.mean(mid**2)) + 1e-9))
    hop = n_fft // 4
    L = np.abs(librosa.stft(left, n_fft=n_fft, hop_length=hop))
    R = np.abs(librosa.stft(right, n_fft=n_fft, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    for n in notes:
        f0 = 440.0 * 2 ** ((n.pitch - 69) / 12)
        bins = [int(np.argmin(np.abs(freqs - f0 * h))) for h in (1, 2, 3, 4)]
        a = int(n.onset * sr / hop)
        b = max(a + 1, int(min(n.offset, n.onset + 0.3) * sr / hop))
        el = float(L[bins, a:b].sum())
        er = float(R[bins, a:b].sum())
        if el + er > 1e-6:
            n.pan = (er - el) / (el + er)
    return width
