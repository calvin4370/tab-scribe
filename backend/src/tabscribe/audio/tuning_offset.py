"""Detect and correct recordings that are not tuned to A440.

Transcribers round pitches to the nearest semitone relative to A440, so a recording that is
e.g. 40 cents sharp produces wrong notes. We estimate the offset on the mix and, when it is
large, resample the audio (pitch and speed change together) to concert pitch. All times
measured on the retuned audio are mapped back with `t_original = t_tuned * rate`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from tabscribe.audio.io import SR, read_audio, write_audio

THRESHOLD_CENTS = 15.0
BIAS_CENTS = 4.0  # the note finder reads in-tune songs 2-6 cents flat (six songs measured)
MAX_FLOOR = 0.35  # worst correction must find this much less than the best one


def estimate_cents(mix: Path, seconds: float = 45.0) -> float:
    """How far the recording is from A440, in cents (-50..50).

    A note finder that expects A440 gives its clearest output when the audio is in tune, so
    we try eight corrections and fit a 100-cent cycle to the result. Peak-based estimates
    (librosa.estimate_tuning) read distorted guitars and vocals 20-30 cents off.
    """
    import soxr

    from tabscribe.transcription.basic_pitch_t import note_activation

    y, sr = read_audio(mix, mono=True, sr=22050)
    n = int(seconds * sr)
    start = max(0, (len(y) - n) // 2)
    y = y[start:start + n]
    corrections = np.arange(-50.0, 50.0, 12.5)
    clarity = []
    for c in corrections:
        rate = 2 ** (c / 1200)
        z = soxr.resample(y, sr * rate, sr) if c else y
        strong = note_activation(z.astype(np.float32), sr) > 0.5
        clarity.append(float(strong.sum()) * rate)
    if min(clarity) >= MAX_FLOOR * max(clarity):
        return 0.0  # no clear peak: leave the recording alone
    phase = np.exp(2j * np.pi * corrections / 100.0)
    total = complex(np.sum((np.array(clarity) - np.mean(clarity)) * phase))
    cents = float(-np.angle(total) / (2 * np.pi) * 100.0) + BIAS_CENTS
    return (cents + 50.0) % 100.0 - 50.0


def rate_for(cents: float) -> float:
    """Playback-rate factor that removes `cents` of detuning."""
    return float(2 ** (-cents / 1200.0))


def retune(src: Path, dst: Path, rate: float) -> Path:
    """Resample so pitch is multiplied by `rate` (and duration divided by it)."""
    import soxr

    y, sr = read_audio(src)
    # interpret the samples at sr*rate, then resample back to sr
    out = soxr.resample(y, sr * rate, SR, quality="HQ")
    return write_audio(dst, out.astype(np.float32), SR)


def unretune(src: Path, dst: Path, rate: float) -> Path:
    """Inverse of `retune` (used to put stems back on the original timeline)."""
    return retune(src, dst, 1.0 / rate)
