"""Map drum-transcriber classes to General MIDI percussion notes."""

from __future__ import annotations

import numpy as np

from tabscribe.project.ir import RawNote

GM = {"kick": 36, "snare": 38, "hihat": 42, "hihat_open": 46, "crash": 49, "ride": 51,
      "tom_high": 50, "tom_mid": 47, "tom_low": 43}


def map_drums(notes: list[RawNote], beat_period: float) -> list[RawNote]:
    """Return copies of drum notes with `pitch` set to a GM drum note.

    - cymbal hits become ride when they are steady (>= 2 per beat over a span), else crash
    - toms are split into high/mid/low by the transcriber-provided pitch hint (if any) or
      evenly by order of appearance otherwise
    """
    out: list[RawNote] = []
    cymbal_times = np.array(sorted(n.onset for n in notes if n.drumClass == "cymbal"))
    toms = [n for n in notes if n.drumClass == "tom"]
    tom_map = _tom_clusters(toms)
    for n in notes:
        cls = n.drumClass
        if cls == "kick":
            p = GM["kick"]
        elif cls == "snare":
            p = GM["snare"]
        elif cls == "hihat":
            p = GM["hihat"]
        elif cls == "tom":
            p = tom_map.get(n.id, GM["tom_mid"])
        elif cls == "cymbal":
            p = GM["ride"] if _steady(cymbal_times, n.onset, beat_period) else GM["crash"]
        else:
            p = n.pitch or GM["snare"]
        out.append(n.model_copy(update={"pitch": p}))
    return out


def _steady(times: np.ndarray, t: float, beat_period: float) -> bool:
    window = 2.0 * beat_period * 4  # two bars of 4/4
    near = times[(times > t - window / 2) & (times < t + window / 2)]
    return len(near) >= 8


def _tom_clusters(toms: list[RawNote]) -> dict[str, int]:
    """Use RawNote.pitch as a pitch hint (higher = higher tom) when present."""
    if not toms:
        return {}
    hints = np.array([n.pitch for n in toms], dtype=float)
    if np.ptp(hints) < 1:
        return {n.id: GM["tom_mid"] for n in toms}
    lo, hi = np.percentile(hints, [33, 66])
    out = {}
    for n, h in zip(toms, hints, strict=True):
        out[n.id] = GM["tom_low"] if h <= lo else GM["tom_high"] if h > hi else GM["tom_mid"]
    return out
