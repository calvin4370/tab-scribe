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
