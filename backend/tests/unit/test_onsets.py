import numpy as np
import soundfile as sf

from tabscribe.project.ir import RawNote
from tabscribe.transcription.postprocess import refine_onsets

SR = 22050


def clicks(path, times):
    y = np.zeros(int(SR * (max(times) + 1)), dtype=np.float32)
    for i, t in enumerate(times):
        a = int(t * SR)
        y[a:a + 2000] += np.random.default_rng(i).standard_normal(2000) * np.exp(
            -np.arange(2000) / 300)
    sf.write(path, y / np.abs(y).max(), SR)


def test_late_notes_all_move_by_the_same_amount(tmp_path):
    times = [0.5 + 0.4 * i for i in range(12)]
    clicks(tmp_path / "c.wav", times)
    notes = [RawNote(id=str(i), onset=t + 0.045, offset=t + 0.3, pitch=60)
             for i, t in enumerate(times)]
    out = refine_onsets(notes, tmp_path / "c.wav")
    moves = [a.onset - b.onset for a, b in zip(notes, out, strict=True)]
    assert np.ptp(moves) < 1e-9 and moves[0] > 0.02
    assert max(abs(n.onset - t) for n, t in zip(out, times, strict=True)) < 0.03
