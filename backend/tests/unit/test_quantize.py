import numpy as np

from tabscribe.notation.grid import build_grid
from tabscribe.notation.quantize import quantize
from tabscribe.project.ir import Beat, RawGrid, RawNote

P = 0.5  # 120 bpm


def grid():
    beats = [Beat(t=i * P, isDownbeat=i % 4 == 0) for i in range(33)]
    return build_grid(RawGrid(beats=beats), 16.0)


def notes(times, pitch=60, dur=0.1, jitter=0.0, seed=0):
    rng = np.random.default_rng(seed)
    return [RawNote(id=str(i), onset=t + rng.uniform(-jitter, jitter),
                    offset=t + dur, pitch=pitch) for i, t in enumerate(times)]


def test_sixteenths_with_jitter_recover_exact_ticks():
    times = [i * P / 4 for i in range(16)]
    q = quantize(grid(), notes(times, jitter=0.012), polyphonic=False)
    assert [e.tick for e in q.events] == [i * 240 for i in range(16)]


def test_triplets_detected():
    times = [i * P / 3 for i in range(12)]
    q = quantize(grid(), notes(times, jitter=0.008), polyphonic=False)
    assert [e.tick for e in q.events] == [i * 320 for i in range(12)]
    assert all(q.beat_subdiv[k] == 3 for k in range(4))


def test_chords_merge_and_durations_clip_to_next_event():
    ns = [RawNote(id="a", onset=0.0, offset=2.0, pitch=40),
          RawNote(id="b", onset=0.01, offset=2.0, pitch=47),
          RawNote(id="c", onset=1.0, offset=1.2, pitch=52)]
    q = quantize(grid(), ns, polyphonic=True)
    assert [e.pitches for e in q.events] == [[40, 47], [52]]
    assert q.events[0].end_tick == q.events[1].tick == 1920
