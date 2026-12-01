"""Beat grid: user grid ops, measure grouping, time<->tick mapping and tempo.

The grid is the bridge between audio time (seconds) and notation time (ticks). Beats come
from the beat tracker; downbeats decide measure boundaries; each beat spans `beat_ticks`
ticks (a quarter note in simple meters, a dotted quarter in compound meters).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from tabscribe.project.ir import Beat, RawGrid
from tabscribe.project.notated import TICKS_PER_QUARTER, MeasureHeader
from tabscribe.project.settings import GridOp

DEFAULT_BPM = 120.0


@dataclass
class MeasureSpan:
    first_beat: int  # index into Grid.beat_times
    n_beats: int
    time_sig: tuple[int, int]
    beat_ticks: int


@dataclass
class Grid:
    beat_times: np.ndarray  # seconds, strictly increasing, covers [<=0, >= song end]
    beat_ticks: np.ndarray  # tick at each beat (same length)
    measures: list[MeasureSpan] = field(default_factory=list)

    # ---- time <-> tick ------------------------------------------------------------
    def tick_at(self, t: float | np.ndarray) -> np.ndarray | float:
        bt, tk = self.beat_times, self.beat_ticks
        t_arr = np.asarray(t, dtype=float)
        out = np.interp(t_arr, bt, tk)
        # linear extrapolation beyond the ends using edge spacing
        lo = t_arr < bt[0]
        hi = t_arr > bt[-1]
        if np.any(lo):
            slope = (tk[1] - tk[0]) / (bt[1] - bt[0])
            out = np.where(lo, tk[0] + (t_arr - bt[0]) * slope, out)
        if np.any(hi):
            slope = (tk[-1] - tk[-2]) / (bt[-1] - bt[-2])
            out = np.where(hi, tk[-1] + (t_arr - bt[-1]) * slope, out)
        return float(out) if np.ndim(out) == 0 else out

    def time_at(self, tick: float | np.ndarray) -> np.ndarray | float:
        bt, tk = self.beat_times, self.beat_ticks
        tick_arr = np.asarray(tick, dtype=float)
        out = np.interp(tick_arr, tk, bt)
        hi = tick_arr > tk[-1]
        if np.any(hi):
            slope = (bt[-1] - bt[-2]) / (tk[-1] - tk[-2])
            out = np.where(hi, bt[-1] + (tick_arr - tk[-1]) * slope, out)
        return float(out) if np.ndim(out) == 0 else out

    def beat_index_at(self, t: float) -> int:
        """Index of the beat interval containing time t (clamped)."""
        i = int(np.searchsorted(self.beat_times, t, side="right")) - 1
        return max(0, min(i, len(self.beat_times) - 2))

    @property
    def total_ticks(self) -> int:
        if not self.measures:
            return 0
        last = self.measures[-1]
        return int(self.beat_ticks[last.first_beat]) + last.n_beats * last.beat_ticks


# ---------------------------------------------------------------------------------------
# Grid ops (user edits)
# ---------------------------------------------------------------------------------------

def apply_grid_ops(raw: RawGrid, ops: list[GridOp]) -> RawGrid:
    beats = [Beat(t=b.t, isDownbeat=b.isDownbeat) for b in raw.beats]
    for op in ops:
        if op.op == "double":
            beats = _double(beats)
        elif op.op == "halve":
            beats = _halve(beats)
        elif op.op == "shift_downbeat":
            beats = _shift_downbeats(beats, int(op.value or 1))
        elif op.op == "nudge":
            dt = float(op.value or 0) / 1000.0
            beats = [Beat(t=b.t + dt, isDownbeat=b.isDownbeat) for b in beats]
        elif op.op == "constant_tempo":
            beats = _constant(beats, op.value)
        elif op.op == "set_timesig":
            pass  # handled at measure grouping time
    bpm = _median_bpm([b.t for b in beats])
    return RawGrid(beats=beats, bpmEstimate=bpm, confidence=raw.confidence)


def _double(beats: list[Beat]) -> list[Beat]:
    out: list[Beat] = []
    for a, b in zip(beats, beats[1:], strict=False):
        out.append(a)
        out.append(Beat(t=(a.t + b.t) / 2, isDownbeat=False))
    if beats:
        out.append(beats[-1])
    return out


def _halve(beats: list[Beat]) -> list[Beat]:
    # keep every other beat, phase-aligned so that downbeats survive
    first_db = next((i for i, b in enumerate(beats) if b.isDownbeat), 0)
    phase = first_db % 2
    return [b for i, b in enumerate(beats) if i % 2 == phase]


def _shift_downbeats(beats: list[Beat], n: int) -> list[Beat]:
    flags = [b.isDownbeat for b in beats]
    k = len(flags)
    shifted = [flags[(i - n) % k] if 0 <= i - n < k else False for i in range(k)]
    return [Beat(t=b.t, isDownbeat=f) for b, f in zip(beats, shifted, strict=True)]


def _constant(beats: list[Beat], bpm: float | None) -> list[Beat]:
    if len(beats) < 2:
        return beats
    times = [b.t for b in beats]
    bpm = float(bpm) if bpm else _median_bpm(times)
    period = 60.0 / bpm
    anchor = next((b.t for b in beats if b.isDownbeat), beats[0].t)
    meter = _mode_beats_per_bar(beats) or 4
    start, end = times[0], times[-1]
    n_before = int(np.floor((anchor - start) / period + 1e-6))
    first = anchor - n_before * period
    n = int(np.floor((end - first) / period)) + 1
    return [Beat(t=first + i * period, isDownbeat=((i - n_before) % meter == 0))
            for i in range(n)]


def _median_bpm(times: list[float]) -> float:
    if len(times) < 2:
        return DEFAULT_BPM
    d = np.diff(times)
    d = d[d > 0]
    return float(60.0 / np.median(d)) if len(d) else DEFAULT_BPM


def _mode_beats_per_bar(beats: list[Beat]) -> int | None:
    idx = [i for i, b in enumerate(beats) if b.isDownbeat]
    counts = [b - a for a, b in zip(idx, idx[1:], strict=False) if 2 <= b - a <= 7]
    if not counts:
        return None
    return Counter(counts).most_common(1)[0][0]


# ---------------------------------------------------------------------------------------
# Measures
# ---------------------------------------------------------------------------------------

def build_grid(raw: RawGrid, duration_sec: float, ops: list[GridOp] | None = None,
               compound: bool = False) -> Grid:
    """Build a Grid from (possibly edited) raw beats covering [0, duration_sec]."""
    ops = ops or []
    edited = apply_grid_ops(raw, ops)
    beats = edited.beats
    if len(beats) < 2:
        period = 60.0 / DEFAULT_BPM
        n = int(np.ceil(max(duration_sec, period) / period)) + 1
        beats = [Beat(t=i * period, isDownbeat=(i % 4 == 0)) for i in range(n)]

    meter = _mode_beats_per_bar(beats) or 4
    ts_overrides = [op for op in ops if op.op == "set_timesig"]

    # Measure boundaries in beat indices, re-anchoring to persistent downbeat shifts.
    db = np.array([b.isDownbeat for b in beats])
    first_db = int(np.argmax(db)) if db.any() else 0
    times = [b.t for b in beats]

    # extend backwards so the first measure starts at or before t=0 (pickup padded)
    p0 = times[1] - times[0]
    pre = 0
    while times[0] > 1e-6 or (first_db + pre) % meter != 0:
        times.insert(0, times[0] - p0)
        pre += 1
    first_db += pre
    db = np.concatenate([np.zeros(pre, dtype=bool), db])
    # the first downbeat must be a measure start: drop whole measures before t=0
    start = first_db % meter
    while start + meter <= first_db and times[start + meter] <= 0:
        start += meter
    # extend forwards to cover the song end plus a full last measure
    p1 = times[-1] - times[-2]
    while times[-1] < duration_sec:
        times.append(times[-1] + p1)
        db = np.append(db, False)

    starts = _group_measures(db, start, len(times), meter)

    # apply user time-signature overrides (measure ranges, 1-based) by regrouping
    for op in ts_overrides:
        num = int((op.value or [4, 4])[0])
        lo = (op.fromMeasure or 1) - 1
        hi = (op.toMeasure or len(starts)) - 1
        if 0 <= lo < len(starts):
            begin = starts[lo]
            end_beat = starts[hi + 1] if hi + 1 < len(starts) else len(times) - 1
            regrouped = list(range(begin, end_beat, num))
            starts = starts[:lo] + regrouped + [s for s in starts if s >= end_beat]

    # make sure the final measure is complete (pad beats forward)
    last_len = meter
    while len(times) - 1 < starts[-1] + last_len:
        times.append(times[-1] + p1)

    beat_unit_ticks = TICKS_PER_QUARTER * 3 // 2 if compound else TICKS_PER_QUARTER
    measures: list[MeasureSpan] = []
    for i, s in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else s + last_len
        n = nxt - s
        ts = (n * 3, 8) if compound else (n, 4)
        measures.append(MeasureSpan(first_beat=s, n_beats=n, time_sig=ts,
                                    beat_ticks=beat_unit_ticks))

    times_arr = np.array(times[starts[0]:], dtype=float)
    shift = starts[0]
    for m in measures:
        m.first_beat -= shift
    ticks = np.arange(len(times_arr), dtype=float) * beat_unit_ticks
    return Grid(beat_times=times_arr, beat_ticks=ticks, measures=measures)


def _group_measures(db: np.ndarray, start: int, n_total: int, meter: int,
                    persist: int = 3) -> list[int]:
    """Measure start indices every `meter` beats, inserting a short measure when the
    tracker's downbeats are consistently offset for `persist` consecutive measures."""
    starts = [start]
    i = start
    while i + meter < n_total:
        nxt = i + meter
        offs = []
        for k in range(persist):
            j = nxt + k * meter
            window = [o for o in range(-(meter // 2), meter - meter // 2)
                      if 0 <= j + o < len(db) and db[j + o]]
            offs.append(window[0] if window else None)
        if not db[nxt] and offs and all(o is not None and o == offs[0] and o != 0 for o in offs):
            short = (nxt + offs[0]) - i
            if 1 <= short <= 7:
                nxt = i + short
        starts.append(nxt)
        i = nxt
    return starts


# ---------------------------------------------------------------------------------------
# Tempo
# ---------------------------------------------------------------------------------------

def measure_headers(grid: Grid, tempo_mode: str = "auto") -> list[MeasureHeader]:
    """Measure headers with integer GP tempos.

    auto: constant tempo when beat spacing varies < 3%, else per-measure tempo with error
    diffusion so that cumulative playback time tracks the audio.
    """
    bt = grid.beat_times
    out: list[MeasureHeader] = []
    secs, bpms = [], []
    for m in grid.measures:
        t0 = float(bt[m.first_beat])
        t1 = float(bt[min(m.first_beat + m.n_beats, len(bt) - 1)])
        dur = max(t1 - t0, 1e-3)
        quarters = m.n_beats * m.beat_ticks / TICKS_PER_QUARTER
        secs.append(t0)
        bpms.append(60.0 * quarters / dur)
    bpms_arr = np.array(bpms)
    med = float(np.median(bpms_arr)) if len(bpms_arr) else 120.0
    if tempo_mode == "follow":
        ints, carry = [], 0.0
        for bpm in bpms:  # error diffusion keeps cumulative playback time on the audio
            target = bpm + carry
            chosen = max(20, min(400, int(round(target))))
            carry = target - chosen
            ints.append(chosen)
    elif tempo_mode == "constant":
        ints = [int(round(med))] * len(bpms)
    else:
        ints = _tempo_sections(bpms_arr)

    tick = 0
    for i, m in enumerate(grid.measures):
        out.append(MeasureHeader(number=i + 1, startTick=tick, startSec=secs[i],
                                 timeSig=m.time_sig, tempoBpm=ints[i]))
        tick += m.n_beats * m.beat_ticks
    return out


def _tempo_sections(bpms: np.ndarray, rel: float = 0.04, min_len: int = 8) -> list[int]:
    """Piecewise-constant tempo. Most songs have one tempo; a new section needs at least
    `min_len` measures whose (median-smoothed) tempo differs from the song tempo by more
    than `rel`. Short wobbles (rubato intros, fills, endings) are absorbed."""
    n = len(bpms)
    if n == 0:
        return []
    k = 2
    smooth = np.array([np.median(bpms[max(0, i - k):i + k + 1]) for i in range(n)])
    song = float(np.median(bpms))
    # label each measure with a tempo level: the song tempo, or its own smoothed value
    levels = np.where(np.abs(smooth - song) / song <= rel, song, smooth)
    # group consecutive measures whose levels agree within `rel`
    sections: list[list[int]] = [[0, 1]]
    for i in range(1, n):
        a, _ = sections[-1]
        ref = float(np.median(levels[a:i]))
        if abs(levels[i] - ref) / ref <= rel:
            sections[-1][1] = i + 1
        else:
            sections.append([i, i + 1])
    # absorb short sections into the song tempo
    tempos: list[float] = []
    for a, b in sections:
        lvl = float(np.median(levels[a:b]))
        tempos.extend([song if (b - a) < min_len else lvl] * (b - a))
    out: list[int] = []
    for a, b in _runs(tempos):
        t = song if tempos[a] == song else float(np.median(bpms[a:b]))
        out.extend([max(20, min(400, int(round(t))))] * (b - a))
    return out


def _runs(values: list[float]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(values) + 1):
        if i == len(values) or abs(values[i] - values[start]) > 1e-9:
            runs.append((start, i))
            start = i
    return runs
