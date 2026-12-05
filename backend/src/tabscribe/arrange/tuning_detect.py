"""Detect the most plausible tuning (and capo) for a fretted track from its pitches."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tabscribe.arrange.fretting import W_BASS_TUNING, W_TUNING, assign_frets
from tabscribe.project.settings import FretPrefs

# name -> (tuning low..high, prior penalty). Rock/metal friendly: drop tunings are common.
GUITAR_TUNINGS: dict[str, tuple[list[int], float]] = {
    "E Standard": ([40, 45, 50, 55, 59, 64], 0.0),
    "Eb Standard": ([39, 44, 49, 54, 58, 63], 0.5),
    "Drop D": ([38, 45, 50, 55, 59, 64], 0.5),
    "D Standard": ([38, 43, 48, 53, 57, 62], 1.0),
    "Drop C#": ([37, 44, 49, 54, 58, 63], 1.0),
    "Drop C": ([36, 43, 48, 53, 57, 62], 1.0),
    "DADGAD": ([38, 45, 50, 55, 57, 62], 3.0),
    "Open G": ([38, 43, 50, 55, 59, 62], 3.0),
    "Open D": ([38, 45, 50, 54, 57, 62], 3.0),
    "7-string B Standard": ([35, 40, 45, 50, 55, 59, 64], 2.0),
    "7-string Drop A": ([33, 40, 45, 50, 55, 59, 64], 2.5),
}
BASS_TUNINGS: dict[str, tuple[list[int], float]] = {
    "E Standard": ([28, 33, 38, 43], 0.0),
    "Eb Standard": ([27, 32, 37, 42], 0.5),
    "Drop D": ([26, 33, 38, 43], 0.5),
    "D Standard": ([26, 31, 36, 41], 1.0),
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


def band_tuning(guitars: list[TuningGuess], pitches: list[list[int]],
                bass_pitches: list[int], min_share: float = 0.02) -> TuningGuess | None:
    """Seven-string tuning for every guitar part of a song, or None to tune each separately.

    Seven-strings are needed when the lowest part says so, or when the bass regularly plays
    more than an octave below a drop-tuned guitar: the guitar notes alone can't tell the two
    apart. (Sharing six-string drop tunings spreads wrong guesses to the other guitar.)"""
    if not guitars:
        return None
    low = [float(np.percentile(p, 1)) if len(p) else 127.0 for p in pitches]
    best = guitars[int(np.argmin(low))]
    if len(best.tuning) == 7:
        return best
    bottom = best.tuning[0]
    deep = sum(p < bottom - 12 for p in bass_pitches)
    if bottom < 40 and deep and deep >= min_share * len(bass_pitches):
        name = "7-string B Standard"
        return TuningGuess(name, GUITAR_TUNINGS[name][0], 0, 0.5, best.scores)
    return None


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
    """Lower is better. Principle: stay in standard tuning unless the low notes demand
    otherwise; among tunings that reach the low notes, prefer comfortable fingerings
    (e.g. one-finger power chords in drop tunings) and common tunings."""
    res = assign_frets(events, tuning, capo, prefs, polyphonic,
                       weights=W_BASS_TUNING if standard_low < 35 else W_TUNING)
    n = max(1, len(events))
    lowest_open = tuning[0] + capo
    pitches = np.asarray(all_pitches) if all_pitches else np.array([lowest_open])
    p_low = int(round(float(np.percentile(pitches, 1))))
    score = res.total_cost / n + 2.0 * res.dropped / n + prior
    # notes the tuning cannot reach at all
    unreachable = float(np.mean(pitches < lowest_open))
    score += 8.0 * unreachable
    if standard_low < 35:  # bass: more than 1% unplayable notes is strong evidence
        score += 92.0 * max(0.0, unreachable - 0.01)
    # tuning lower than the music needs: no reason to tune down. Stronger for guitar: two
    # practice songs got Eb Standard from fingering comfort alone, with no note below E2,
    # and a part that never goes below E reads fine in E Standard.
    if p_low >= standard_low and tuning[0] < standard_low:
        score += 1.5 if standard_low < 35 else 3.0
    # the lowest note is the lowest open string: strong cue for that tuning
    if p_low == lowest_open:
        score -= 0.8
    # extended-range instruments need notes that only the extra string can play
    if len(tuning) > (4 if standard_low < 35 else 6):
        lowest_std = sorted(tuning)[1]
        if float(np.mean(pitches < lowest_std)) < 0.01:
            score += 5.0
    return score


_cache: dict[tuple, TuningGuess] = {}


def detect_tuning(events: list[tuple[float, list[int]]], *, bass: bool = False,
                  try_capo: bool = False, prefs: FretPrefs | None = None,
                  polyphonic: bool = True) -> TuningGuess:
    """Cached: edits that don't change a track's notes reuse the previous detection."""
    prefs = prefs or FretPrefs()
    key = (bass, try_capo, polyphonic, prefs.model_dump_json(),
           hash(tuple((round(t, 3), tuple(ps)) for t, ps in events)))
    if key not in _cache:
        if len(_cache) > 256:
            _cache.clear()
        _cache[key] = _detect(events, bass, try_capo, prefs, polyphonic)
    return _cache[key]


def _detect(events, bass, try_capo, prefs, polyphonic) -> TuningGuess:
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
