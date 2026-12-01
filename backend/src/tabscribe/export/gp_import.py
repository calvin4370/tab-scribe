"""Read a Guitar Pro 3/4/5 file into a NotatedScore.

Used for (a) round-trip tests of the gp5 writer against real-world files and (b) loading
reference tabs as ground truth when evaluating transcriptions.
"""

from __future__ import annotations

from pathlib import Path

import guitarpro as gp

from tabscribe.project.notated import (
    Bend,
    Duration,
    MeasureHeader,
    NBeat,
    NMeasure,
    NNote,
    NotatedScore,
    NTrack,
    NVoice,
    Techniques,
)

GP_TICK_OFFSET = gp.Duration.quarterTime  # GP's first measure starts at tick 960

_SLIDE_NAMES = {
    gp.SlideType.shiftSlideTo: "shift",
    gp.SlideType.legatoSlideTo: "legato",
    gp.SlideType.outDownwards: "outDown",
    gp.SlideType.outUpwards: "outUp",
    gp.SlideType.intoFromBelow: "inBelow",
    gp.SlideType.intoFromAbove: "inAbove",
}


def _key(song: gp.Song) -> tuple[int, bool]:
    sharps, minor = song.key.value
    return sharps, bool(minor)


def _tempo_map(song: gp.Song) -> dict[int, int]:
    """Measure number -> tempo in effect at the start of that measure."""
    changes: dict[int, int] = {}
    for track in song.tracks:
        for m in track.measures:
            for v in m.voices:
                for b in v.beats:
                    mix = b.effect.mixTableChange
                    if mix and mix.tempo and mix.tempo.value > 0:
                        changes.setdefault(m.number, mix.tempo.value)
    out, cur = {}, song.tempo
    for h in song.measureHeaders:
        cur = changes.get(h.number, cur)
        out[h.number] = cur
    return out


def _techniques(e: gp.NoteEffect) -> Techniques:
    bend = None
    if e.bend and e.bend.points:
        peak = max(p.value for p in e.bend.points)
        if peak > 0:
            bend = Bend(semitones=peak / 2, release=e.bend.points[-1].value < peak)
    return Techniques(
        palmMute=e.palmMute,
        letRing=e.letRing,
        hammerOrPull=e.hammer,
        slides=[_SLIDE_NAMES[s] for s in e.slides if s in _SLIDE_NAMES],
        bend=bend,
        vibrato=e.vibrato,
        ghost=e.ghostNote,
        accent=e.accentuatedNote or e.heavyAccentuatedNote,
        staccato=e.staccato,
    )


def _duration(d: gp.Duration) -> Duration:
    tup = None
    if d.tuplet and d.tuplet.enters != 1:
        tup = (d.tuplet.enters, d.tuplet.times)
    return Duration(value=d.value, dotted=d.isDotted, tuplet=tup)


def _track(t: gp.Track, headers: list[MeasureHeader]) -> NTrack:
    perc = t.isPercussionTrack
    tuning = [s.value for s in reversed(t.strings)]  # low..high
    n_strings = len(tuning)
    kind = "percussion" if perc else ("fretted" if t.settings.tablature else "pitched")
    measures: list[NMeasure] = []
    for m, mh in zip(t.measures, headers, strict=True):
        voices = []
        for v in m.voices:
            beats = []
            for b in v.beats:
                if b.status == gp.BeatStatus.empty:
                    continue
                notes = []
                for n in b.notes:
                    open_pitch = 0 if perc else tuning[n_strings - n.string]
                    notes.append(NNote(
                        string=n.string,
                        fret=n.value,
                        pitch=n.value if perc else open_pitch + t.offset + n.value,
                        velocity=n.velocity,
                        tieIn=n.type == gp.NoteType.tie,
                        dead=n.type == gp.NoteType.dead,
                        techniques=_techniques(n.effect),
                    ))
                beats.append(NBeat(
                    startTick=b.start - GP_TICK_OFFSET,
                    duration=_duration(b.duration),
                    isRest=not notes,
                    notes=notes,
                ))
            voices.append(NVoice(beats=beats))
        measures.append(NMeasure(number=mh.number, startTick=mh.startTick, timeSig=mh.timeSig,
                                 tempoBpm=mh.tempoBpm, startSec=mh.startSec, voices=voices))
    return NTrack(
        id=f"t{t.number}",
        name=t.name,
        kind=kind,
        gmProgram=t.channel.instrument,
        tuning=tuning,
        capo=t.offset,
        showTab=t.settings.tablature,
        showStd=t.settings.notation,
        measures=measures,
    )


def _parse(path: str | Path) -> gp.Song:
    """Our files are UTF-8; files authored in Guitar Pro use the Windows code page."""
    try:
        return gp.parse(str(path), encoding="utf-8")
    except UnicodeDecodeError:
        return gp.parse(str(path), encoding="cp1252")


def read_gp(path: str | Path) -> NotatedScore:
    song = _parse(path)
    tempos = _tempo_map(song)
    headers: list[MeasureHeader] = []
    sec = 0.0
    for h in song.measureHeaders:
        num, den = h.timeSignature.numerator, h.timeSignature.denominator.value
        bpm = tempos[h.number]
        headers.append(MeasureHeader(
            number=h.number,
            startTick=h.start - GP_TICK_OFFSET,
            startSec=sec,
            timeSig=(num, den),
            tempoBpm=bpm,
            marker=h.marker.title if h.marker else None,
        ))
        sec += h.length / gp.Duration.quarterTime * 60 / bpm
    sharps, minor = _key(song)
    return NotatedScore(
        title=song.title,
        artist=song.artist or None,
        keySignature=sharps,
        minor=minor,
        measures=headers,
        tracks=[_track(t, headers) for t in song.tracks],
    )
