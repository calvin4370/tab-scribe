import guitarpro as gp
from test_arrange import make_ir

from tabscribe.arrange.techniques import connect_notes
from tabscribe.export.gp5 import write_gp5
from tabscribe.notation.build import arrange
from tabscribe.notation.layout import LEvent
from tabscribe.project.ir import InstrumentGuess, PitchBend, RawNote, RawTrack
from tabscribe.project.notated import NNote
from tabscribe.project.settings import Settings

P = 0.5


def test_drums_use_two_voices_kick_below(tmp_path):
    ir = make_ir()
    drums = []
    for i in range(16):
        drums.append(RawNote(id=f"h{i}", onset=i * P / 2, offset=i * P / 2 + .1, pitch=0,
                             drumClass="hihat"))
        if i % 4 == 0:
            drums.append(RawNote(id=f"k{i}", onset=i * P / 2, offset=i * P / 2 + .1, pitch=0,
                                 drumClass="kick"))
    ir.tracks = [t if t.id != "drums" else t.model_copy(update={"notes": drums})
                 for t in ir.tracks]
    res = arrange(ir, Settings())
    d = next(t for t in res.score.tracks if t.kind == "percussion")
    m = d.measures[0]
    v1 = {n.pitch for b in m.voices[0].beats for n in b.notes}
    v2 = {n.pitch for b in m.voices[1].beats for n in b.notes}
    assert v1 == {42} and v2 == {36}
    # kick on beats 1 and 3: quarter... rather half notes until the next kick (capped)
    kicks = [b for b in m.voices[1].beats if b.notes]
    assert len(kicks) == 2
    song = gp.parse(str(write_gp5(res.score, tmp_path / "d.gp5")), encoding="utf-8")
    dm = next(t for t in song.tracks if t.isPercussionTrack).measures[0]
    assert sum(b.duration.time for b in dm.voices[1].beats) == dm.header.length


def test_keys_split_hands_and_left_hand_sustains(tmp_path):
    ir = make_ir()
    keys = [RawNote(id="lh", onset=0.0, offset=1.95, pitch=48)]  # held whole bar
    keys += [RawNote(id=f"rh{i}", onset=i * P, offset=i * P + .4, pitch=72 + i) for i in range(4)]
    ir.tracks.append(RawTrack(id="keys", role="keys", stem="piano", transcriber="t",
                              instrument=InstrumentGuess(label="Piano"), notes=keys))
    res = arrange(ir, Settings())
    k = next(t for t in res.score.tracks if t.id == "keys")
    m = k.measures[0]
    lh = [b for b in m.voices[1].beats if b.notes]
    assert len(lh) == 1 and lh[0].duration.value == 1  # whole note, not cut by the right hand
    assert len([b for b in m.voices[0].beats if b.notes]) == 4
    write_gp5(res.score, tmp_path / "k.gp5")


def _ev(tick, string, fret, pitch, onset, offset, vel=100, bends=()):
    raw = RawNote(id=str(tick), onset=onset, offset=offset, pitch=pitch, velocity=vel,
                  bends=[PitchBend(t=offset, semitones=b) for b in bends])
    return LEvent(tick, tick + 480, [NNote(string=string, fret=fret, pitch=pitch)],
                  extra={"raw": [raw]})


def test_slide_and_hammer_on_detection():
    slide = [_ev(0, 2, 5, 64, 0.0, 0.25, bends=[0.5, 1.6]),
             _ev(480, 2, 7, 66, 0.25, 0.5)]
    connect_notes(slide)
    assert slide[0].notes[0].techniques.slides == ["shift"]
    hammer = [_ev(0, 3, 5, 60, 0.0, 0.25, vel=110), _ev(480, 3, 7, 62, 0.25, 0.5, vel=60)]
    connect_notes(hammer)
    assert hammer[0].notes[0].techniques.hammerOrPull
    picked = [_ev(0, 3, 5, 60, 0.0, 0.25, vel=100), _ev(480, 3, 7, 62, 0.25, 0.5, vel=100)]
    connect_notes(picked)
    assert not picked[0].notes[0].techniques.hammerOrPull
    other_string = [_ev(0, 3, 5, 60, 0.0, 0.25, vel=110), _ev(480, 2, 3, 62, 0.25, 0.5, vel=50)]
    connect_notes(other_string)
    assert not other_string[0].notes[0].techniques.hammerOrPull
