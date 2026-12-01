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
