"""Playing-technique heuristics from transcription output.

- bends: Basic Pitch pitch-bend curves (>= 3/4 semitone) on lead lines
- palm mute: short, low, repeated notes on rhythm parts ("chugs"); the transcriber marks
  `RawNote.velocity`/duration only, so we use duration relative to the beat and register
- let ring: chord notes sounding well past the next onset
"""

from __future__ import annotations

from tabscribe.notation.grid import Grid
from tabscribe.notation.quantize import Event
from tabscribe.project.ir import RawNote
from tabscribe.project.notated import Bend, Techniques


def note_techniques(note: RawNote, role: str, event: Event, grid: Grid) -> Techniques:
    t = Techniques()
    if note.bends and role in ("lead_guitar", "guitar"):
        peak = max(note.bends, key=lambda b: abs(b.semitones))
        if peak.semitones >= 0.75:
            semis = 2.0 if peak.semitones >= 1.5 else 1.0 if peak.semitones >= 0.75 else 0.5
            release = note.bends[-1].semitones < peak.semitones - 0.75
            t.bend = Bend(semitones=semis, release=release)
    if role in ("rhythm_guitar", "guitar") and len(event.notes) <= 3:
        k = grid.beat_index_at(note.onset)
        beat = float(grid.beat_times[k + 1] - grid.beat_times[k])
        dur = note.offset - note.onset
        if note.pitch <= 52 and dur < 0.45 * beat:
            t.palmMute = True
    if role in ("rhythm_guitar", "guitar") and len(event.notes) >= 3:
        ring = note.offset - grid.time_at(event.end_tick)
        if ring > 0.25:
            t.letRing = True
    return t


def connect_notes(events) -> None:
    """Slides and hammer-ons / pull-offs between consecutive single notes on one string.

    - slide: the first note's pitch curve glides most of the way to the next note
    - hammer-on / pull-off: small interval, no gap, and a clearly weaker re-attack
    Marked on the first note of the pair (Guitar Pro convention).
    """
    for a, b in zip(events, events[1:], strict=False):
        if len(a.notes) != 1 or len(b.notes) != 1 or a.end_tick != b.tick:
            continue
        na, nb = a.notes[0], b.notes[0]
        if na.string != nb.string or na.fret == nb.fret or nb.fret == 0 and na.fret == 0:
            continue
        ra, rb = (a.extra.get("raw") or [None])[0], (b.extra.get("raw") or [None])[0]
        if ra is None or rb is None or rb.onset - ra.offset > 0.04:
            continue
        interval = nb.pitch - na.pitch
        glide = ra.bends[-1].semitones if ra.bends else 0.0
        if 1 <= abs(interval) <= 7 and glide * interval > 0 and abs(glide) >= 0.6 * abs(interval):
            na.techniques.slides = ["shift"]
            na.techniques.bend = None  # the glide is the slide, not a bend
        elif abs(interval) <= 4 and rb.velocity < 0.75 * ra.velocity:
            na.techniques.hammerOrPull = True
