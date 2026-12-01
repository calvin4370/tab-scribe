"""Write a NotatedScore to Guitar Pro 5 (.gp5) via PyGuitarPro."""

from __future__ import annotations

from pathlib import Path

import guitarpro as gp

from tabscribe.notation.durations import fill_rests
from tabscribe.project.notated import NBeat, NMeasure, NNote, NotatedScore, NTrack

PERCUSSION_CHANNEL = 9
GP5_VERSION = (5, 1, 0)
# Text is written as UTF-8 so titles, track names and lyrics in any script survive.
# MuseScore reads it natively; alphaTab needs `importer.encoding = "utf-8"` (set in the app).
ENCODING = "utf-8"


def _channels():
    """Yield (port, channel, effectChannel) for melodic tracks, like Guitar Pro does:
    channel pairs 0/1, 2/3, ... skipping the percussion pair (8/9 -> 9 is drums)."""
    port = 1
    while True:
        for ch in range(0, 16, 2):
            if PERCUSSION_CHANNEL in (ch, ch + 1):
                continue
            yield port, ch, ch + 1
        port += 1


_SLIDES = {
    "shift": gp.SlideType.shiftSlideTo,
    "legato": gp.SlideType.legatoSlideTo,
    "outDown": gp.SlideType.outDownwards,
    "outUp": gp.SlideType.outUpwards,
    "inBelow": gp.SlideType.intoFromBelow,
    "inAbove": gp.SlideType.intoFromAbove,
}


def _key_signature(sharps: int, minor: bool) -> gp.KeySignature:
    sharps = max(-7, min(7, sharps))
    return gp.KeySignature((sharps, 1 if minor else 0))


def _duration(nb: NBeat) -> gp.Duration:
    d = gp.Duration(value=nb.duration.value, isDotted=nb.duration.dotted)
    if nb.duration.tuplet:
        d.tuplet = gp.Tuplet(enters=nb.duration.tuplet[0], times=nb.duration.tuplet[1])
    return d


def _note_effect(nn: NNote) -> gp.NoteEffect:
    t = nn.techniques
    eff = gp.NoteEffect(
        palmMute=t.palmMute,
        letRing=t.letRing,
        hammer=t.hammerOrPull,
        ghostNote=t.ghost,
        accentuatedNote=t.accent,
        staccato=t.staccato,
        vibrato=t.vibrato,
        slides=[_SLIDES[k] for k in t.slides],
    )
    if t.bend and t.bend.semitones > 0:
        # PyGuitarPro bend values are in quarter-tones (2 per semitone); positions 0..12.
        peak = max(1, round(t.bend.semitones * 2))
        if t.bend.release:
            pts = [gp.BendPoint(0, 0), gp.BendPoint(3, peak), gp.BendPoint(9, peak),
                   gp.BendPoint(12, 0)]
            kind = gp.BendType.bendRelease
        else:
            pts = [gp.BendPoint(0, 0), gp.BendPoint(6, peak), gp.BendPoint(12, peak)]
            kind = gp.BendType.bend
        eff.bend = gp.BendEffect(type=kind, value=peak, points=pts)
    return eff


def _write_beat(voice: gp.Voice, nb: NBeat, tempo_change: int | None) -> None:
    beat = gp.Beat(voice, duration=_duration(nb), start=nb.startTick + gp.Duration.quarterTime)
    if nb.isRest or not nb.notes:
        beat.status = gp.BeatStatus.rest
    else:
        strings = [nn.string for nn in nb.notes]
        if len(set(strings)) != len(strings):
            raise ValueError(f"beat at tick {nb.startTick} has two notes on one string: {strings}")
        beat.status = gp.BeatStatus.normal
        for nn in nb.notes:
            note = gp.Note(
                beat,
                value=nn.fret,
                velocity=gp.Velocities.default,  # uniform: transcribed loudness is too noisy for dynamics
                string=nn.string,
                type=(gp.NoteType.tie if nn.tieIn
                      else gp.NoteType.dead if nn.dead else gp.NoteType.normal),
            )
            note.effect = _note_effect(nn)
            beat.notes.append(note)
    if tempo_change is not None:
        beat.effect.mixTableChange = gp.MixTableChange(
            tempo=gp.MixTableItem(value=tempo_change), hideTempo=False
        )
    voice.beats.append(beat)


def _measure_ticks(m: NMeasure) -> int:
    num, den = m.timeSig
    return num * gp.Duration.quarterTime * 4 // den


def build_song(score: NotatedScore, lyrics_mode: LyricsMode = "gp") -> gp.Song:
    song = gp.Song(title=score.title, artist=score.artist or "")
    song.key = _key_signature(score.keySignature, score.minor)
    song.tempo = score.measures[0].tempoBpm if score.measures else 120
    song.measureHeaders = []
    song.tracks = []

    for mh in score.measures:
        num, den = mh.timeSig
        song.measureHeaders.append(
            gp.MeasureHeader(
                number=mh.number,
                start=mh.startTick + gp.Duration.quarterTime,  # GP ticks start at 960
                timeSignature=gp.TimeSignature(numerator=num, denominator=gp.Duration(value=den)),
                keySignature=song.key,
                marker=gp.Marker(title=mh.marker) if mh.marker else None,
            )
        )

    # Tempo changes are written on the first track only (GP applies them globally).
    tempo_at: dict[int, int] = {}
    prev = song.tempo
    for mh in score.measures[1:]:
        if mh.tempoBpm != prev:
            tempo_at[mh.number] = mh.tempoBpm
            prev = mh.tempoBpm

    chan = _channels()
    for idx, nt in enumerate(score.tracks):
        track = _build_track(song, idx + 1, nt, chan)
        # alphaTab (and some GP readers) break when voice 2 exists in one bar and is empty
        # in the next: a track that uses voice 2 gets it in every bar (rests where silent)
        uses_v2 = any(len(m.voices) > 1 and m.voices[1].beats for m in nt.measures)
        for mh, header, nm in zip(score.measures, song.measureHeaders, _aligned(nt, score),
                                  strict=True):
            measure = gp.Measure(track, header)
            measure.voices = []
            for vi in range(2):  # GP5 always stores two voices per measure
                voice = gp.Voice(measure)
                nv = nm.voices[vi] if vi < len(nm.voices) else None
                beats = list(nv.beats) if nv else []
                if not beats and (vi == 0 or uses_v2):
                    beats = fill_rests(nm.startTick, _measure_ticks(nm), time_sig=nm.timeSig)
                for bi, nb in enumerate(beats):
                    tc = tempo_at.get(mh.number) if (idx == 0 and vi == 0 and bi == 0) else None
                    _write_beat(voice, nb, tc)
                measure.voices.append(voice)
            track.measures.append(measure)
        song.tracks.append(track)

    if score.lyricsTrackId:
        _write_lyrics(song, score, lyrics_mode)
    return song


def _aligned(nt: NTrack, score: NotatedScore) -> list[NMeasure]:
    """Return one NMeasure per score measure header (empty measures filled in)."""
    by_num = {m.number: m for m in nt.measures}
    return [
        by_num.get(mh.number)
        or NMeasure(number=mh.number, startTick=mh.startTick, timeSig=mh.timeSig,
                    tempoBpm=mh.tempoBpm, startSec=mh.startSec)
        for mh in score.measures
    ]


def _build_track(song: gp.Song, number: int, nt: NTrack, chan) -> gp.Track:
    is_perc = nt.kind == "percussion"
    if is_perc:
        port, ch, fx = 1, PERCUSSION_CHANNEL, PERCUSSION_CHANNEL
        strings = [gp.GuitarString(n, 0) for n in range(1, 7)]
    else:
        port, ch, fx = next(chan)
        # GP string 1 is the highest-pitched string; NTrack.tuning is low..high.
        strings = [gp.GuitarString(i + 1, v) for i, v in enumerate(reversed(nt.tuning))]
    track = gp.Track(
        song,
        number=number,
        name=nt.name[:40],
        isPercussionTrack=is_perc,
        offset=0 if is_perc else nt.capo,
        strings=strings,
        port=port,
        channel=gp.MidiChannel(channel=ch, effectChannel=fx, instrument=nt.gmProgram),
        settings=gp.TrackSettings(tablature=nt.showTab, notation=nt.showStd),
    )
    track.measures = []
    return track


LyricsMode = str  # "gp": Guitar Pro / MuseScore / Songsterr, "alphatab": alphaTab reader


def lyrics_text(score: NotatedScore, track_index: int, mode: LyricsMode = "gp") -> str:
    """Encode per-beat lyrics as a GP lyric stream.

    Readers assign one chunk per sung beat; an empty chunk (written as an extra space)
    leaves a beat without a syllable (melisma). Guitar Pro and MuseScore skip tied beats,
    alphaTab gives them a chunk too, hence the two modes. Syllables of one word are joined
    "Hel-lo" (a space after the hyphen breaks MuseScore); a word held over several notes
    in mid-word drops its hyphen so later syllables stay aligned.
    """
    tokens: list[str | None] = []
    for m in score.tracks[track_index].measures:
        for b in (m.voices[0].beats if m.voices else []):
            if b.isRest or not b.notes:
                continue
            tied = all(n.tieIn for n in b.notes)
            if tied and mode == "gp":
                continue
            tokens.append(b.lyric.replace(" ", "+") if (b.lyric and not tied) else None)
    while tokens and tokens[-1] is None:
        tokens.pop()
    out = ""
    for i, tok in enumerate(tokens):
        if tok is None:
            out += " "  # empty slot
            continue
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if tok.endswith("-") and nxt is None:
            tok = tok.rstrip("-")
        if out and not out.endswith("-"):
            out += " "
        out += tok
    return out


def _write_lyrics(song: gp.Song, score: NotatedScore, mode: LyricsMode = "gp") -> None:
    idx = next((i for i, t in enumerate(score.tracks) if t.id == score.lyricsTrackId), None)
    if idx is None:
        return
    text = lyrics_text(score, idx, mode)
    if not text.strip():
        return
    song.lyrics = gp.Lyrics(
        trackChoice=idx + 1,
        lines=[gp.LyricLine(startingMeasure=1, lyrics=text)] + [gp.LyricLine() for _ in range(4)],
    )


def write_gp5(score: NotatedScore, path: str | Path, lyrics_mode: LyricsMode = "gp") -> Path:
    """lyrics_mode "gp" for files people open in Guitar Pro / MuseScore / Songsterr,
    "alphatab" for the in-app preview and the alphaTab-based .gp conversion."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    song = build_song(score, lyrics_mode)
    gp.write(song, str(path), version=GP5_VERSION, encoding=ENCODING)
    return path
