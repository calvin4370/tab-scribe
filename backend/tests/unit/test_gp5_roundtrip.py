import guitarpro as gp

from tabscribe.devtools.compat_sample import BASS_E, DROP_D, E_STD, VIRTUAL_7, compat_score
from tabscribe.export.gp5 import write_gp5


def _tuning(track):  # GP strings are high..low; return low..high MIDI
    return [s.value for s in reversed(track.strings)]


def test_gp5_roundtrip(tmp_path):
    score = compat_score()
    path = write_gp5(score, tmp_path / "compat.gp5")
    song = gp.parse(str(path))

    assert song.title == score.title
    assert [t.name for t in song.tracks] == [t.name for t in score.tracks]
    assert len(song.measureHeaders) == len(score.measures)
    assert song.tempo == 120

    vox, gtr, lead, bass, keys, drums = song.tracks
    assert _tuning(gtr) == E_STD and gtr.offset == 2
    assert _tuning(lead) == DROP_D
    assert _tuning(bass) == BASS_E
    assert _tuning(keys) == VIRTUAL_7 and not keys.settings.tablature
    assert drums.isPercussionTrack and drums.channel.channel == 9
    assert gtr.channel.instrument == 29

    # Every measure's voice 1 must fill the bar exactly.
    for track in song.tracks:
        for m in track.measures:
            total = sum(b.duration.time for b in m.voices[0].beats)
            assert total == m.header.length, (track.name, m.number)

    # Capo-relative frets, palm mute, triplets, bends, ties survive.
    m1 = gtr.measures[0].voices[0].beats
    assert sorted(n.value for n in m1[0].notes) == [0, 0, 0, 2, 3, 3]
    assert m1[2].notes[0].effect.palmMute
    m2 = gtr.measures[1].voices[0].beats
    assert m2[0].duration.tuplet.enters == 3
    assert m2[3].notes[0].effect.bend is not None
    assert gtr.measures[2].voices[0].beats[0].notes[0].type == gp.NoteType.tie

    # Tempo change on measure 3, written once on the first track.
    mix = vox.measures[2].voices[0].beats[0].effect.mixTableChange
    assert mix is not None and mix.tempo.value == 132

    # Drum hits are GM notes.
    assert {n.value for n in drums.measures[0].voices[0].beats[0].notes} == {49, 36}

    assert song.lyrics.trackChoice == 1
    # GP mode: tied beat skipped, the held note gets an empty slot (double space)
    assert song.lyrics.lines[0].lyrics == "Hel-lo world, sing a-long oh  yeah"
