import numpy as np
import pytest
import soxr

from tabscribe.audio.io import SR, write_audio
from tabscribe.audio.tuning_offset import THRESHOLD_CENTS, estimate_cents


def _chords(harmonics: tuple[int, ...], seconds: float = 12.0) -> np.ndarray:
    """Plucked power chords, exactly at A440."""
    y = np.zeros(int(seconds * SR))
    for i, root in enumerate([45, 48, 50, 52] * 6):
        t = np.arange(int(0.5 * SR)) / SR
        for p in (root, root + 7, root + 12):
            f = 440 * 2 ** ((p - 69) / 12)
            tone = sum(np.sin(2 * np.pi * f * h * t) / h for h in harmonics)
            a = int(i * 0.5 * SR)
            y[a:a + len(t)] += tone * np.exp(-3 * t)
    return (0.2 * y / np.abs(y).max()).astype(np.float32)


@pytest.mark.parametrize("cents", [0, 30, -30])
def test_estimate_cents(tmp_path, cents):
    y = _chords((1, 2, 3, 4))
    if cents:
        y = soxr.resample(y, SR * 2 ** (cents / 1200), SR).astype(np.float32)
    f = write_audio(tmp_path / "a.flac", y, SR)
    assert estimate_cents(f) == pytest.approx(cents, abs=15)  # sine chords are a rough stand-in


def test_strong_flat_overtones_do_not_trigger_retuning(tmp_path):
    # the 5th and 7th harmonics are 14 and 31 cents flat of the nearest semitone
    f = write_audio(tmp_path / "a.flac", _chords((1, 2, 3, 5, 7)), SR)
    assert abs(estimate_cents(f)) < THRESHOLD_CENTS


def test_silence_is_in_tune(tmp_path):
    f = write_audio(tmp_path / "a.flac", np.zeros(SR * 3, dtype=np.float32), SR)
    assert estimate_cents(f) == 0
