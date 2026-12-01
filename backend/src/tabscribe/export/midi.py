"""Write a NotatedScore to a Standard MIDI File (type 1)."""

from __future__ import annotations

from pathlib import Path

import mido

from tabscribe.project.notated import TICKS_PER_QUARTER, NotatedScore

PERCUSSION_CHANNEL = 9


def write_midi(score: NotatedScore, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mid = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_QUARTER)

    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("track_name", name=score.title[:120], time=0))
    events: list[tuple[int, mido.MetaMessage]] = []
    prev_bpm = prev_sig = None
    for m in score.measures:
        if m.tempoBpm != prev_bpm:
            events.append((m.startTick, mido.MetaMessage("set_tempo",
                                                         tempo=mido.bpm2tempo(m.tempoBpm))))
            prev_bpm = m.tempoBpm
        if m.timeSig != prev_sig:
            events.append((m.startTick, mido.MetaMessage(
                "time_signature", numerator=m.timeSig[0], denominator=m.timeSig[1])))
            prev_sig = m.timeSig
    _append_abs(meta, events)
    mid.tracks.append(meta)

    channels = (c for c in range(16) if c != PERCUSSION_CHANNEL)
    for t in score.tracks:
        ch = PERCUSSION_CHANNEL if t.kind == "percussion" else next(channels, 0)
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=t.name[:120], time=0))
        if t.kind != "percussion":
            tr.append(mido.Message("program_change", program=t.gmProgram % 128, channel=ch,
                                   time=0))
        msgs: list[tuple[int, mido.Message]] = []
        # merge tied notes: track open notes by pitch
        open_notes: dict[int, tuple[int, int]] = {}  # pitch -> (start tick, velocity)
        ends: dict[int, int] = {}
        for m in t.measures:
            for v in m.voices[:1]:
                for b in v.beats:
                    end = b.startTick + b.duration.ticks()
                    for n in b.notes:
                        if n.tieIn and n.pitch in open_notes:
                            ends[n.pitch] = end
                            continue
                        if n.pitch in open_notes:
                            s, vel = open_notes.pop(n.pitch)
                            msgs += _note(s, ends.pop(n.pitch), n.pitch, vel, ch)
                        open_notes[n.pitch] = (b.startTick, n.velocity)
                        ends[n.pitch] = end if t.kind != "percussion" else b.startTick + 120
                    # close notes not continued by this beat
                    sounding = {n.pitch for n in b.notes}
                    for p in [p for p in open_notes if p not in sounding]:
                        s, vel = open_notes.pop(p)
                        msgs += _note(s, ends.pop(p), p, vel, ch)
        for p, (s, vel) in open_notes.items():
            msgs += _note(s, ends[p], p, vel, ch)
        _append_abs(tr, msgs)
        mid.tracks.append(tr)
    mid.save(str(path))
    return path


def _note(start: int, end: int, pitch: int, vel: int, ch: int):
    end = max(end, start + 1)
    pitch = max(0, min(127, pitch))
    return [(start, mido.Message("note_on", note=pitch, velocity=max(1, min(127, vel)),
                                 channel=ch)),
            (end, mido.Message("note_off", note=pitch, velocity=0, channel=ch))]


def _append_abs(track: mido.MidiTrack, events) -> None:
    # note_off before note_on at equal ticks
    events = sorted(events, key=lambda e: (e[0], 0 if e[1].type == "note_off" else 1))
    now = 0
    for tick, msg in events:
        track.append(msg.copy(time=max(0, tick - now)))
        now = max(now, tick)
    track.append(mido.MetaMessage("end_of_track", time=0))
