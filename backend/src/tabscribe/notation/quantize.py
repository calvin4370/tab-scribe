"""Quantize note onsets/offsets (seconds) to ticks on the beat grid.

Per beat, choose the subdivision that best explains the onsets in it, trading timing error
against notational complexity. Triplet subdivisions are tracked so the layout can write
tuplets.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from tabscribe.notation.grid import Grid
from tabscribe.project.ir import RawNote

EPS = 0.025  # onsets this early still belong to the next beat (seconds)
SIGMA = 0.020  # timing tolerance (seconds)
COLLISION_GAP = 0.035  # two onsets this far apart should not merge

# subdivision -> complexity penalty (simple meters)
SIMPLE_SUBDIVS = {1: 0.0, 2: 0.5, 4: 1.5, 3: 2.5, 6: 4.0, 8: 5.0}
# compound meters: the beat (dotted quarter) naturally divides into 3 and 6
COMPOUND_SUBDIVS = {1: 0.0, 3: 0.5, 6: 1.5, 12: 4.0}


@dataclass
class QNote:
    note: RawNote
    tick: int
    end_tick: int


@dataclass
class Event:
    """Notes sharing one onset tick (a chord or a single note)."""

    tick: int
    end_tick: int
    notes: list[QNote] = field(default_factory=list)

    @property
    def pitches(self) -> list[int]:
        return sorted({q.note.pitch for q in self.notes})


@dataclass
class Quantized:
    events: list[Event]
    beat_subdiv: dict[int, int]  # beat index -> chosen subdivision

    def is_tuplet_beat(self, beat_index: int, compound: bool) -> bool:
        s = self.beat_subdiv.get(beat_index, 1)
        return (not compound) and s in (3, 6)


def choose_subdivisions(grid: Grid, onsets: np.ndarray, max_subdivision: int = 4,
                        compound: bool = False, prior: dict[int, int] | None = None,
                        swing: bool = False) -> dict[int, int]:
    """Pick a subdivision per beat for the given onset times."""
    table = dict(COMPOUND_SUBDIVS if compound else SIMPLE_SUBDIVS)
    if not compound and max_subdivision < 8:
        table.pop(8, None)
    if swing and not compound:
        table[3] -= 1.0
        table[6] -= 1.0
    bt = grid.beat_times
    choice: dict[int, int] = {}
    if len(onsets) == 0:
        return choice
    # assign each onset to a beat (onsets just before a beat belong to it)
    idx = np.searchsorted(bt, onsets + EPS, side="right") - 1
    idx = np.clip(idx, 0, len(bt) - 2)
    for k in np.unique(idx):
        sel = onsets[idx == k]
        b0, b1 = bt[k], bt[k + 1]
        span = b1 - b0
        f = np.clip((sel - b0) / span, 0.0, 1.0)
        best, best_cost = 1, np.inf
        for s, penalty in table.items():
            slots = np.round(f * s)
            err = (f - slots / s) * span
            cost = float(np.sum(err**2) / SIGMA**2) + penalty
            # collisions: distinct onsets snapped to the same slot
            order = np.argsort(sel)
            ss, tt = slots[order], sel[order]
            same = (np.diff(ss) == 0) & (np.diff(tt) > COLLISION_GAP)
            cost += 3.0 * int(np.sum(same))
            if prior and prior.get(int(k)) == s:
                cost -= 0.5
            if cost < best_cost:
                best, best_cost = s, cost
        choice[int(k)] = best
    return choice


def _snap(grid: Grid, t: float, subdiv: dict[int, int], default: int) -> int:
    bt, tk = grid.beat_times, grid.beat_ticks
    k = int(np.searchsorted(bt, t + EPS, side="right")) - 1
    k = max(0, min(k, len(bt) - 2))
    s = subdiv.get(k, default)
    f = min(max((t - bt[k]) / (bt[k + 1] - bt[k]), 0.0), 1.0)
    unit = (tk[k + 1] - tk[k]) / s
    return int(round(tk[k] + round(f * s) * unit))


def quantize(grid: Grid, notes: list[RawNote], *, polyphonic: bool,
             max_subdivision: int = 4, compound: bool = False,
             prior: dict[int, int] | None = None, swing: bool = False,
             max_len_ticks: int | None = None) -> Quantized:
    """Quantize notes into onset events.

    Polyphonic tracks merge simultaneous notes into chords; monophonic tracks keep the
    strongest note per onset. Durations end at the quantized offset or the next event,
    whichever is first, and are at least one grid unit.
    """
    if not notes:
        return Quantized(events=[], beat_subdiv={})
    onsets = np.array([n.onset for n in notes])
    subdiv = choose_subdivisions(grid, onsets, max_subdivision, compound, prior, swing)
    default_off = 3 if compound else 4

    by_tick: dict[int, list[QNote]] = {}
    for n in notes:
        t0 = _snap(grid, n.onset, subdiv, default_off)
        t1 = _snap(grid, n.offset, subdiv, default_off)
        by_tick.setdefault(t0, []).append(QNote(note=n, tick=t0, end_tick=t1))

    events: list[Event] = []
    for tick in sorted(by_tick):
        qs = by_tick[tick]
        if not polyphonic:
            qs = [max(qs, key=lambda q: q.note.confidence * (q.note.offset - q.note.onset))]
        else:
            seen: dict[int, QNote] = {}
            for q in qs:  # same pitch twice at one tick -> keep the longer one
                if q.note.pitch not in seen or q.end_tick > seen[q.note.pitch].end_tick:
                    seen[q.note.pitch] = q
            qs = list(seen.values())
        end = max(q.end_tick for q in qs)
        events.append(Event(tick=tick, end_tick=end, notes=qs))

    # durations: clip to the next event, enforce minimum one grid unit
    for i, ev in enumerate(events):
        unit = _unit_at(grid, ev.tick, subdiv, default_off)
        nxt = events[i + 1].tick if i + 1 < len(events) else None
        end = max(ev.end_tick, ev.tick + unit)
        if nxt is not None:
            end = min(end, nxt)
        if max_len_ticks:
            end = min(end, ev.tick + max_len_ticks)
        ev.end_tick = max(end, ev.tick + 1)
        for q in ev.notes:
            q.end_tick = ev.end_tick
    return Quantized(events=events, beat_subdiv=subdiv)


def _unit_at(grid: Grid, tick: int, subdiv: dict[int, int], default: int) -> int:
    tk = grid.beat_ticks
    k = int(np.searchsorted(tk, tick, side="right")) - 1
    k = max(0, min(k, len(tk) - 2))
    s = subdiv.get(k, default)
    return int((tk[k + 1] - tk[k]) // s)


_cache: dict[int, Quantized] = {}


def quantize_cached(grid: Grid, notes: list[RawNote], **kw) -> Quantized:
    """quantize() memoised on (grid, notes, params): most edits (capo, tuning, names, fret
    preferences) leave timing untouched, so re-arranging skips this work."""
    prior = kw.get("prior")
    key = hash((grid.beat_times.tobytes(), grid.beat_ticks.tobytes(),
                tuple((n.id, n.onset, n.offset, n.pitch, n.confidence) for n in notes),
                tuple(sorted(prior.items())) if prior else None,
                tuple(sorted((k, v) for k, v in kw.items() if k != "prior"))))
    q = _cache.get(key)
    if q is None:
        if len(_cache) > 64:
            _cache.clear()
        q = _cache[key] = quantize(grid, notes, **kw)
    return q
