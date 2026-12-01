"""Assign (string, fret) to every note: Viterbi over per-event fingering candidates.

Costs favour compact hand shapes, low positions, open strings (optional), a preferred
position (optional) and small hand movements between events (cheaper across rests).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np

from tabscribe.project.settings import FretPrefs

TOP_K = 24
MAX_NOTES_PER_EVENT = 6

# Cost weights (tuned against reference tabs; see devtools/compare.py)
W = {
    "span": 1.0,          # per fret of stretch inside a shape
    "height": 0.02,       # per fret of average position (pulls towards the nut)
    "open_chord": 0.5,    # bonus per open string in a chord
    "open_single": 0.0,   # bonus for an open string in a single-note line
    "move": 3.0,          # per fret of hand movement between events (scaled by time gap)
    "string_jump": 0.3,   # per string of average string movement
}
# Bass lines sit low on the neck and use open strings freely.
W_BASS = {**W, "height": 0.15, "open_single": 0.5, "move": 2.0}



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
    return results[:TOP_K]


def _is_barre(acc: list[tuple[int, int, int]]) -> bool:
    fretted = [f for _, f, _ in acc if f > 0]
    lowest = min(fretted)
    return sum(1 for f in fretted if f == lowest) >= 2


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
    else:
        cost += 0.3 * opens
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

    def arrays(cands: list[Fingering]):
        hands = np.array([np.nan if c.hand is None else c.hand for c in cands])
        strings = np.array([c.mean_string if c.notes else np.nan for c in cands])
        keys = [tuple(c.notes) for c in cands]
        return hands, strings, keys

    cost = np.array([c.cost for c in cand_lists[0]])
    carried_hand, prev_strings, prev_keys = arrays(cand_lists[0])
    back: list[np.ndarray] = []
    for i in range(1, n):
        g = 1.0 / (1.0 + max(0.0, times[i] - times[i - 1]) / 0.4)
        cur = cand_lists[i]
        cur_hand, cur_strings, cur_keys = arrays(cur)
        new_cost = np.empty(len(cur))
        new_back = np.empty(len(cur), dtype=int)
        new_carry = np.empty(len(cur))
        for j, c in enumerate(cur):
            trans = np.zeros(len(cost))
            if not np.isnan(cur_hand[j]):
                d = np.abs(cur_hand[j] - carried_hand)
                trans += np.where(np.isnan(d), 0.0, w["move"] * d * g)
            if not np.isnan(cur_strings[j]):
                d = np.abs(cur_strings[j] - prev_strings)
                trans += np.where(np.isnan(d), 0.0, w["string_jump"] * d)
            if c.notes:
                trans -= 0.5 * np.array([k == cur_keys[j] for k in prev_keys], dtype=float)
            tot = cost + trans
            k = int(np.argmin(tot))
            new_cost[j] = tot[k] + c.cost
            new_back[j] = k
            new_carry[j] = cur_hand[j] if not np.isnan(cur_hand[j]) else carried_hand[k]
        cost, carried_hand, prev_strings, prev_keys = new_cost, new_carry, cur_strings, cur_keys
        back.append(new_back)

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
