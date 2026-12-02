"""Apply the user's note edits to a fretted track, after the automatic fretting.

An edit either removes a note or puts one. Edits are stored with times in seconds and pitches
before transposing, so they survive changes of tempo, tuning, capo and transposition.
"""

from __future__ import annotations

from tabscribe.notation.grid import Grid
from tabscribe.notation.layout import LEvent
from tabscribe.project.notated import TICKS_PER_QUARTER, NNote
from tabscribe.project.settings import NoteEdit

MATCH = 0.08  # seconds: how far a removed note may have moved since the edit
SAME = 0.03  # seconds: closer than this is the same beat
SNAP = 120  # ticks: a new beat starts on a 32nd note
MAX_FRET = 24


def apply_edits(events: list[LEvent], edits: list[NoteEdit], grid: Grid, tuning: list[int],
                capo: int, transpose: int) -> tuple[list[LEvent], int]:
    """Returns the edited events and how many edits could not be applied."""
    events = [LEvent(e.tick, e.end_tick, list(e.notes), e.lyric, e.extra) for e in events]
    failed = 0
    for ed in edits:
        pitch = ed.pitch + transpose
        if ed.op == "remove":
            done = _remove(events, ed, grid, pitch)
        else:
            done = _put(events, ed, grid, tuning, capo, pitch)
        failed += not done
    return events, failed


def _remove(events: list[LEvent], ed: NoteEdit, grid: Grid, pitch: int) -> bool:
    hits = [(abs(float(grid.time_at(e.tick)) - ed.time), i) for i, e in enumerate(events)
            if any(n.pitch == pitch for n in e.notes)]
    if not hits or min(hits)[0] > MATCH:
        return False
    e = events[min(hits)[1]]
    same = [n for n in e.notes if n.pitch == pitch]
    gone = next((n for n in same if n.string == ed.string), same[0])
    e.notes = [n for n in e.notes if n is not gone]
    e.extra = _without_raw(e.extra)
    if not e.notes:
        events.remove(e)
    return True


def _put(events: list[LEvent], ed: NoteEdit, grid: Grid, tuning: list[int], capo: int,
         pitch: int) -> bool:
    near = [(abs(float(grid.time_at(e.tick)) - ed.time), i) for i, e in enumerate(events)]
    event = events[min(near)[1]] if near and min(near)[0] <= SAME else None
    spot = _place(pitch, ed.string, tuning, capo, event.notes if event else [])
    if spot is None:
        return False
    string, fret = spot
    if event is None:
        event = _new_event(events, ed, grid)
        if event is None:
            return False
    kept = [n for n in event.notes if n.string != string and n.pitch != pitch]
    event.notes = sorted([*kept, NNote(string=string, fret=fret, pitch=pitch)],
                         key=lambda n: n.string)
    event.extra = _without_raw(event.extra)
    return True


def _place(pitch: int, wish: int | None, tuning: list[int], capo: int,
           others: list[NNote]) -> tuple[int, int] | None:
    n = len(tuning)
    spots = [(n - i, pitch - open_ - capo) for i, open_ in enumerate(tuning)
             if 0 <= pitch - open_ - capo <= MAX_FRET]
    for spot in spots:
        if spot[0] == wish:
            return spot
    used = {x.string for x in others if x.pitch != pitch}
    free = [x for x in spots if x[0] not in used]
    if not free:
        return None
    frets = [x.fret for x in others if x.fret > 0]
    hand = sum(frets) / len(frets) if frets else 5
    return min(free, key=lambda x: abs(x[1] - hand))


def _new_event(events: list[LEvent], ed: NoteEdit, grid: Grid) -> LEvent | None:
    tick = max(0, round(float(grid.tick_at(ed.time)) / SNAP) * SNAP)
    if tick >= grid.beat_ticks[-1]:
        return None  # after the last bar
    for e in events:
        if abs(e.tick - tick) < SNAP // 2:
            return e
    end = tick + max(SNAP, round(ed.length * TICKS_PER_QUARTER / SNAP) * SNAP)
    for e in events:
        if e.tick < tick < e.end_tick:
            e.end_tick = tick  # the earlier note stops here
    later = [e.tick for e in events if e.tick > tick]
    event = LEvent(tick, min([end, *later]), [])
    events.append(event)
    events.sort(key=lambda e: e.tick)
    return event


def _without_raw(extra: dict) -> dict:
    """Edited beats no longer match the transcribed notes (used to find slides etc.)."""
    return {k: v for k, v in extra.items() if k != "raw"}
