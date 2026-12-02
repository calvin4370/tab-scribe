from tabscribe.notation.build import arrange
from tabscribe.project.ir import (
    Beat,
    InstrumentGuess,
    RawGrid,
    RawNote,
    RawTrack,
    ScoreIR,
    Source,
)
from tabscribe.project.settings import Settings, TrackSettings


def _ir(pitches: list[int], role: str = "vocals") -> ScoreIR:
    notes = [RawNote(id=f"v{i}", onset=i * 0.5, offset=i * 0.5 + 0.45, pitch=p, velocity=90,
                     confidence=0.8) for i, p in enumerate(pitches)]
    beats = [Beat(t=i * 0.5, isDownbeat=i % 4 == 0) for i in range(len(pitches) + 5)]
    return ScoreIR(
        source=Source(kind="file", uri="x", title="t", durationSec=len(pitches) * 0.5 + 2,
                      sha256="x"),
        grid=RawGrid(beats=beats, bpmEstimate=120, confidence=1),
        tracks=[RawTrack(id=role, role=role, stem=role, transcriber="x", notes=notes,
                         instrument=InstrumentGuess(label="Voice", gmProgram=53))])


def _arrange(ir: ScoreIR, **tracks):
    return arrange(ir, Settings(tracks={k.replace("_at_", "@"): v for k, v in tracks.items()}))


def _pitches(result, track_id):
    t = next(t for t in result.score.tracks if t.id == track_id)
    return [n.pitch for m in t.measures for v in m.voices for b in v.beats for n in b.notes
            if not n.tieIn]


MELODY = [60, 62, 64, 65, 67, 69, 71, 72] * 2


def test_vocals_get_an_extra_guitar_tab_and_stay():
    r = _arrange(_ir(MELODY), vocals=TrackSettings(guitarCopy=True))
    assert [t.id for t in r.tracks] == ["vocals", "vocals@guitar"]
    copy = r.tracks[1]
    assert copy.name == "Vocals (guitar tab)" and copy.tuningName == "E Standard"
    nt = next(t for t in r.score.tracks if t.id == "vocals@guitar")
    assert nt.kind == "fretted" and nt.showTab
    assert _pitches(r, "vocals@guitar") == MELODY


def test_off_by_default():
    assert [t.id for t in _arrange(_ir(MELODY)).tracks] == ["vocals"]


def test_octave_can_be_chosen():
    r = _arrange(_ir(MELODY), vocals=TrackSettings(guitarCopy=True),
                 vocals_at_guitar=TrackSettings(octave=-1))
    assert _pitches(r, "vocals@guitar") == [p - 12 for p in MELODY]


def test_low_bass_moves_up_to_fit_the_guitar():
    low = [28, 31, 33, 35] * 4
    r = _arrange(_ir(low, "bass"), bass=TrackSettings(guitarCopy=True))
    assert _pitches(r, "bass@guitar") == [p + 12 for p in low]


def test_copy_survives_deleting_the_original():
    r = _arrange(_ir(MELODY), vocals=TrackSettings(guitarCopy=True, deleted=True))
    assert [t.id for t in r.tracks] == ["vocals@guitar"]


def test_copy_can_be_exported(tmp_path):
    import guitarpro

    from tabscribe.export.gp5 import write_gp5

    r = _arrange(_ir(MELODY), vocals=TrackSettings(guitarCopy=True))
    song = guitarpro.parse(str(write_gp5(r.score, tmp_path / "a.gp5")))
    assert [len(t.strings) for t in song.tracks][1] == 6
