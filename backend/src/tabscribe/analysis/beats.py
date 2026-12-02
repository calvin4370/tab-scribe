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


def split_slow(beats: np.ndarray, min_share: float = 0.15,
               slow_majority: float = 0.75) -> np.ndarray:
    """When the tracker switches between a tempo and half of it, use one of them throughout:
    the slow one if it covers most of the song's time, otherwise the fast one."""
    if len(beats) < 16:
        return beats
    iv = np.diff(beats)
    fast = float(np.percentile(iv, 20))
    is_fast = np.abs(iv / fast - 1) < 0.15
    is_slow = np.abs(iv / fast - 2) < 0.3
    if is_fast.mean() < min_share or is_slow.mean() < min_share:
        return beats
    slow_time, fast_time = iv[is_slow].sum(), iv[is_fast].sum()
    if slow_time > slow_majority * (slow_time + fast_time):
        return _thin_fast(beats, fast)
    mids = beats[:-1][is_slow] + iv[is_slow] / 2
    return np.sort(np.r_[beats, mids])


def _thin_fast(beats: np.ndarray, fast: float) -> np.ndarray:
    """Drop every other beat inside runs at the fast tempo."""
    keep = [float(beats[0])]
    for i in range(1, len(beats)):
        gap = beats[i] - keep[-1]
        ahead = beats[i + 1] - keep[-1] if i + 1 < len(beats) else np.inf
        # too close to the last kept beat, and the next one completes a slow beat
        if gap < 1.4 * fast and ahead < 2.5 * fast:
            continue
        keep.append(float(beats[i]))
    return np.asarray(keep)


def split_long_bars(beats: np.ndarray, downbeats: np.ndarray, tol: float = 0.07) -> np.ndarray:
    """Add a bar line halfway through bars of six or more beats with an even count."""
    if not len(downbeats):
        return downbeats
    idx = [i for i, t in enumerate(beats) if np.min(np.abs(downbeats - t)) < tol]
    extra = [beats[(a + b) // 2] for a, b in zip(idx, idx[1:], strict=False)
             if b - a in (6, 8)]
    return np.sort(np.r_[downbeats, extra])


def _thin_downbeats(beats: np.ndarray, downbeats: np.ndarray, tol: float) -> np.ndarray:
    """After dropping beats: forget bar lines on dropped beats or only 2 beats after another."""
    on = [t for t in downbeats if np.min(np.abs(beats - t)) < tol]
    idx = [int(np.argmin(np.abs(beats - t))) for t in on]
    out, last = [], -99
    for t, i in zip(on, idx, strict=True):
        if i - last >= 3:
            out.append(t)
            last = i
    return np.asarray(out)


def off_grid_share(grid: RawGrid, onsets: np.ndarray, tol: float = 0.1) -> float:
    """Share of hits that fall on neither a beat nor the middle between two beats, but
    around the quarter points. Right tempo: ~0.17; half speed: ~0.37 (real rock songs)."""
    t = np.array([b.t for b in grid.beats])
    if len(t) < 2 or not len(onsets):
        return 0.0
    j = np.searchsorted(t, onsets) - 1
    ok = (j >= 0) & (j < len(t) - 1)
    if not ok.any():
        return 0.0
    f = (onsets[ok] - t[j[ok]]) / (t[j[ok] + 1] - t[j[ok]])
    return float(((np.abs(f - 0.25) < tol) | (np.abs(f - 0.75) < tol)).mean())


def fix_half_speed(grid: RawGrid, onsets: np.ndarray, max_bpm: float = 95.0,
                   max_share: float = 0.28, min_hits: int = 100) -> RawGrid:
    """Double the tempo when the beat grid is too coarse for the drum and bass hits."""
    if grid.bpmEstimate >= max_bpm or len(onsets) < min_hits:
        return grid
    if off_grid_share(grid, onsets) <= max_share:
        return grid
    t = np.array([b.t for b in grid.beats])
    beats = np.sort(np.r_[t, (t[:-1] + t[1:]) / 2])
    down = split_long_bars(beats, np.array([b.t for b in grid.beats if b.isDownbeat]))
    out = [Beat(t=float(x), isDownbeat=bool(len(down) and np.min(np.abs(down - x)) < 1e-6))
           for x in beats]
    return RawGrid(beats=out, bpmEstimate=grid.bpmEstimate * 2, confidence=grid.confidence)


def to_grid(beats: np.ndarray, downbeats: np.ndarray, tol: float = 0.07) -> RawGrid:
    """Mark beats that coincide with a downbeat; estimate tempo and a confidence based on
    how regular the beat intervals are."""
    beats = np.sort(beats)
    faster = split_slow(beats)
    if len(faster) > len(beats):
        downbeats = split_long_bars(faster, downbeats, tol)
    elif len(faster) < len(beats):
        downbeats = _thin_downbeats(faster, downbeats, tol)
    beats = faster
    beats = steady_unstable(fill_gaps(drop_doubled(beats)))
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
