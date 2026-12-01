"""Place non-fretted pitches (keys/vocals/other) on a hidden 7-string "virtual tuning".

GP5 requires every note to sit on a string, one note per string per beat. With open strings
spaced a fifth-ish apart and 24 frets, the virtual instrument covers MIDI 37..103.
"""

from __future__ import annotations

VIRTUAL_TUNING = [37, 44, 51, 58, 65, 72, 79]  # low..high
MAX_FRET = 24


def assign_strings(pitches: list[int], tuning: list[int] = VIRTUAL_TUNING,
                   max_fret: int = MAX_FRET) -> tuple[list[tuple[int, int, int]], list[int]]:
    """Assign pitches to distinct strings.

    Returns (placed, dropped): placed is a list of (string, fret, pitch) using GP numbering
    (string 1 = highest), dropped are pitches that could not be placed (caller may move
    them to voice 2 or drop octave doublings).
    """
    n = len(tuning)
    pitches = sorted(set(pitches), reverse=True)

    def fits(p: int, s_idx: int) -> bool:
        return tuning[s_idx] <= p <= tuning[s_idx] + max_fret

    best: list[tuple[int, int]] | None = None  # (pitch, string_idx) pairs
    best_cost = (10**9, 10**9)

    def search(i: int, used: int, acc: list[tuple[int, int]], dropped: int, fret_sum: int):
        nonlocal best, best_cost
        if (dropped, fret_sum) >= best_cost:
            return
        if i == len(pitches):
            best, best_cost = list(acc), (dropped, fret_sum)
            return
        p = pitches[i]
        # Try strings from the highest that fits downward (smallest fret first).
        for s in range(n - 1, -1, -1):
            if not used & (1 << s) and fits(p, s):
                acc.append((p, s))
                search(i + 1, used | (1 << s), acc, dropped, fret_sum + p - tuning[s])
                acc.pop()
        search(i + 1, used, acc, dropped + 1, fret_sum)

    search(0, 0, [], 0, 0)
    placed_pairs = best or []
    placed = [(n - s, p - tuning[s], p) for p, s in placed_pairs]
    placed_set = {p for p, _ in placed_pairs}
    dropped = [p for p in pitches if p not in placed_set]
    return placed, dropped
