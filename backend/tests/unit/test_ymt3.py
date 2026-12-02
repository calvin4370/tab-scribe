from tabscribe.project.ir import RawNote
from tabscribe.transcription import ymt3


def _n(on, off, pitch):
    return RawNote(id="", onset=on, offset=off, pitch=pitch, velocity=90, confidence=0.8)


def test_monophonic_cuts_overlaps_and_drops_doubles():
    out = ymt3.monophonic([_n(0, 1.0, 60), _n(0.5, 0.9, 62), _n(0.51, 0.6, 74)])
    assert [(n.onset, n.offset, n.pitch) for n in out] == [(0, 0.5, 60), (0.5, 0.9, 62)]


def test_monophonic_empty():
    assert ymt3.monophonic([]) == []


def test_not_available_without_the_program(monkeypatch, tmp_path):
    monkeypatch.setattr(ymt3, "PYTHON", tmp_path / "missing.exe")
    assert not ymt3.available()
