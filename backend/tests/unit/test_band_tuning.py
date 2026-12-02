from tabscribe.arrange.tuning_detect import GUITAR_TUNINGS, TuningGuess, band_tuning


def _guess(name: str) -> TuningGuess:
    return TuningGuess(name, GUITAR_TUNINGS[name][0], 0, 0.9, {})


LEAD, DROP_D = [60, 64, 67] * 50, [38, 45, 50] * 50


def test_bass_far_below_a_drop_tuned_guitar_means_seven_strings():
    bass = [24] * 5 + [31] * 95
    g = band_tuning([_guess("E Standard"), _guess("Drop D")], [LEAD, DROP_D], bass)
    assert g and g.name == "7-string B Standard"


def test_bass_an_octave_below_keeps_the_drop_tuning():
    bass = [26] * 40 + [31] * 59 + [24]
    assert band_tuning([_guess("E Standard"), _guess("Drop D")], [LEAD, DROP_D], bass) is None


def test_standard_guitars_stay_standard_next_to_a_five_string_bass():
    assert band_tuning([_guess("E Standard")], [LEAD], [23] * 50) is None


def test_one_seven_string_part_sets_the_other():
    g = band_tuning([_guess("E Standard"), _guess("7-string B Standard")],
                    [LEAD, [35, 42, 47] * 50], [])
    assert g and len(g.tuning) == 7


def test_no_guitars():
    assert band_tuning([], [], [30]) is None
