import numpy as np

from tabscribe.arrange.guitar_roles import _pitch_pan_split
from tabscribe.project.ir import RawNote


def _song(spread: float, octave: int) -> list[RawNote]:
    """Low part on the left, high part on the right, both playing all the time."""
    rng = np.random.default_rng(0)
    out = []
    for i in range(300):
        for base, side in ((45, -1), (45 + octave, 1)):
            t = i * 0.25 + (0.1 if side > 0 else 0)
            out.append(RawNote(id=f"{i}{side}", onset=t, offset=t + 0.3,
                               pitch=base + int(rng.integers(0, 5)), velocity=90, confidence=0.8,
                               pan=float(side * spread + rng.normal(0, 0.02))))
    return out


def test_two_guitars_in_stereo_are_split():
    rhythm, lead = _pitch_pan_split(_song(0.3, 16))
    assert len(rhythm) == len(lead) == 300
    assert max(n.pitch for n in rhythm) < min(n.pitch for n in lead)


def test_mono_recording_is_not_split():
    assert _pitch_pan_split(_song(0.0, 16)) is None


def test_one_register_is_not_split():
    assert _pitch_pan_split(_song(0.3, 2)) is None
