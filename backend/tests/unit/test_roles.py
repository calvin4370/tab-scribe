from tabscribe.arrange.guitar_roles import split_roles
from tabscribe.project.ir import RawNote

BEAT = 0.5
BOUNDS = [(i * 4 * BEAT, (i + 1) * 4 * BEAT, 4) for i in range(16)]


def chords(start_bar, bars, pan=None):
    out = []
    for b in range(start_bar, start_bar + bars):
        for k in range(4):
            t = b * 4 * BEAT + k * BEAT
            out += [RawNote(id=f"c{b}{k}{p}", onset=t, offset=t + 0.4, pitch=p, pan=pan)
                    for p in (40, 47, 52)]
    return out


def melody(start_bar, bars, pan=None):
    out = []
    for b in range(start_bar, start_bar + bars):
        for k in range(8):
            t = b * 4 * BEAT + k * BEAT / 2
            out.append(RawNote(id=f"m{b}{k}", onset=t + 0.01, offset=t + 0.2,
                               pitch=72 + (k * 3) % 7, pan=pan))
    return out


def test_one_guitar_alternating_sections_stays_single():
    notes = chords(0, 8) + melody(8, 8)
    assert split_roles(notes, BOUNDS).single_track


def test_two_guitars_playing_together_split():
    notes = chords(0, 16) + melody(4, 12)
    rs = split_roles(notes, BOUNDS)
    assert not rs.single_track
    lead_pitches = {n.pitch for n in rs.lead}
    assert min(lead_pitches) >= 72 and all(n.pitch < 72 for n in rs.rhythm)


def test_panned_guitars_split_even_without_overlap_layers():
    notes = chords(0, 8, pan=-0.8) + melody(8, 8, pan=0.7)
    assert not split_roles(notes, BOUNDS).single_track
