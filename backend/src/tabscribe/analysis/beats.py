"""Beat and downbeat tracking with Beat This! (CPJKU, ISMIR 2024)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from tabscribe.config import device, free_gpu
from tabscribe.project.ir import Beat, RawGrid


def track_beats(audio: Path) -> RawGrid:
    from beat_this.inference import File2Beats

    f2b = File2Beats(checkpoint_path="final0", device=device(), dbn=False)
    beats, downbeats = f2b(str(audio))
    del f2b
    free_gpu()
    return to_grid(np.asarray(beats, dtype=float), np.asarray(downbeats, dtype=float))


def drop_doubled(beats: np.ndarray, min_ratio: float = 0.7) -> np.ndarray:
    """Remove beats the tracker inserted at double tempo (intervals ~half the period)."""
    if len(beats) < 3:
        return beats
    period = float(np.median(np.diff(beats)))
    keep = [beats[0]]
    for t in beats[1:]:
        if t - keep[-1] >= min_ratio * period:
            keep.append(t)
    return np.asarray(keep)


def fill_gaps(beats: np.ndarray, max_mult: int = 4096) -> np.ndarray:
    """Insert evenly spaced beats into gaps that are ~k times the beat period (the tracker
    skips beats in sparse or half-time passages and drops out entirely without drums)."""
    if len(beats) < 3:
        return beats
    out = [beats[0]]
    iv = np.diff(beats)
    global_period = float(np.median(iv))
    for i, d in enumerate(iv):
        lo, hi = max(0, i - 8), min(len(iv), i + 9)
        # half-time passages make the local median double: compare with the global level
        local = min(float(np.median(iv[lo:hi])), global_period)
        k = int(round(d / local))
        if 2 <= k <= max_mult and (k > 8 or abs(d / k - local) < 0.2 * local):
            out.extend(beats[i] + d * j / k for j in range(1, k))
        out.append(beats[i + 1])
    return np.asarray(out)


def steady_unstable(beats: np.ndarray, window: int = 8, max_cv: float = 0.06,
                    tempo_tol: float = 0.08) -> np.ndarray:
    """Replace erratic stretches (e.g. drumless intros where the tracker wobbles) with an
    even grid between the stable beats on either side, when their average tempo matches
    the song's. Genuine tempo changes keep a low local variance and are left alone."""
    n = len(beats)
    if n < 2 * window:
        return beats
    iv = np.diff(beats)
    period = float(np.median(iv))
    unstable = np.zeros(n - 1, dtype=bool)
    for i in range(n - 1):
        w = iv[max(0, i - window // 2):i + window // 2 + 1]
        # jitter = typical change between consecutive intervals; a clean tempo change has
        # one jump (median ~0), a wobbling tracker jumps constantly
        unstable[i] = len(w) > 2 and np.median(np.abs(np.diff(w))) / np.mean(w) > max_cv
    out = beats.copy()
    i = 0
    while i < n - 1:
        if not unstable[i]:
            i += 1
            continue
        j = i
        while j < n - 1 and unstable[j]:
            j += 1
        a, b = i, j  # beats a..b span the unstable intervals [i, j)
        span = beats[b] - beats[a]
        k = b - a
        if k >= 2 and abs(span / k - period) / period < tempo_tol:
            out[a:b + 1] = np.linspace(beats[a], beats[b], k + 1)
        i = j
    return out


def to_grid(beats: np.ndarray, downbeats: np.ndarray, tol: float = 0.07) -> RawGrid:
    """Mark beats that coincide with a downbeat; estimate tempo and a confidence based on
    how regular the beat intervals are."""
    beats = steady_unstable(fill_gaps(drop_doubled(np.sort(beats))))
    out = []
    for t in beats:
        is_db = bool(len(downbeats) and np.min(np.abs(downbeats - t)) < tol)
        out.append(Beat(t=float(t), isDownbeat=is_db))
    if len(beats) >= 2:
        d = np.diff(beats)
        bpm = float(60.0 / np.median(d))
        cv = float(np.std(d) / np.mean(d))
        conf = float(max(0.0, 1.0 - cv * 5))
    else:
        bpm, conf = 120.0, 0.0
    return RawGrid(beats=out, bpmEstimate=bpm, confidence=conf)
