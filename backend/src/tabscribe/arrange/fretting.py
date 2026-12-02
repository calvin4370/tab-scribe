"""Assign (string, fret) to every note: Viterbi over per-event fingering candidates.

Costs favour compact hand shapes, low positions, open strings (optional), a preferred
position (optional) and small hand movements between events (cheaper across rests).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np

from tabscribe.project.settings import FretPrefs

TOP_K = 24
MAX_NOTES_PER_EVENT = 6

# Cost weights, chosen on 14 songs of real guitar tabs and checked on GuitarSet (72% -> 75%
# same string as the player). See docs/evaluation.md.
W = {
    "span": 1.0,          # per fret of stretch inside a shape
    "height": 0.05,       # per fret of average position (pulls towards the nut)
    "open_chord": -1.0,   # bonus per open string in a chord
    "open_single": 0.0,   # bonus for an open string in a single-note line
    "move": 6.0,          # per fret of hand-position shift (scaled down across rests)
    "string_jump": 2.0,   # per string of average string movement
    "shape": 2.0,         # for hand shapes players rarely use (hand_shapes.json)
}
# Guessing the tuning keeps its own weights: its other limits were set with these.
W_TUNING = {"span": 2.0, "height": 0.05, "open_chord": 0.5, "open_single": 0.0, "move": 10.0,
            "string_jump": 2.0}
# Bass players use open strings freely; checked against ten real bass tabs.
W_BASS = {**W_TUNING, "height": 0.08, "open_single": -1.0, "move": 4.0}
W_BASS_TUNING = {**W_TUNING, "height": 0.15, "open_single": 0.5, "move": 2.0}


@dataclass
class Fingering:
    # (gp_string, fret, pitch) per note; gp_string 1 = highest string
    notes: list[tuple[int, int, int]]
    cost: float
    hand: float | None  # lowest fretted fret, None when all open
    mean_string: float = 0.0

    def __post_init__(self) -> None:
        if self.notes:
            self.mean_string = sum(s for s, _, _ in self.notes) / len(self.notes)


@dataclass
class FretResult:
    fingerings: list[Fingering]
    total_cost: float
    warnings: list[str] = field(default_factory=list)
    shifted: int = 0  # notes moved by octaves to fit the instrument
    dropped: int = 0  # notes that could not be placed


def _fit_range(pitches: list[int], lo: int, hi: int) -> tuple[list[int], int]:
    """Move out-of-range pitches by octaves into [lo, hi]."""
    out, shifted = [], 0
    for p in pitches:
        q = p
        while q < lo:
            q += 12
        while q > hi:
            q -= 12
        if q != p:
            shifted += 1
        out.append(q)
    return sorted(set(out)), shifted


def _candidates(pitches: list[int], tuning: list[int], capo: int, prefs: FretPrefs,
                strum_hint: bool, w: dict) -> list[Fingering]:
    n_str = len(tuning)
    options = []
    for p in pitches:
        opts = []
        for s_idx, open_p in enumerate(tuning):
            fret = p - open_p - capo
            if 0 <= fret <= prefs.maxFret:
                opts.append((s_idx, fret))
        options.append(opts)

    results: list[Fingering] = []

    def rec(i: int, used: set[int], acc: list[tuple[int, int, int]]):
        if len(results) > 4000:
            return
        if i == len(pitches):
            fretted = [f for _, f, _ in acc if f > 0]
            if fretted:
                span = max(fretted) - min(fretted)
                limit = prefs.maxSpan + (1 if min(fretted) >= 7 else 0)
                if span > limit:
                    return
                if len(fretted) > 4 and not _is_barre(acc):
                    return
            results.append(_score(acc, n_str, prefs, strum_hint, w))
            return
        for s_idx, fret in options[i]:
            if s_idx in used:
                continue
            used.add(s_idx)
            acc.append((n_str - s_idx, fret, pitches[i]))
            rec(i + 1, used, acc)
            acc.pop()
            used.discard(s_idx)

    rec(0, set(), [])
    results.sort(key=lambda f: f.cost)
    return _with_hand_positions(results[:TOP_K])


HAND_SPAN = 3  # index finger at fret h covers frets h..h+3 without moving


def _with_hand_positions(cands: list[Fingering]) -> list[Fingering]:
    """A fingering can be played from any hand position whose 4-fret window covers its
    fretted notes; expand each candidate into those positions so the Viterbi only pays for
    real shifts (playing frets 5 then 8 in one box costs nothing)."""
    out: list[Fingering] = []
    for c in cands:
        fretted = [f for _, f, _ in c.notes if f > 0]
        if not fretted:
            out.append(c)
            continue
        lo, hi = min(fretted), max(fretted)
        positions = range(max(1, hi - HAND_SPAN), lo + 1) if hi - lo <= HAND_SPAN else [lo]
        for h in positions:
            out.append(Fingering(notes=c.notes, cost=c.cost, hand=float(h)))
    return out


def _is_barre(acc: list[tuple[int, int, int]]) -> bool:
    fretted = [f for _, f, _ in acc if f > 0]
    lowest = min(fretted)
    return sum(1 for f in fretted if f == lowest) >= 2


@cache
def _hand_shapes() -> dict[str, dict[str, int]]:
    """How often tabs play a set of intervals with each string pattern."""
    return json.loads(Path(__file__).with_name("hand_shapes.json").read_text(encoding="utf-8"))


@cache
def _shape_cost(notes: tuple[tuple[int, int], ...]) -> float:
    """notes: (pitch, string) from low to high. 0 for the usual shape, up to 4 for a rare one."""
    p0, s0 = notes[0]
    shapes = _hand_shapes().get(" ".join(str(p - p0) for p, _ in notes))
    if not shapes:
        return 1.0  # unknown chord: the same for every fingering
    n = shapes.get(" ".join(str(s0 - s) for _, s in notes), 0)
    return min(4.0, -math.log((n + 0.5) / (sum(shapes.values()) + 1)))


def _score(acc: list[tuple[int, int, int]], n_str: int, prefs: FretPrefs,
           strum_hint: bool, w: dict) -> Fingering:
    fretted = [f for _, f, _ in acc if f > 0]
    opens = len(acc) - len(fretted)
    cost = 0.0
    hand = None
    if fretted:
        span = max(fretted) - min(fretted)
        hand = float(min(fretted))
        cost += w["span"] * span + w["height"] * (sum(fretted) / len(fretted))
        if prefs.position is not None:
            cost += 0.8 * max(0.0, abs(hand - prefs.position) - 2)
    if prefs.preferOpen:
        cost -= (w["open_chord"] if len(acc) > 1 else w["open_single"]) * opens
    else:  # the user asked to avoid them: always dearer than the default
        cost += (0.3 + max(0.0, -min(w["open_chord"], w["open_single"]))) * opens
    if len(acc) > 1 and w.get("shape"):
        cost += w["shape"] * _shape_cost(tuple(sorted((p, s) for s, _, p in acc)))
    if strum_hint and len(acc) >= 3:
        strings = sorted(s for s, _, _ in acc)
        gaps = (strings[-1] - strings[0] + 1) - len(strings)
        cost += 0.5 * gaps  # muted strings inside a strummed chord
    return Fingering(notes=list(acc), cost=cost, hand=hand)


def assign_frets(events: list[tuple[float, list[int]]], tuning: list[int], capo: int = 0,
                 prefs: FretPrefs | None = None, polyphonic: bool = True,
                 weights: dict | None = None) -> FretResult:
    """events: (onset_seconds, pitches). Returns one Fingering per event."""
    w = weights or W
    prefs = prefs or FretPrefs()
    lo = tuning[0] + capo
    hi = tuning[-1] + capo + prefs.maxFret
    warnings: list[str] = []
    shifted_total = dropped_total = 0

    cand_lists: list[list[Fingering]] = []
    memo: dict[tuple[int, ...], tuple[list[Fingering], int, int]] = {}
    for t, pitches in events:
        key = tuple(pitches)
        if key in memo:  # riffs repeat the same chords: reuse their candidates
            cands, sh, dr = memo[key]
            shifted_total += sh
            dropped_total += dr
            cand_lists.append(cands)
            continue
        sh0, dr0 = shifted_total, dropped_total
        ps, shifted = _fit_range(pitches, lo, hi)
        shifted_total += shifted
        if len(ps) > MAX_NOTES_PER_EVENT:
            dropped_total += len(ps) - MAX_NOTES_PER_EVENT
            ps = _thin(ps, MAX_NOTES_PER_EVENT)
        cands = _candidates(ps, tuning, capo, prefs, strum_hint=polyphonic, w=w)
        while not cands and ps:
            # drop the note that is most likely an artefact (middle voices first)
            ps = _thin(ps, len(ps) - 1)
            dropped_total += 1
            cands = _candidates(ps, tuning, capo, prefs, strum_hint=polyphonic, w=w)
        if not cands:
            cands = [Fingering(notes=[], cost=0.0, hand=None)]
        memo[key] = (cands, shifted_total - sh0, dropped_total - dr0)
        cand_lists.append(cands)

    if shifted_total:
        warnings.append(f"{shifted_total} notes moved by an octave to fit the instrument")
    if dropped_total:
        warnings.append(f"{dropped_total} notes dropped (unplayable chord voicings)")

    # Viterbi (vectorised over the previous event's candidates)
    n = len(cand_lists)
    if n == 0:
        return FretResult([], 0.0, warnings)
    times = [t for t, _ in events]

    key_ids: dict[tuple, int] = {}

    def arrays(cands: list[Fingering]):
        hands = np.array([np.nan if c.hand is None else c.hand for c in cands])
        strings = np.array([c.mean_string if c.notes else np.nan for c in cands])
        keys = np.array([key_ids.setdefault(tuple(c.notes), len(key_ids)) if c.notes else -1
                         for c in cands])
        return hands, strings, keys

    cost = np.array([c.cost for c in cand_lists[0]])
    carried_hand, prev_strings, prev_keys = arrays(cand_lists[0])
    back: list[np.ndarray] = []
    for i in range(1, n):
        g = 1.0 / (1.0 + max(0.0, times[i] - times[i - 1]) / 0.4)
        cur = cand_lists[i]
        cur_hand, cur_strings, cur_keys = arrays(cur)
        local = np.array([c.cost for c in cur])
        # transition matrix [current candidate, previous candidate]
        dh = np.abs(cur_hand[:, None] - carried_hand[None, :])
        trans = np.where(np.isnan(dh), 0.0, w["move"] * dh * g)
        ds = np.abs(cur_strings[:, None] - prev_strings[None, :])
        trans += np.where(np.isnan(ds), 0.0, w["string_jump"] * ds)
        trans -= 0.5 * ((cur_keys[:, None] == prev_keys[None, :]) & (cur_keys[:, None] >= 0))
        tot = cost[None, :] + trans
        k = np.argmin(tot, axis=1)
        cost = tot[np.arange(len(cur)), k] + local
        carried_hand = np.where(np.isnan(cur_hand), carried_hand[k], cur_hand)
        prev_strings, prev_keys = cur_strings, cur_keys
        back.append(k)

    j = int(np.argmin(cost))
    total = float(cost[j])
    path = [j]
    for i in range(n - 1, 0, -1):
        j = int(back[i - 1][j])
        path.append(j)
    path.reverse()
    chosen = [cand_lists[i][path[i]] for i in range(n)]
    return FretResult(chosen, total, warnings, shifted_total, dropped_total)


def _thin(pitches: list[int], k: int) -> list[int]:
    """Reduce a chord to k notes, keeping the bass and the top; drop octave doublings first."""
    ps = sorted(pitches)
    while len(ps) > k:
        doubled = [p for p in ps[1:-1] if any((p - q) % 12 == 0 and p != q for q in ps)]
        victim = doubled[0] if doubled else ps[len(ps) // 2]
        ps.remove(victim)
    return ps
