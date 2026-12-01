import numpy as np

from tabscribe.analysis.beats import fill_gaps, to_grid
from tabscribe.notation.grid import apply_grid_ops, build_grid, measure_headers
from tabscribe.project.ir import Beat, RawGrid
from tabscribe.project.settings import GridOp


def raw(bpm=120.0, n=33, start=0.5, meter=4):
    p = 60 / bpm
    return RawGrid(beats=[Beat(t=start + i * p, isDownbeat=i % meter == 0) for i in range(n)])


def test_time_tick_roundtrip_and_pickup():
    g = build_grid(raw(), duration_sec=17.0)
    assert g.beat_times[0] <= 0.0  # pickup padded to a full measure before t=0
    assert all(m.n_beats == 4 for m in g.measures)
    t = np.array([0.5, 1.0, 3.3, 16.9])
    np.testing.assert_allclose(g.time_at(g.tick_at(t)), t, atol=1e-9)
    # first downbeat (t=0.5) lands on a measure start
    assert g.tick_at(0.5) % (4 * 960) == 0


def test_double_then_halve_is_identity():
    r = raw()
    back = apply_grid_ops(r, [GridOp(op="double"), GridOp(op="halve")])
    np.testing.assert_allclose([b.t for b in back.beats], [b.t for b in r.beats])
    assert [b.isDownbeat for b in back.beats] == [b.isDownbeat for b in r.beats]


def test_set_timesig_override_and_constant_tempo():
    g = build_grid(raw(), 17.0, [GridOp(op="set_timesig", fromMeasure=2, toMeasure=3,
                                        value=[3, 4])])
    sigs = [m.time_sig for m in g.measures]
    assert sigs[1] == (3, 4) and sigs[2] == (3, 4)
    heads = measure_headers(build_grid(raw(bpm=150), 17.0))
    assert {h.tempoBpm for h in heads} == {150}


def test_short_bar_inserted_when_downbeats_shift():
    # 4 bars of 4/4, then a 2/4 bar, then 4/4 again
    p, beats, t = 0.5, [], 0.0
    for bar in [4, 4, 4, 4, 2, 4, 4, 4, 4]:
        for i in range(bar):
            beats.append(Beat(t=t, isDownbeat=i == 0))
            t += p
    g = build_grid(RawGrid(beats=beats), duration_sec=t)
    assert [m.n_beats for m in g.measures][:6] == [4, 4, 4, 4, 2, 4]


def test_fill_gaps_restores_skipped_beats():
    beats = np.arange(0, 20) * 0.32
    holey = np.delete(beats, [5, 9, 10])  # one single gap and one double gap
    filled = fill_gaps(holey)
    np.testing.assert_allclose(filled, beats, atol=1e-9)
    assert to_grid(holey, np.array([0.0])).confidence > 0.9
