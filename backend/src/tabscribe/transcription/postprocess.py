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
            score = lambda x: x.confidence * (x.offset - x.onset) * (1.2 if x.pitch < 52 else 1)  # noqa: E731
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


def fix_bass_octaves(notes: list[RawNote], stem, min_hz: float = 29.0,
                     ratio: float = 0.3) -> list[RawNote]:
    """Basic Pitch tends to report very low bass notes (below ~A1) an octave too high
    because their fundamental is weak in its input range. Check the stem's spectrum one
    octave below each note and move the note down when the real fundamental is there."""
    import librosa

    from tabscribe.audio.io import read_audio

    if not notes:
        return notes
    y, sr = read_audio(stem, mono=True, sr=22050)
    n_fft, hop = 16384, 1024  # ~1.3 Hz bins: resolves 30-60 Hz fundamentals
    S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)

    def band(f: float, a: int, b: int) -> float:
        i = int(np.argmin(np.abs(freqs - f)))
        return float(S[max(0, i - 1):i + 2, a:b].sum())

    out = []
    for n in notes:
        f0 = 440.0 * 2 ** ((n.pitch - 69) / 12)
        sub = f0 / 2
        if sub < min_hz or n.pitch - 12 < 23:  # below B0: not a bass note
            out.append(n)
            continue
        a = int((n.onset + 0.03) * sr / hop)
        b = max(a + 1, int(min(n.offset, n.onset + 0.35) * sr / hop))
        e_f0, e_sub = band(f0, a, b), band(sub, a, b)
        if e_f0 > 0 and e_sub > ratio * e_f0:
            out.append(n.model_copy(update={"pitch": n.pitch - 12}))
        else:
            out.append(n)
    return out


def bass_below_guitar(bass: list[RawNote], guitar: list[RawNote], window: float = 0.06,
                      min_share: float = 0.35, lowest: int = 23) -> tuple[list[RawNote], int]:
    """Bass lines normally sit an octave (or more) below the guitar's lowest note. When a
    large share of bass notes come out at or above the simultaneous guitar root, the bass
    was transcribed an octave too high (weak fundamentals): move those notes down.
    Returns (notes, number moved)."""
    if not bass or not guitar:
        return bass, 0
    g_on = np.array([n.onset for n in guitar])
    g_p = np.array([n.pitch for n in guitar])
    order = np.argsort(g_on)
    g_on, g_p = g_on[order], g_p[order]
    flags: list[bool | None] = []
    for n in bass:
        lo = np.searchsorted(g_on, n.onset - window)
        hi = np.searchsorted(g_on, n.onset + window)
        if hi <= lo:
            flags.append(None)
            continue
        root = int(g_p[lo:hi].min())
        flags.append(n.pitch >= root - 2 and n.pitch - 12 >= lowest)
    judged = [f for f in flags if f is not None]
    if not judged or sum(judged) / len(judged) < min_share:
        return bass, 0
    out, moved = [], 0
    for n, f in zip(bass, flags, strict=True):
        if f:
            out.append(n.model_copy(update={"pitch": n.pitch - 12}))
            moved += 1
        else:
            out.append(n)
    return out, moved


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
