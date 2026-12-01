"""Lay quantized events out as notated measures: rests, ties, tuplets.

Input events carry already-fretted notes (string/fret/pitch). Each event spans
[tick, end_tick); spans are cut at barlines and at the edges of triplet beats, then each
piece is written with conventional durations. Pieces after the first are tied.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tabscribe.notation.durations import MIN_TICKS, split_span
from tabscribe.notation.grid import Grid
from tabscribe.project.notated import Duration, MeasureHeader, NBeat, NMeasure, NNote, NVoice


@dataclass
class LEvent:
    tick: int
    end_tick: int
    notes: list[NNote]
    lyric: str | None = None
    extra: dict = field(default_factory=dict)


# tuplet (triplet) values inside a simple-meter beat of 960 ticks
_TRIPLET_VALUES = [(640, 4), (320, 8), (160, 16), (80, 32)]


def _triplet_split(pos_in_beat: int, length: int, beat_ticks: int) -> list[Duration]:
    scale = beat_ticks / 960
    out: list[Duration] = []
    pos, rem = pos_in_beat, length
    while rem >= MIN_TICKS:
        for ticks, value in _TRIPLET_VALUES:
            t = int(ticks * scale)
            if t <= rem and pos % t == 0:
                out.append(Duration(value=value, tuplet=(3, 2)))
                pos += t
                rem -= t
                break
        else:
            out.append(Duration(value=64))
            pos += MIN_TICKS
            rem -= MIN_TICKS
    return out


def layout(grid: Grid, headers: list[MeasureHeader], events: list[LEvent],
           tuplet_beats: set[int]) -> list[NMeasure]:
    """Build one-voice measures for a track. `tuplet_beats` are beat indices to write as
    triplets."""
    events = sorted(events, key=lambda e: e.tick)
    measures: list[NMeasure] = []
    ei = 0
    for mh, span in zip(headers, grid.measures, strict=True):
        m_start = mh.startTick
        m_len = span.n_beats * span.beat_ticks
        m_end = m_start + m_len

        # tuplet beat windows (absolute ticks) in this measure
        trip = []
        for b in range(span.n_beats):
            bi = span.first_beat + b
            if bi in tuplet_beats:
                trip.append((m_start + b * span.beat_ticks, m_start + (b + 1) * span.beat_ticks))

        def writable(t: int) -> int:
            """Snap a boundary to a tick that standard durations can reach: triplet 16ths
            inside triplet beats, 32nds elsewhere."""
            if t <= m_start or t >= m_end:
                return t
            for w0, w1 in trip:
                if w0 <= t <= w1:
                    unit = (w1 - w0) // 6
                    return w0 + round((t - w0) / unit) * unit
            return m_start + round((t - m_start) / 120) * 120

        # collect segments: (start, end, event|None, is_continuation)
        while ei < len(events) and events[ei].end_tick <= m_start:
            ei += 1
        segs: list[tuple[int, int, LEvent | None, bool]] = []
        cur = m_start
        j = ei
        while j < len(events) and events[j].tick < m_end:
            ev = events[j]
            s, e = writable(max(ev.tick, m_start)), writable(min(ev.end_tick, m_end))
            if s < cur:  # overlapping (shouldn't happen after quantize); trim
                s = cur
            if e > s:
                if s > cur:
                    segs.append((cur, s, None, False))
                segs.append((s, e, ev, ev.tick < m_start))
                cur = e
            j += 1
        if cur < m_end:
            segs.append((cur, m_end, None, False))

        # cut at triplet boundaries
        cuts = sorted({t for w in trip for t in w})
        pieces: list[tuple[int, int, LEvent | None, bool]] = []
        for s, e, ev, cont in segs:
            points = [s] + [c for c in cuts if s < c < e] + [e]
            for k, (a, b) in enumerate(zip(points, points[1:], strict=False)):
                pieces.append((a, b, ev, cont or k > 0))

        beats: list[NBeat] = []
        for a, b, ev, cont in pieces:
            in_trip = any(w0 <= a and b <= w1 for w0, w1 in trip)
            if in_trip:
                w0 = next(w0 for w0, w1 in trip if w0 <= a < w1)
                durs = _triplet_split(a - w0, b - a, span.beat_ticks)
            else:
                durs = split_span(a - m_start, b - a, span.beat_ticks, measure_ticks=m_len)
            pos = a
            for k, d in enumerate(durs):
                tied = cont or k > 0
                if ev is None or (tied and ev.extra.get("no_tie")):
                    # rests; percussion hits never tie, their tails become rests
                    beats.append(NBeat(startTick=pos, duration=d, isRest=True))
                else:
                    notes = [n.model_copy(update={"tieIn": tied}) for n in ev.notes]
                    if tied:  # techniques like bends/slides belong to the attack only
                        for n in notes:
                            n.techniques = n.techniques.model_copy(
                                update={"bend": None, "slides": [], "hammerOrPull": False})
                    beats.append(NBeat(startTick=pos, duration=d, notes=notes,
                                       lyric=ev.lyric if not tied else None))
                pos += d.ticks()
        # safety net: a bar must add up exactly (readers reject it otherwise)
        total = sum(b.duration.ticks() for b in beats)
        if total < m_len:
            from tabscribe.notation.durations import fill_rests

            beats.extend(fill_rests(m_start, m_len, from_pos=total, time_sig=mh.timeSig))
        measures.append(NMeasure(number=mh.number, startTick=m_start, timeSig=mh.timeSig,
                                 tempoBpm=mh.tempoBpm, startSec=mh.startSec,
                                 voices=[NVoice(beats=beats)]))
    return measures
