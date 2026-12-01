"""Decompose tick spans into notated durations (plain/dotted values, ties implied by caller).

Alignment rule: a value of length L may start only at multiples of min(L, beatTicks) measured
from the measure start; dotted values (1.5 * L) must start at multiples of min(2 * L, beatTicks).
This yields conventional notation (e.g. no dotted eighth starting on an off-beat 16th).
"""

from __future__ import annotations

from tabscribe.project.notated import TICKS_PER_QUARTER, Duration, NBeat

WHOLE = TICKS_PER_QUARTER * 4

# (ticks, value, dotted, alignment base) ordered longest first
_CANDIDATES: list[tuple[int, int, bool, int]] = []
for _v in (1, 2, 4, 8, 16, 32, 64):
    _plain = WHOLE // _v
    if _v < 64:
        _CANDIDATES.append((_plain * 3 // 2, _v, True, _plain * 2))
    _CANDIDATES.append((_plain, _v, False, _plain))
_CANDIDATES.sort(key=lambda c: -c[0])

MIN_TICKS = WHOLE // 64


def split_span(pos_in_measure: int, length: int, beat_ticks: int = TICKS_PER_QUARTER,
               allow_dotted: bool = True, measure_ticks: int = WHOLE) -> list[Duration]:
    """Split a span starting `pos_in_measure` ticks into a measure into notated durations.

    The caller is responsible for keeping the span within one measure. Remainders shorter
    than a 64th note are dropped. In meters with an even number of beats (4/4, 2/2, 12/8)
    a value may not cross the middle of the bar unless it starts on the downbeat, so the
    middle of the bar stays visible.
    """
    beats_in_bar = measure_ticks // beat_ticks if beat_ticks else 0
    mid = measure_ticks // 2 if beats_in_bar >= 4 and beats_in_bar % 2 == 0 else None
    out: list[Duration] = []
    pos, remaining = pos_in_measure, length
    while remaining >= MIN_TICKS:
        for ticks, value, dotted, align_base in _CANDIDATES:
            if dotted and not allow_dotted:
                continue
            if ticks > remaining:
                continue
            if pos % min(align_base, beat_ticks) != 0:
                continue
            if mid is not None and pos != 0 and pos < mid < pos + ticks:
                continue
            out.append(Duration(value=value, dotted=dotted))
            pos += ticks
            remaining -= ticks
            break
        else:
            # Off-grid position: emit the smallest value and let the next iteration re-align.
            out.append(Duration(value=64))
            pos += MIN_TICKS
            remaining -= MIN_TICKS
    return out


def beat_ticks_for(time_sig: tuple[int, int]) -> int:
    """Ticks per counted beat; compound meters (6/8, 9/8, 12/8) count dotted quarters."""
    num, den = time_sig
    unit = WHOLE // den
    if den == 8 and num % 3 == 0 and num > 3:
        return unit * 3
    return unit


def fill_rests(measure_start: int, measure_ticks: int, from_pos: int = 0,
               time_sig: tuple[int, int] = (4, 4)) -> list[NBeat]:
    """Rest beats covering [from_pos, measure_ticks) of a measure."""
    beats: list[NBeat] = []
    pos = from_pos
    for d in split_span(from_pos, measure_ticks - from_pos, beat_ticks_for(time_sig),
                        measure_ticks=measure_ticks):
        beats.append(NBeat(startTick=measure_start + pos, duration=d, isRest=True))
        pos += d.ticks()
    return beats
