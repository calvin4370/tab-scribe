"""The arrange stage reruns on every edit: it must stay interactive."""

import time

import numpy as np

from tabscribe.notation.build import arrange
from tabscribe.project.ir import (
    Beat,
    InstrumentGuess,
    RawGrid,
    RawNote,
    RawTrack,
    ScoreIR,
    Source,
)
from tabscribe.project.settings import Settings, TrackSettings

BPM = 140
P = 60 / BPM
DUR = 300.0  # five minutes


def _track(tid, role, notes, prog=0):
    return RawTrack(id=tid, role=role, stem=tid, transcriber="t",
                    instrument=InstrumentGuess(label=tid, gmProgram=prog), notes=notes)


def big_ir() -> ScoreIR:
    rng = np.random.default_rng(0)
    n_beats = int(DUR / P)
    beats = [Beat(t=i * P, isDownbeat=i % 4 == 0) for i in range(n_beats)]

    def line(prefix, step, lo, hi, poly=1, dur=0.9):
        out = []
        t = 0.0
        i = 0
        while t < DUR - 1:
            root = int(rng.integers(lo, hi))
            for k in range(poly):
                out.append(RawNote(id=f"{prefix}{i}_{k}", onset=t + rng.normal(0, 0.008),
                                   offset=t + step * dur, pitch=root + [0, 7, 12, 16][k]))
            t += step
            i += 1
        return out

    tracks = [
        _track("vocals", "vocals", line("v", P, 60, 72)),
        _track("guitar", "guitar", line("g", P / 2, 40, 52, poly=3), 29),
        _track("other", "guitar", line("o", P / 4, 60, 76), 30),
        _track("keys", "keys", line("k", P * 2, 48, 60, poly=4)),
        _track("bass", "bass", line("b", P / 2, 28, 40), 33),
        _track("strings", "other", line("s", P * 4, 55, 67, poly=2), 48),
        _track("drums", "drums", [RawNote(id=f"d{i}", onset=i * P / 2, offset=i * P / 2 + 0.1,
                                          pitch=0, drumClass=["kick", "hihat", "snare",
                                                              "hihat"][i % 4])
                                  for i in range(int(DUR / (P / 2)))]),
    ]
    return ScoreIR(source=Source(kind="file", uri="x", title="perf", durationSec=DUR),
                   grid=RawGrid(beats=beats), tracks=tracks)


def test_arrange_is_interactive_for_a_long_seven_track_song():
    ir = big_ir()
    t0 = time.perf_counter()
    res = arrange(ir, Settings())
    first = time.perf_counter() - t0
    assert len(res.score.tracks) == 7
    # an edit that changes a capo (tuning detection is cached)
    t0 = time.perf_counter()
    arrange(ir, Settings(tracks={"guitar": TrackSettings(capo=2)}))
    edit = time.perf_counter() - t0
    assert edit < 1.0, f"edit re-arrange took {edit:.2f}s"
    assert first < 3.0, f"first arrange took {first:.2f}s"
