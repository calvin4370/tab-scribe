"""Clean-up of raw transcriptions."""

from __future__ import annotations

import numpy as np

from tabscribe.project.ir import RawNote


def clean_bass(notes: list[RawNote], min_conf: float = 0.25, min_dur: float = 0.05,
               window: float = 0.04) -> list[RawNote]:
    """Bass is (almost always) monophonic: keep the strongest note per onset cluster, drop
    weak/short blips and fold octave errors relative to the local register."""
    notes = [n for n in notes if n.confidence >= min_conf and n.offset - n.onset >= min_dur]
    notes.sort(key=lambda n: n.onset)
    mono: list[RawNote] = []
    for n in notes:
        if mono and n.onset - mono[-1].onset < window:
            prev = mono[-1]
            score = lambda x: x.confidence * (x.offset - x.onset) * (1.2 if x.pitch < 52 else 1)
            if score(n) > score(prev):
                mono[-1] = n
            continue
        mono.append(n)
    if not mono:
        return mono
    pitches = np.array([n.pitch for n in mono], dtype=float)
    out = []
    for i, n in enumerate(mono):
        lo, hi = max(0, i - 12), min(len(mono), i + 13)
        med = float(np.median(pitches[lo:hi]))
        p = n.pitch
        while p - med > 14:
            p -= 12
        while med - p > 14 and p + 12 <= 60:
            p += 12
        out.append(n.model_copy(update={"pitch": p}) if p != n.pitch else n)
    # end each note no later than the next onset (monophonic line)
    for a, b in zip(out, out[1:], strict=False):
        if a.offset > b.onset:
            a.offset = max(a.onset + 0.03, b.onset)
    return out


def fix_bass_octaves(notes: list[RawNote], stem, threshold: float = 0.4,
                     lowest: int = 23) -> list[RawNote]:
    """Move bass notes down an octave when they were reported one octave too high.

    A note written an octave too high leaves half of its overtones unexplained: energy at
    0.5x, 1.5x, 2.5x and 3.5x the reported pitch. On real songs the ratio of that energy to
    the energy at 1x-4x is about 0.1 for correct notes and 0.6 for octave errors."""
    import librosa

    from tabscribe.audio.io import read_audio

    if not notes:
        return notes
    y, sr = read_audio(stem, mono=True, sr=22050)
    n_fft, hop = 16384, 512  # ~1.3 Hz bins: resolves 30-60 Hz fundamentals
    S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    bin_hz = sr / n_fft

    def peak(spec: np.ndarray, f: float) -> float:
        lo, hi = int(np.ceil(f * 0.97 / bin_hz)), int(np.floor(f * 1.03 / bin_hz))
        return float(spec[lo:hi + 1].max()) if hi >= lo else 0.0

    out = []
    for n in notes:
        if n.pitch - 12 < lowest:
            out.append(n)
            continue
        f0 = 440.0 * 2 ** ((n.pitch - 69) / 12)
        a = int((n.onset + 0.02) * sr / hop)
        b = max(a + 1, int(min(n.offset, n.onset + 0.35) * sr / hop))
        a = min(a, S.shape[1] - 1)
        spec = S[:, a:b].mean(axis=1)
        between = sum(peak(spec, f0 * h) for h in (0.5, 1.5, 2.5, 3.5))
        on_pitch = sum(peak(spec, f0 * h) for h in (1, 2, 3, 4))
        wrong = on_pitch > 0 and between > threshold * on_pitch
        out.append(n.model_copy(update={"pitch": n.pitch - 12}) if wrong else n)
    return out


def refine_onsets(notes: list[RawNote], stem, before: float = 0.09,
                  after: float = 0.02, min_lag: float = 0.015,
                  assume_lag: float | None = None) -> list[RawNote]:
    """Correct note onsets that lag behind the attacks in the stem.

    Frame-based transcribers report onsets late on soft-attack or heavily processed sounds
    (~30-50 ms on distorted guitar and separated bass) but are on time for clean, sharp
    attacks. We measure the typical lag first and only re-anchor when it is systematic
    (median > min_lag). All notes then move by that same lag: snapping each note to its
    own transient scores higher on distorted guitar but scatters notes on clean guitar.
    With `assume_lag` (separated bass) each note does snap. Onsets end up at the start of the attack, the same convention as
    the drum transcriber and beat tracker, so notes quantize consistently against the grid.
    (Datasets labelled at the pitch onset, like GuitarSet, sit ~20 ms later.)
    """
    import librosa

    from tabscribe.audio.io import read_audio

    if not notes:
        return notes
    y, sr = read_audio(stem, mono=True, sr=22050)
    hop = 128
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    peaks = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop,
                                       backtrack=True, units="time", delta=0.03)
    if len(peaks) == 0:
        return notes
    peaks = np.asarray(peaks)
    def nearest(t: float) -> float | None:
        lo = np.searchsorted(peaks, t - before)
        hi = np.searchsorted(peaks, t + after, side="right")
        if hi <= lo:
            return None
        cand = peaks[lo:hi]
        return float(cand[np.argmin(np.abs(cand - t))])

    # unbiased lag estimate: nearest transient to each reported onset
    if assume_lag is not None:  # e.g. separated bass: always late, lag hard to measure
        lag = assume_lag
    else:
        lags = [n.onset - t for n in notes if (t := nearest(n.onset)) is not None]
        lag = float(np.median(lags)) if lags else 0.0
        if lag < min_lag:
            return notes
        return [_with_onset(n, max(0.0, n.onset - lag)) for n in notes]
    targets = [nearest(n.onset - lag) for n in notes]
    out = []
    for n, t in zip(notes, targets, strict=True):
        if t is not None and t < n.offset - 0.02:
            n = _with_onset(n, t)
        out.append(n)
    return out


def _with_onset(n: RawNote, t: float) -> RawNote:
    return n.model_copy(update={"onset": t, "bends": [b.model_copy(update={"t": max(b.t, t)})
                                                      for b in n.bends]})
