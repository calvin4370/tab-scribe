import pytest

from tabscribe.notation.durations import beat_ticks_for, fill_rests, split_span
from tabscribe.project.notated import TICKS_PER_QUARTER as Q


def vals(ds):
    return [(d.value, d.dotted) for d in ds]


@pytest.mark.parametrize(
    "pos,length,expected",
    [
        (0, 4 * Q, [(1, False)]),
        (0, 3 * Q, [(2, True)]),
        (Q, 3 * Q, [(4, False), (2, False)]),  # dotted half can't start on beat 2
        (0, Q + Q // 2, [(4, True)]),
        (Q // 2, Q, [(8, False), (8, False)]),  # off-beat quarter is split, not syncopated
        (Q // 4, Q // 2 + Q // 4, [(16, False), (8, False)]),
    ],
)
def test_split_span(pos, length, expected):
    ds = split_span(pos, length)
    assert vals(ds) == expected
    assert sum(d.ticks() for d in ds) == length


def test_compound_meter_counts_dotted_quarters():
    assert beat_ticks_for((6, 8)) == 3 * Q // 2
    assert beat_ticks_for((3, 4)) == Q


def test_fill_rests_covers_measure():
    beats = fill_rests(1000, 4 * Q, from_pos=Q)
    assert all(b.isRest for b in beats)
    assert beats[0].startTick == 1000 + Q
    assert sum(b.duration.ticks() for b in beats) == 3 * Q


def test_mid_bar_rule_only_for_even_meters():
    # 3/4: a half note on beat 2 is fine (no middle to protect)
    assert vals(split_span(Q, 2 * Q, measure_ticks=3 * Q)) == [(2, False)]
    # 4/4: rest spanning beats 2-4 shows the middle of the bar
    assert vals(split_span(Q, 3 * Q)) == [(4, False), (2, False)]
