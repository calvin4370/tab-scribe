"""Fuzz the edit layer: any sequence of valid edits must still produce a valid GP5 file."""

import guitarpro as gp
import numpy as np
import pytest
from test_arrange import make_ir

from tabscribe.export.gp5 import write_gp5
from tabscribe.notation.build import arrange
from tabscribe.project.settings import FretPrefs, GridOp, RoleOverride, Settings, TrackSettings


def random_settings(rng: np.random.Generator) -> Settings:
    ops = []
    for _ in range(int(rng.integers(0, 6))):
        kind = rng.choice(["double", "halve", "shift_downbeat", "nudge", "constant_tempo",
                           "set_timesig"])
        if kind == "shift_downbeat":
            ops.append(GridOp(op=kind, value=int(rng.integers(-9, 10))))
        elif kind == "nudge":
            ops.append(GridOp(op=kind, value=float(rng.uniform(-300, 300))))
        elif kind == "set_timesig":
            a = int(rng.integers(1, 12))
            ops.append(GridOp(op=kind, fromMeasure=a, toMeasure=a + int(rng.integers(0, 6)),
                              value=[int(rng.integers(1, 8)), 4]))
        elif kind == "constant_tempo":
            ops.append(GridOp(op=kind, value=float(rng.uniform(40, 240))))
        else:
            ops.append(GridOp(op=kind))
    tracks = {}
    for tid in ("guitar", "bass", "drums", "vocals"):
        if rng.random() < 0.6:
            tracks[tid] = TrackSettings(
                capo=int(rng.integers(0, 8)) if rng.random() < 0.5 else None,
                tuning=[38, 45, 50, 55, 59, 64] if tid == "guitar" and rng.random() < 0.3
                else None,
                fret=FretPrefs(maxFret=int(rng.integers(5, 25)),
                               position=int(rng.integers(0, 15)) if rng.random() < 0.5 else None,
                               maxSpan=int(rng.integers(2, 7)), preferOpen=bool(rng.random() < .5)),
                visible=bool(rng.random() < 0.8),
                showTab=bool(rng.random() < 0.8),
                mergedInto="guitar" if tid == "bass" and rng.random() < 0.2 else None,
                roleOverrides=[RoleOverride(fromMeasure=1, toMeasure=4, role="lead_guitar")]
                if rng.random() < 0.2 else [],
            )
    return Settings(gridOps=ops, transpose=int(rng.integers(-12, 13)),
                    tempoMode=rng.choice(["auto", "constant", "follow"]),
                    maxSubdivision=int(rng.choice([4, 8])), tracks=tracks)


@pytest.mark.parametrize("seed", range(40))
def test_random_edits_always_produce_valid_files(seed, tmp_path):
    rng = np.random.default_rng(seed)
    res = arrange(make_ir(), random_settings(rng))
    assert res.score.tracks
    song = gp.parse(str(write_gp5(res.score, tmp_path / "f.gp5")), encoding="utf-8")
    for track in song.tracks:
        for m in track.measures:
            assert sum(b.duration.time for b in m.voices[0].beats) == m.header.length
