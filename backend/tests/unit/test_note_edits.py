from tabscribe.notation.build import arrange
from tabscribe.project.ir import Beat, InstrumentGuess, RawGrid, RawNote, RawTrack, ScoreIR, Source
from tabscribe.project.settings import GridOp, NoteEdit, Settings, TrackSettings

E_STD = [40, 45, 50, 55, 59, 64]


def _ir(pitches=(45, 48, 50, 52) * 4) -> ScoreIR:
    notes = [RawNote(id=f"g{i}", onset=i * 0.5, offset=i * 0.5 + 0.5, pitch=p)
             for i, p in enumerate(pitches)]
    beats = [Beat(t=i * 0.5, isDownbeat=i % 4 == 0) for i in range(len(pitches) + 5)]
    return ScoreIR(source=Source(kind="file", uri="x", title="t", durationSec=len(pitches) / 2 + 2,
                                 sha256="x"),
                   grid=RawGrid(beats=beats, bpmEstimate=120, confidence=1),
                   tracks=[RawTrack(id="guitar", role="guitar", stem="guitar", transcriber="x",
                                    notes=notes, instrument=InstrumentGuess(label="Guitar"))])


def _run(*edits, **kw):
    kw.setdefault("tracks", {"guitar": TrackSettings(tuning=E_STD)})
    return arrange(_ir(), Settings(noteEdits={"guitar": list(edits)}, **kw))


def _notes(r):
    t = r.score.tracks[0]
    return [(b.startTick, n.pitch, n.string, n.fret) for m in t.measures
            for b in m.voices[0].beats for n in b.notes if not n.tieIn]


def _bars_are_full(r):
    return all(sum(b.duration.ticks() for b in m.voices[0].beats)
               == m.timeSig[0] * 3840 // m.timeSig[1] for m in r.score.tracks[0].measures)


def test_remove():
    before, r = _notes(_run()), _run(NoteEdit(op="remove", time=0.5, pitch=48))
    assert [x for x in before if x not in _notes(r)] == [before[1]] and len(_notes(r)) == 15
    assert _bars_are_full(r)


def test_move_to_another_string_keeps_the_pitch():
    r = _run(NoteEdit(op="remove", time=1.0, pitch=50),
             NoteEdit(op="put", time=1.0, pitch=50, string=5))
    assert [x[1:] for x in _notes(r) if x[0] == 1920] == [(50, 5, 5)]


def test_add_to_a_chord_and_replace_a_string():
    r = _run(NoteEdit(op="put", time=0.0, pitch=52, string=4))
    assert sorted(x[1] for x in _notes(r) if x[0] == 0) == [45, 52]
    r = _run(NoteEdit(op="put", time=0.0, pitch=47, string=_notes(_run())[0][2]))
    assert [x[1] for x in _notes(r) if x[0] == 0] == [47]


def test_new_beat_between_notes():
    r = _run(NoteEdit(op="put", time=0.25, pitch=57, string=3, length=0.5))
    assert (480, 57, 3, 2) in _notes(r) and len(_notes(r)) == 17 and _bars_are_full(r)


def test_the_app_can_choose_the_string():
    assert len(_notes(_run(NoteEdit(op="put", time=0.0, pitch=64)))) == 17


def test_impossible_edits_are_reported_not_fatal():
    r = _run(NoteEdit(op="put", time=0.0, pitch=10), NoteEdit(op="remove", time=0.0, pitch=99),
             NoteEdit(op="put", time=9999, pitch=50))
    assert len(_notes(r)) == 16
    assert "3 of your note edits no longer fit this tab" in r.tracks[0].warnings


def test_edits_survive_transpose_tuning_and_tempo_changes():
    edits = [NoteEdit(op="remove", time=0.5, pitch=48),
             NoteEdit(op="put", time=0.5, pitch=49, string=5)]
    assert (960, 51) in [x[:2] for x in _notes(_run(*edits, transpose=2))]
    d_std = {"guitar": TrackSettings(tuning=[p - 2 for p in E_STD])}
    got = [x for x in _notes(_run(*edits, tracks=d_std)) if x[0] == 960]
    assert got == [(960, 49, 5, 6)]
    fast = _run(*edits, gridOps=[GridOp(op="double")])
    assert 49 in [x[1] for x in _notes(fast)] and len(_notes(fast)) == 16


def test_other_tracks_are_untouched():
    r = arrange(_ir(), Settings(noteEdits={"bass": [NoteEdit(op="remove", time=0, pitch=45)]}))
    assert len(_notes(r)) == 16


def test_edited_tab_can_be_exported(tmp_path):
    import guitarpro

    from tabscribe.export.gp5 import write_gp5

    r = _run(NoteEdit(op="remove", time=0.5, pitch=48), NoteEdit(op="put", time=0.25, pitch=57),
             NoteEdit(op="put", time=1.0, pitch=57))
    write_gp5(r.score, tmp_path / "x.gp5")
    song = guitarpro.parse(str(tmp_path / "x.gp5"))
    got = [n.realValue for m in song.tracks[0].measures for b in m.voices[0].beats
           for n in b.notes if n.type != guitarpro.NoteType.tie]
    assert sorted(got) == sorted(x[1] for x in _notes(r))
