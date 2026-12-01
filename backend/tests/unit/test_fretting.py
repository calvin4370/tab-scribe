from tabscribe.arrange.fretting import assign_frets
from tabscribe.arrange.tuning_detect import detect_tuning
from tabscribe.project.settings import FretPrefs

E_STD = [40, 45, 50, 55, 59, 64]
DROP_D = [38, 45, 50, 55, 59, 64]


def frets(result):
    return [sorted((s, f) for s, f, _ in fing.notes) for fing in result.fingerings]


def test_open_chords_use_open_shapes():
    g_major = [43, 47, 50, 55, 59, 67]
    c_major = [48, 52, 55, 60, 64]
    r = assign_frets([(0.0, g_major), (1.0, c_major)], E_STD)
    assert frets(r)[0] == [(1, 3), (2, 0), (3, 0), (4, 0), (5, 2), (6, 3)]
    assert frets(r)[1] == [(1, 0), (2, 1), (3, 0), (4, 2), (5, 3)]


def test_riff_stays_in_position():
    run = [45, 48, 50, 52, 55, 57, 60, 62]  # A minor pentatonic
    r = assign_frets([(i * 0.15, [p]) for i, p in enumerate(run)], E_STD, polyphonic=False)
    fs = [f for fing in r.fingerings for _, f, _ in fing.notes]
    assert max(fs) - min(fs) <= 4


def test_capo_frets_are_relative():
    r = assign_frets([(0.0, [45])], E_STD, capo=5)
    assert frets(r)[0] == [(6, 0)]


def test_out_of_range_notes_shifted_with_warning():
    r = assign_frets([(0.0, [30])], E_STD)
    assert r.shifted == 1 and r.warnings


def test_preferred_position():
    r = assign_frets([(0.0, [57])], E_STD, prefs=FretPrefs(position=12, preferOpen=False))
    assert frets(r)[0] == [(5, 12)]


def riff(lowest):
    pattern = [lowest, lowest, lowest + 3, lowest, lowest + 5, lowest] * 8
    return [(i * 0.2, [p]) for i, p in enumerate(pattern)]


def test_detects_drop_d_from_one_finger_power_chords():
    # D5, F5, G5, D5, A#5 ... : root + fifth + octave, i.e. one-finger barres in Drop D
    roots = [38, 41, 43, 38, 46, 45, 41, 38] * 4
    events = [(i * 0.3, [r, r + 7, r + 12]) for i, r in enumerate(roots)]
    assert detect_tuning(events).tuning == DROP_D


def test_detects_standard_for_e_riff():
    assert detect_tuning(riff(40)).tuning == E_STD


def test_bass_line_stays_low_on_the_neck():
    from tabscribe.arrange.fretting import W_BASS

    line = [33, 36, 38, 40, 41, 43, 45, 43]  # A1 .. A2
    r = assign_frets([(i * 0.3, [p]) for i, p in enumerate(line)], [28, 33, 38, 43],
                     polyphonic=False, weights=W_BASS)
    assert max(f for fing in r.fingerings for _, f, _ in fing.notes) <= 7
