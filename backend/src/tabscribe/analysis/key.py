"""Key detection (Krumhansl-Schmuckler) from transcribed notes."""

from __future__ import annotations

import numpy as np

from tabscribe.project.ir import RawNote

_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

# number of sharps (negative = flats) for major keys by tonic pitch class
_MAJOR_SHARPS = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 5: -1, 10: -2, 3: -3, 8: -4, 1: -5}


def detect_key(notes: list[RawNote]) -> tuple[int, str, float]:
    """Return (tonic pitch class, 'major'|'minor', confidence 0..1)."""
    hist = np.zeros(12)
    for n in notes:
        hist[n.pitch % 12] += max(0.05, n.offset - n.onset)
    if hist.sum() == 0:
        return 0, "major", 0.0
    scores = []
    for tonic in range(12):
        for mode, prof in (("major", _MAJOR), ("minor", _MINOR)):
            r = np.corrcoef(hist, np.roll(prof, tonic))[0, 1]
            scores.append((r, tonic, mode))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    conf = float(np.clip((best[0] - second[0]) * 5, 0, 1))
    return best[1], best[2], conf


def key_signature(tonic: int, mode: str) -> int:
    """Sharps (positive) / flats (negative) for the key."""
    major_tonic = (tonic + 3) % 12 if mode == "minor" else tonic
    return _MAJOR_SHARPS[major_tonic]
