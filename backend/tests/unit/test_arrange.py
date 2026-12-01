import guitarpro as gp

from tabscribe.export.gp5 import write_gp5
from tabscribe.notation.build import arrange
from tabscribe.project.ir import (
    Beat,
    InstrumentGuess,
    RawGrid,
    RawNote,
    RawTrack,
    ScoreIR,
    Source,
    Syllable,
)
from tabscribe.project.settings import Settings, TrackSettings

P = 0.5


def make_ir():
    beats = [Beat(t=i * P, isDownbeat=i % 4 == 0) for i in range(33)]
    gtr = [RawNote(id=f"g{i}", onset=i * P, offset=i * P + 0.4, pitch=p)
           for i, p in enumerate([40, 43, 45, 47] * 8)]
    bass = [RawNote(id=f"b{i}", onset=i * P, offset=i * P + 0.45, pitch=28) for i in range(32)]
    drums = [RawNote(id=f"d{i}", onset=i * P / 2, offset=i * P / 2 + 0.1, pitch=0,
                     drumClass="hihat") for i in range(64)]
    vox = [RawNote(id=f"v{i}", onset=i * 2 * P, offset=i * 2 * P + 0.9, pitch=67 + i % 3)
           for i in range(4)]
    lyr = [Syllable(text=t, start=i * 2 * P, end=i * 2 * P + 0.9, noteId=f"v{i}")
           for i, t in enumerate(["Hel-", "lo", "there", "friend"])]

    def track(tid, role, notes, label, prog=0, **kw):
        return RawTrack(id=tid, role=role, stem=tid, transcriber="t",
                        instrument=InstrumentGuess(label=label, gmProgram=prog), notes=notes,
                        **kw)

    return ScoreIR(
        source=Source(kind="file", uri="x", title="Test", durationSec=16.0),
        grid=RawGrid(beats=beats),
        tracks=[
            track("guitar", "guitar", gtr, "Electric guitar", 29),
            track("bass", "bass", bass, "Bass", 33),
            track("drums", "drums", drums, "Drums"),
            track("vocals", "vocals", vox, "Voice", 53, lyrics=lyr),
        ])


def test_arrange_end_to_end(tmp_path):
    res = arrange(make_ir(), Settings())
    assert [t.name for t in res.score.tracks] == ["Vocals", "Guitar", "Bass", "Drums"]
    assert res.score.measures[0].tempoBpm == 120
    song = gp.parse(str(write_gp5(res.score, tmp_path / "a.gp5")))
    for track in song.tracks:
        for m in track.measures:
            for v in m.voices:
                if v.beats:
                    assert sum(b.duration.time for b in v.beats) == m.header.length
    assert song.lyrics.lines[0].lyrics.startswith("Hel-lo there friend")
    first = [n.value for n in song.tracks[1].measures[0].voices[0].beats[0].notes]
    assert first == [0]  # low E open


def test_settings_capo_transpose_delete():
    s = Settings(transpose=2, tracks={"guitar": TrackSettings(capo=2, name="Gtr"),
                                      "drums": TrackSettings(deleted=True)})
    res = arrange(make_ir(), s)
    assert [t.name for t in res.score.tracks] == ["Vocals", "Gtr", "Bass"]
    gtr = res.score.tracks[1]
    first = gtr.measures[0].voices[0].beats[0].notes[0]
    assert gtr.capo == 2 and first.pitch == 42 and first.fret == 0
