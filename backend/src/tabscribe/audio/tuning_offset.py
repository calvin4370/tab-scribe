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


def estimate_cents(mix: Path, max_seconds: float = 120.0) -> float:
    import librosa

    y, sr = read_audio(mix, mono=True, sr=22050)
    y = y[: int(max_seconds * sr)]
    harmonic = librosa.effects.harmonic(y)
    frac = librosa.estimate_tuning(y=harmonic, sr=sr, bins_per_octave=60)  # in semitones
    return float(frac * 100.0)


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
