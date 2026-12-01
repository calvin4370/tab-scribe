"""Detect the most plausible tuning (and capo) for a fretted track from its pitches."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tabscribe.arrange.fretting import W, W_BASS, assign_frets
from tabscribe.project.settings import FretPrefs

# name -> (tuning low..high, prior penalty). Rock/metal friendly: drop tunings are common.
GUITAR_TUNINGS: dict[str, tuple[list[int], float]] = {
    "E Standard": ([40, 45, 50, 55, 59, 64], 0.0),
    "Eb Standard": ([39, 44, 49, 54, 58, 63], 1.0),
    "Drop D": ([38, 45, 50, 55, 59, 64], 1.0),
    "D Standard": ([38, 43, 48, 53, 57, 62], 2.0),
    "Drop C#": ([37, 44, 49, 54, 58, 63], 2.0),
    "Drop C": ([36, 43, 48, 53, 57, 62], 2.0),
    "DADGAD": ([38, 45, 50, 55, 57, 62], 3.0),
    "Open G": ([38, 43, 50, 55, 59, 62], 3.0),
    "Open D": ([38, 45, 50, 54, 57, 62], 3.0),
    "7-string B Standard": ([35, 40, 45, 50, 55, 59, 64], 2.5),
    "7-string Drop A": ([33, 40, 45, 50, 55, 59, 64], 3.0),
}
BASS_TUNINGS: dict[str, tuple[list[int], float]] = {
    "E Standard": ([28, 33, 38, 43], 0.0),
    "Eb Standard": ([27, 32, 37, 42], 1.0),
    "Drop D": ([26, 33, 38, 43], 1.0),
    "D Standard": ([26, 31, 36, 41], 2.0),
    "5-string B": ([23, 28, 33, 38, 43], 1.5),
}

MAX_EVENTS = 400  # subsample for speed


@dataclass
class TuningGuess:
    name: str
    tuning: list[int]
    capo: int
    confidence: float
    scores: dict[str, float]


def _subsample(events: list[tuple[float, list[int]]]) -> list[tuple[float, list[int]]]:
    if len(events) <= MAX_EVENTS:
        return events
    # contiguous blocks keep the hand-movement costs meaningful
    n_blocks = 8
    block = MAX_EVENTS // n_blocks
    starts = np.linspace(0, len(events) - block, n_blocks).astype(int)
    out: list[tuple[float, list[int]]] = []
    for s in starts:
        out.extend(events[s:s + block])
    return out


def _score(events, tuning, capo, prefs, polyphonic, prior, all_pitches,
           standard_low: int = 40) -> float:
    res = assign_frets(events, tuning, capo, prefs, polyphonic,
                       weights=W_BASS if standard_low < 35 else W)
    n = max(1, len(events))
    lowest_open = tuning[0] + capo
    below = sum(1 for p in all_pitches if p < lowest_open)
    score = res.total_cost / n
    score += 3.0 * below / max(1, len(all_pitches)) * 10  # notes the tuning can't reach
    score += 2.0 * res.dropped / n
    low5 = float(np.percentile(all_pitches, 2)) if all_pitches else lowest_open
    if abs(round(low5) - lowest_open) == 0:
        score -= 0.6  # the lowest note is the lowest open string: strong drop-tuning cue
    opens = {t + capo + 12 * k for t in tuning for k in (0, 1)}
    open_share = sum(1 for p in all_pitches if p in opens) / max(1, len(all_pitches))
    score -= 0.5 * open_share
    # extended-range instruments need notes that only the extra string can play
    if len(tuning) > (4 if standard_low < 35 else 6):
        lowest_std = sorted(tuning)[1]
        share = sum(1 for p in all_pitches if p < lowest_std) / max(1, len(all_pitches))
        if share < 0.01:
            score += 5.0
    # drop tunings get cheaper when the music actually goes below standard tuning
    if min(all_pitches, default=99) < standard_low and tuning[0] < standard_low:
        prior *= 0.3
    return score + 0.25 * prior


def detect_tuning(events: list[tuple[float, list[int]]], *, bass: bool = False,
                  try_capo: bool = False, prefs: FretPrefs | None = None,
                  polyphonic: bool = True) -> TuningGuess:
    prefs = prefs or FretPrefs()
    table = BASS_TUNINGS if bass else GUITAR_TUNINGS
    if not events:
        name = "E Standard"
        return TuningGuess(name, table[name][0], 0, 0.0, {})
    sub = _subsample(events)
    # robust pitch set: ignore the rare extreme notes (octave errors, bleed)
    raw = sorted(p for _, ps in events for p in ps)
    cut = len(raw) // 200
    all_pitches = raw[cut:len(raw) - cut] if cut else raw
    std_low = table["E Standard"][0][0]
    scores: dict[str, float] = {}
    for name, (tuning, prior) in table.items():
        scores[name] = _score(sub, tuning, 0, prefs, polyphonic, prior, all_pitches, std_low)
    ranked = sorted(scores.items(), key=lambda kv: kv[1])
    best_name = ranked[0][0]
    margin = (ranked[1][1] - ranked[0][1]) if len(ranked) > 1 else 1.0
    confidence = float(1 - np.exp(-3 * max(0.0, margin)))
    tuning = table[best_name][0]

    capo = 0
    if try_capo:
        base = scores[best_name]
        best_capo_score = base
        lowest = all_pitches[0] if all_pitches else 0
        for c in range(1, 8):
            if lowest < tuning[0] + c:
                break  # a capo can't produce notes below its own open low string
            sc = _score(sub, tuning, c, prefs, polyphonic, table[best_name][1], all_pitches,
                        std_low) + 0.3
            if sc < best_capo_score and sc < base - max(0.5, 0.25 * abs(base)):
                best_capo_score, capo = sc, c
    return TuningGuess(best_name, tuning, capo, confidence, scores)
