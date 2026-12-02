import numpy as np

from tabscribe.analysis.beats import fix_half_speed, split_slow, to_grid


def _hits(period: float, n: int) -> np.ndarray:
    """Rock beat: kick, snare and eighth-note hi-hats at the given beat length."""
    return np.arange(n * 2) * period / 2


def test_half_speed_is_doubled():
    slow = to_grid(np.arange(100) * 0.7, np.arange(0, 100, 4) * 0.7)
    out = fix_half_speed(slow, _hits(0.35, 198))
    assert abs(out.bpmEstimate - 120 / 0.7) < 1
    bars = [b.t for b in out.beats if b.isDownbeat]
    np.testing.assert_allclose(np.diff(bars), 4 * 0.35, atol=1e-6)


def test_slow_song_with_eighth_notes_is_left_alone():
    grid = to_grid(np.arange(100) * 0.7, np.arange(0, 100, 4) * 0.7)
    assert fix_half_speed(grid, _hits(0.7, 99)).bpmEstimate == grid.bpmEstimate


def test_fast_song_is_never_doubled():
    grid = to_grid(np.arange(200) * 0.35, np.arange(0, 200, 4) * 0.35)
    assert fix_half_speed(grid, _hits(0.175, 396)).bpmEstimate == grid.bpmEstimate


def test_flipping_tempo_uses_the_fast_level():
    a = np.arange(0, 40) * 0.3
    b = a[-1] + 0.6 + np.arange(0, 30) * 0.6
    c = b[-1] + 0.3 + np.arange(0, 40) * 0.3
    out = split_slow(np.r_[a, b, c])
    np.testing.assert_allclose(np.diff(out), 0.3, atol=1e-6)


def test_steady_tempo_is_unchanged():
    t = np.arange(100) * 0.5
    np.testing.assert_allclose(split_slow(t), t)


def test_mostly_slow_song_keeps_the_slow_tempo():
    a = np.arange(0, 60) * 0.54
    b = a[-1] + 0.27 * np.arange(1, 41)
    c = b[-1] + 0.54 * np.arange(1, 61)
    out = split_slow(np.r_[a, b, c])
    np.testing.assert_allclose(np.diff(out), 0.54, atol=1e-6)


def test_slow_song_with_busy_drums_above_95_is_left_alone():
    period = 60 / 103
    grid = to_grid(np.arange(100) * period, np.arange(0, 100, 4) * period)
    assert fix_half_speed(grid, _hits(period / 2, 198)).bpmEstimate == grid.bpmEstimate
