"""Round-trip real-world reference tabs (local only; skipped when samples/ is absent)."""

from pathlib import Path

import guitarpro as gp
import pytest

from tabscribe.export.gp5 import write_gp5
from tabscribe.export.gp_import import read_gp

SAMPLES = sorted((Path(__file__).parents[3] / "samples").glob("*.gp[345]"))


def _signature(score):
    """Everything musically meaningful, per track/voice/beat."""
    out = []
    for t in score.tracks:
        out.append(("track", t.name, t.kind, tuple(t.tuning), t.capo, t.gmProgram))
        for m in t.measures:
            for vi, v in enumerate(m.voices):
                for b in v.beats:
                    out.append((m.number, vi, b.startTick, b.duration.model_dump_json(), b.isRest,
                                tuple(sorted((n.string, n.fret, n.pitch, n.tieIn, n.dead,
                                              n.techniques.model_dump_json()) for n in b.notes))))
    return out


@pytest.mark.skipif(not SAMPLES, reason="no reference tabs in samples/")
@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_reference_roundtrip(path, tmp_path):
    original = read_gp(path)
    rewritten = read_gp(write_gp5(original, tmp_path / "rt.gp5"))

    assert [m.model_dump() for m in rewritten.measures] == [m.model_dump() for m in original.measures]
    assert _signature(rewritten) == _signature(original)

    # Note counts match what PyGuitarPro sees in the original file.
    song = gp.parse(str(path))
    for t_gp, t_ours in zip(song.tracks, original.tracks, strict=True):
        raw = sum(len(b.notes) for m in t_gp.measures for v in m.voices for b in v.beats)
        ours = sum(len(b.notes) for m in t_ours.measures for v in m.voices for b in v.beats)
        assert ours == raw, t_ours.name
