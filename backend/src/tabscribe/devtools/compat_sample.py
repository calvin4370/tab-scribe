"""Hand-built NotatedScore exercising every GP5 feature we rely on.

Used by the gp5 round-trip test and to produce a file for the manual compatibility check
(MuseScore 4 / alphaTab / Songsterr):

    python -m tabscribe.devtools.compat_sample out/compat.gp5
"""

from __future__ import annotations

import sys

from tabscribe.arrange.keys_strings import VIRTUAL_TUNING as VIRTUAL_7
from tabscribe.arrange.keys_strings import assign_strings
from tabscribe.export.gp5 import write_gp5
from tabscribe.project.notated import (
    TICKS_PER_QUARTER as Q,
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

E_STD = [40, 45, 50, 55, 59, 64]
DROP_D = [38, 45, 50, 55, 59, 64]
BASS_E = [28, 33, 38, 43]

N_MEASURES = 4
MEASURE = 4 * Q
TEMPOS = [120, 120, 132, 132]


def _headers() -> list[MeasureHeader]:
    out, sec = [], 0.0
    for i in range(N_MEASURES):
        out.append(MeasureHeader(number=i + 1, startTick=i * MEASURE, startSec=sec,
                                 timeSig=(4, 4), tempoBpm=TEMPOS[i]))
        sec += 4 * 60 / TEMPOS[i]
    return out


def _measure(i: int, beats: list[NBeat]) -> NMeasure:
    return NMeasure(number=i + 1, startTick=i * MEASURE, tempoBpm=TEMPOS[i],
                    voices=[NVoice(beats=beats)])


def _beat(tick: int, value: int, notes: list[NNote] | None = None, **kw) -> NBeat:
    return NBeat(startTick=tick, duration=Duration(value=value, **kw), isRest=not notes,
                 notes=notes or [])


def _fretted_note(tuning: list[int], capo: int, string: int, fret: int, **tech) -> NNote:
    # string 1 = highest; tuning is low..high
    open_pitch = tuning[len(tuning) - string]
    return NNote(string=string, fret=fret, pitch=open_pitch + capo + fret,
                 techniques=Techniques(**tech))


def guitar_track() -> NTrack:
    """Capo 2, open G-shape chord, palm-muted chugs, bend, triplets, tie across barline."""
    t, c = E_STD, 2
    g_chord = [_fretted_note(t, c, s, f) for s, f in [(6, 3), (5, 2), (4, 0), (3, 0), (2, 0),
                                                       (1, 3)]]
    m1 = [_beat(0, 2, g_chord), _beat(2 * Q, 4, g_chord),
          _beat(3 * Q, 8, [_fretted_note(t, c, 6, 0, palmMute=True)]),
          _beat(3 * Q + Q // 2, 8, [_fretted_note(t, c, 6, 0, palmMute=True)])]
    trip = [_beat(i * Q // 3, 8, [_fretted_note(t, c, 3, f)], tuplet=(3, 2))
            for i, f in enumerate([2, 4, 5])]
    m2_ticks = [b.model_copy(update={"startTick": MEASURE + b.startTick}) for b in trip]
    m2 = m2_ticks + [
        _beat(MEASURE + Q, 4, [_fretted_note(t, c, 2, 5, bend=Bend(semitones=1.0))]),
        _beat(MEASURE + 2 * Q, 2, [_fretted_note(t, c, 1, 7)]),
    ]
    tied = _fretted_note(t, c, 1, 7)
    tied.tieIn = True
    m3 = [_beat(2 * MEASURE, 4, [tied]), _beat(2 * MEASURE + Q, 4),
          _beat(2 * MEASURE + 2 * Q, 2, [_fretted_note(t, c, 2, 3, letRing=True)])]
    m4 = [_beat(3 * MEASURE, 1, g_chord)]
    return NTrack(id="gtr", name="Rhythm Guitar", kind="fretted", gmProgram=29, tuning=t,
                  capo=c, measures=[_measure(i, b) for i, b in enumerate([m1, m2, m3, m4])])


def drop_d_track() -> NTrack:
    t = DROP_D
    riff = [_beat(i * Q // 2, 8, [_fretted_note(t, 0, 6, f, palmMute=f == 0)])
            for i, f in enumerate([0, 0, 3, 0, 5, 0, 3, 2])]
    measures = [_measure(i, [b.model_copy(update={"startTick": i * MEASURE + b.startTick})
                             for b in riff]) for i in range(N_MEASURES)]
    return NTrack(id="lead", name="Lead Guitar (Drop D)", kind="fretted", gmProgram=30,
                  tuning=t, measures=measures)


def bass_track() -> NTrack:
    t = BASS_E
    roots = [(4, 3), (4, 3), (3, 0), (4, 3)]  # (string, fret) -> G, G, D, G
    measures = []
    for i, (s, f) in enumerate(roots):
        beats = [_beat(i * MEASURE + k * Q, 4, [_fretted_note(t, 0, s, f)]) for k in range(4)]
        measures.append(_measure(i, beats))
    return NTrack(id="bass", name="Bass", kind="fretted", gmProgram=33, tuning=t,
                  measures=measures)


def drums_track() -> NTrack:
    def hits(*notes: int) -> list[NNote]:
        return [NNote(string=i + 1, fret=n, pitch=n) for i, n in enumerate(notes)]

    measures = []
    for i in range(N_MEASURES):
        base = i * MEASURE
        beats = []
        for k in range(8):
            notes = [42]
            if k in (0, 4):
                notes.append(36)
            if k in (2, 6):
                notes.append(38)
            if i == 0 and k == 0:
                notes = [49, 36]
            beats.append(_beat(base + k * Q // 2, 8, hits(*notes)))
        measures.append(_measure(i, beats))
    return NTrack(id="drums", name="Drums", kind="percussion", gmProgram=0, tuning=[0] * 6,
                  showTab=False, measures=measures)


def _pitched(*pitches: int) -> list[NNote]:
    placed, dropped = assign_strings(list(pitches))
    assert not dropped, dropped
    return [NNote(string=s, fret=f, pitch=p) for s, f, p in placed]


def keys_track() -> NTrack:
    chords = [[55, 59, 62], [55, 59, 62], [50, 54, 57], [55, 59, 62]]
    measures = [_measure(i, [_beat(i * MEASURE, 1, _pitched(*ch))])
                for i, ch in enumerate(chords)]
    return NTrack(id="keys", name="Piano", kind="pitched", gmProgram=0, tuning=VIRTUAL_7,
                  showTab=False, measures=measures)


def vocals_track() -> NTrack:
    # "Hel-lo world, sing a-long" (syllables end with "-" when the word continues)
    sylls = [("Hel-", 67), ("lo", 69), ("world,", 71), ("sing", 74), ("a-", 72), ("long", 71)]
    m1 = [_beat(k * Q, 4, _pitched(p)) for k, (_, p) in enumerate(sylls[:4])]
    m2 = [_beat(MEASURE + k * 2 * Q, 2, _pitched(p)) for k, (_, p) in
          enumerate(sylls[4:])]
    for b, (s, _) in zip(m1 + m2, sylls, strict=True):
        b.lyric = s
    # bar 3: "oh" held over two notes (melisma), then a tied note, then "yeah"
    held = _pitched(72)[0].model_copy(update={"tieIn": True})
    m3 = [_beat(2 * MEASURE, 4, _pitched(74)), _beat(2 * MEASURE + Q, 4, _pitched(72)),
          _beat(2 * MEASURE + 2 * Q, 4, [held]), _beat(2 * MEASURE + 3 * Q, 4, _pitched(71))]
    m3[0].lyric, m3[3].lyric = "oh", "yeah"
    return NTrack(id="vox", name="Vocals", kind="pitched", gmProgram=53, tuning=VIRTUAL_7,
                  showTab=False, measures=[_measure(0, m1), _measure(1, m2), _measure(2, m3)])


def compat_score() -> NotatedScore:
    return NotatedScore(
        title="tab-scribe compat sample",
        artist="tab-scribe",
        keySignature=1,  # G major
        measures=_headers(),
        tracks=[vocals_track(), guitar_track(), drop_d_track(), bass_track(), keys_track(),
                drums_track()],
        lyricsTrackId="vox",
    )


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "compat.gp5"
    print(write_gp5(compat_score(), out))
