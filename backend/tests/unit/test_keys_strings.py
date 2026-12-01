from tabscribe.arrange.keys_strings import VIRTUAL_TUNING, assign_strings


def test_chord_gets_distinct_strings():
    placed, dropped = assign_strings([55, 59, 62])
    assert not dropped
    assert len({s for s, _, _ in placed}) == 3
    for s, f, p in placed:
        assert VIRTUAL_TUNING[len(VIRTUAL_TUNING) - s] + f == p and 0 <= f <= 24


def test_too_many_notes_are_reported():
    pitches = list(range(60, 69))  # only 5 strings (open 37..65) can reach 60-68
    placed, dropped = assign_strings(pitches)
    assert len(placed) == 5 and len(dropped) == 4


def test_out_of_range():
    placed, dropped = assign_strings([20])
    assert placed == [] and dropped == [20]
