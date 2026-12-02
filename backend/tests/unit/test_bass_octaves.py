import numpy as np

from tabscribe.audio.io import write_audio
from tabscribe.project.ir import RawNote
from tabscribe.transcription.postprocess import fix_bass_octaves

SR = 22050


def _stem(tmp_path, pitch: int):
    """A bass note whose fundamental is weak, as on many recordings."""
    f = 440 * 2 ** ((pitch - 69) / 12)
    t = np.arange(SR) / SR
    y = sum(a * np.sin(2 * np.pi * f * h * t) for h, a in
            ((1, .2), (2, 1), (3, .7), (4, .5), (5, .4), (6, .3), (7, .2), (8, .2)))
    return write_audio(tmp_path / "b.flac", (0.2 * y).astype(np.float32), SR)


def _note(pitch: int) -> RawNote:
    return RawNote(id="b0", onset=0.1, offset=0.8, pitch=pitch, velocity=90, confidence=0.8)


def test_note_an_octave_too_high_moves_down(tmp_path):
    stem = _stem(tmp_path, 28)
    assert fix_bass_octaves([_note(40)], stem)[0].pitch == 28


def test_correct_note_stays(tmp_path):
    stem = _stem(tmp_path, 40)
    assert fix_bass_octaves([_note(40)], stem)[0].pitch == 40


def test_never_below_a_five_string_bass(tmp_path):
    stem = _stem(tmp_path, 22)
    assert fix_bass_octaves([_note(34)], stem)[0].pitch == 34


def test_note_past_the_end_of_the_audio(tmp_path):
    stem = _stem(tmp_path, 40)
    late = _note(40).model_copy(update={"onset": 5.0, "offset": 5.2})
    assert fix_bass_octaves([late], stem)[0].pitch == 40
